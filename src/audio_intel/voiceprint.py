"""Neural speaker voiceprint recognition using sherpa-onnx + WeSpeaker ResNet34-LM."""

from __future__ import annotations

import subprocess
import urllib.request
from pathlib import Path

import numpy as np

from src.audio_intel.analyzer import load_wav_mono
from src.audio_intel.extractor import resolve_ffmpeg_binary

DEFAULT_VOICES_DIR = Path("assets/voices")
DEFAULT_MODEL_PATH = Path("models/wespeaker_en_voxceleb_resnet34_LM.onnx")
WESPEAKER_MODEL_URL = (
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
    "speaker-recongition-models/wespeaker_en_voxceleb_resnet34_LM.onnx"
)
VOICE_EXTENSIONS = {".wav", ".mp3", ".ogg", ".flac", ".m4a"}


def ensure_wespeaker_model(model_path: Path = DEFAULT_MODEL_PATH) -> Path:
    """Download WeSpeaker ResNet34-LM ONNX model (~25 MB) once if missing."""
    path = Path(model_path)
    if path.is_file() and path.stat().st_size > 1_000_000:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    urllib.request.urlretrieve(WESPEAKER_MODEL_URL, str(path))
    return path


def has_enrolled_voices(voices_dir: Path = DEFAULT_VOICES_DIR) -> bool:
    """Return True if at least one speaker folder contains an audio sample."""
    root = Path(voices_dir)
    if not root.is_dir():
        return False
    for speaker_dir in root.iterdir():
        if not speaker_dir.is_dir():
            continue
        for f in speaker_dir.iterdir():
            if f.is_file() and f.suffix.lower() in VOICE_EXTENSIONS:
                return True
    return False


def _load_audio_16k_mono(audio_path: Path) -> tuple[int, np.ndarray]:
    """Load any voice sample (.wav directly, or .mp3/.m4a via FFmpeg) as 16kHz float32 mono."""
    path = Path(audio_path)
    if path.suffix.lower() == ".wav":
        sr, samples = load_wav_mono(path)
        if sr == 16000:
            return sr, samples

    ff = resolve_ffmpeg_binary()
    raw = subprocess.run(
        [ff, "-y", "-i", str(path), "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
        capture_output=True,
        check=True,
    ).stdout
    return 16000, np.frombuffer(raw, dtype=np.float32).copy()


def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    """Compute cosine similarity between two 1D embedding vectors."""
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom <= 1e-10:
        return 0.0
    return float(np.dot(a, b) / denom)


class VoiceprintMatcher:
    """Neural speaker identification against enrolled voice samples in assets/voices/<name>/."""

    def __init__(
        self,
        voices_dir: Path = DEFAULT_VOICES_DIR,
        model_path: Path = DEFAULT_MODEL_PATH,
    ) -> None:
        import sherpa_onnx

        resolved_model = ensure_wespeaker_model(model_path)
        cfg = sherpa_onnx.SpeakerEmbeddingExtractorConfig(
            model=str(resolved_model),
            num_threads=4,
            debug=False,
            provider="cpu",
        )
        if not cfg.validate():
            raise ValueError(f"Invalid sherpa-onnx speaker extractor config: {resolved_model}")

        self._extractor = sherpa_onnx.SpeakerEmbeddingExtractor(cfg)
        self.voiceprints: dict[str, np.ndarray] = {}
        self._load_enrolled_voices(Path(voices_dir))

    def compute_embedding(self, samples: np.ndarray, sample_rate: int = 16000) -> np.ndarray | None:
        """Compute L2-normalized neural speaker embedding for a float32 mono waveform."""
        if len(samples) < int(sample_rate * 0.2):
            return None
        stream = self._extractor.create_stream()
        stream.accept_waveform(sample_rate=sample_rate, waveform=np.ascontiguousarray(samples, dtype=np.float32))
        stream.input_finished()
        if not self._extractor.is_ready(stream):
            return None
        emb = np.array(self._extractor.compute(stream), dtype=np.float32)
        norm = float(np.linalg.norm(emb))
        return (emb / norm) if norm > 1e-10 else None

    def _load_enrolled_voices(self, voices_dir: Path) -> None:
        if not voices_dir.is_dir():
            return
        for speaker_dir in sorted(voices_dir.iterdir()):
            if not speaker_dir.is_dir():
                continue
            embs: list[np.ndarray] = []
            for sample_file in sorted(speaker_dir.iterdir()):
                if not sample_file.is_file() or sample_file.suffix.lower() not in VOICE_EXTENSIONS:
                    continue
                sr, samples = _load_audio_16k_mono(sample_file)
                emb = self.compute_embedding(samples, sample_rate=sr)
                if emb is not None:
                    embs.append(emb)
            if embs:
                centroid = np.mean(np.vstack(embs), axis=0)
                norm = float(np.linalg.norm(centroid))
                if norm > 1e-10:
                    self.voiceprints[speaker_dir.name] = centroid / norm

    def identify(
        self,
        samples: np.ndarray,
        sample_rate: int = 16000,
        min_score: float = 0.25,
    ) -> tuple[str | None, float]:
        """Return (best_speaker_name, cosine_score) or (None, best_score) if below min_score."""
        if not self.voiceprints:
            return None, 0.0
        emb = self.compute_embedding(samples, sample_rate=sample_rate)
        if emb is None:
            return None, 0.0

        best_name: str | None = None
        best_score = -1.0
        for name, ref_emb in self.voiceprints.items():
            score = cosine_similarity(emb, ref_emb)
            if score > best_score:
                best_score = score
                best_name = name

        if best_score < min_score:
            return None, best_score
        return best_name, best_score


def enroll_voice_from_video(
    source_video: Path,
    speaker_name: str,
    start_sec: float,
    end_sec: float,
    voices_dir: Path = DEFAULT_VOICES_DIR,
) -> Path:
    """Cut a clean mono 16kHz voice sample from a video directly into assets/voices/<speaker_name>/."""
    source_video = Path(source_video)
    if not source_video.is_file():
        raise FileNotFoundError(f"Source video not found: {source_video}")

    duration = round(end_sec - start_sec, 3)
    if duration <= 0.3:
        raise ValueError(f"Voice enrollment window too short: {start_sec} -> {end_sec}")

    slug = speaker_name.strip().lower()
    out_dir = Path(voices_dir) / slug
    out_dir.mkdir(parents=True, exist_ok=True)
    out_wav = out_dir / f"sample_{int(start_sec)}_{int(end_sec)}.wav"

    ff = resolve_ffmpeg_binary()
    subprocess.run(
        [
            ff,
            "-y",
            "-ss",
            f"{start_sec:.3f}",
            "-t",
            f"{duration:.3f}",
            "-i",
            str(source_video),
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            str(out_wav),
        ],
        capture_output=True,
        check=True,
    )
    return out_wav
