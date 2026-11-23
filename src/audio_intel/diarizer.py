"""Lightweight local speaker diarization via spectral voice signatures and SciPy hierarchical clustering."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import pdist

from src.audio_intel.analyzer import load_wav_mono
from src.audio_intel.transcriber import TranscriptSegment, WordTiming
from src.audio_intel.voiceprint import (
    DEFAULT_VOICES_DIR,
    VoiceprintMatcher,
    has_enrolled_voices,
)

EPSILON = 1e-10


def _extract_voice_signature(samples: np.ndarray, sample_rate: int) -> np.ndarray | None:
    """Extract a normalized 18-dim vocal timbre vector (16 log-spectral bands + centroid + ZCR)."""
    if len(samples) < int(sample_rate * 0.15):
        return None

    # Apply Hann window and compute real FFT power spectrum
    windowed = samples * np.hanning(len(samples))
    spectrum = np.abs(np.fft.rfft(windowed)) ** 2
    freqs = np.fft.rfftfreq(len(windowed), d=1.0 / sample_rate)

    # Focus on human vocal frequency range (80 Hz - 4000 Hz)
    vocal_mask = (freqs >= 80.0) & (freqs <= 4000.0)
    v_freqs = freqs[vocal_mask]
    v_spec = spectrum[vocal_mask]
    if len(v_spec) < 16 or float(np.sum(v_spec)) <= EPSILON:
        return None

    # 16 logarithmic frequency bands (captures fundamental pitch + formants F1-F3)
    band_edges = np.geomspace(80.0, 4000.0, 17)
    bands = np.zeros(16, dtype=np.float64)
    for i in range(16):
        mask = (v_freqs >= band_edges[i]) & (v_freqs < band_edges[i + 1])
        bands[i] = float(np.log10(np.mean(v_spec[mask]) + EPSILON)) if np.any(mask) else -10.0

    # Normalize band profile (removes loudness difference, preserves vocal timbre)
    bands = bands - np.mean(bands)
    band_std = float(np.std(bands)) + EPSILON
    bands = bands / band_std

    # Spectral centroid (normalized to [0, 1]) and zero-crossing rate
    centroid = float(np.sum(v_freqs * v_spec) / (np.sum(v_spec) + EPSILON)) / 4000.0
    zcr = float(np.mean(np.abs(np.diff(np.signbit(samples).astype(np.float32)))))

    return np.concatenate([bands, np.array([centroid * 4.0, zcr * 4.0], dtype=np.float64)])


def diarize_segments(
    wav_path: Path,
    segments: list[TranscriptSegment],
    max_speakers: int = 4,
    num_speakers: int | None = None,
    distance_threshold: float = 1.65,
    voices_dir: Path | None = DEFAULT_VOICES_DIR,
    use_voiceprints: bool = True,
) -> list[TranscriptSegment]:
    """Assign speaker labels to TranscriptSegments and their WordTimings.

    Prioritizes neural Voiceprint matching (real friend names) when samples exist in
    assets/voices/<name>/; otherwise falls back to spectral clustering (SPEAKER_00..0N).
    """
    if not segments:
        return []

    sample_rate, samples = load_wav_mono(Path(wav_path))

    # 1. Neural Voiceprint identification (recognizes friends by real name)
    if use_voiceprints and voices_dir is not None and has_enrolled_voices(voices_dir):
        matcher = VoiceprintMatcher(voices_dir=voices_dir)
        if matcher.voiceprints:
            labeled: list[TranscriptSegment] = []
            last_speaker = next(iter(matcher.voiceprints.keys()))
            for seg in segments:
                # Pad very short utterances slightly so the neural extractor has enough frames
                pad = 0.15 if (seg.end - seg.start) < 0.5 else 0.0
                s_idx = max(0, int((seg.start - pad) * sample_rate))
                e_idx = min(len(samples), int((seg.end + pad) * sample_rate))
                matched, _score = matcher.identify(samples[s_idx:e_idx], sample_rate=sample_rate)
                speaker = matched or last_speaker
                last_speaker = speaker
                new_words = tuple(
                    WordTiming(start=w.start, end=w.end, word=w.word, speaker=speaker)
                    for w in seg.words
                )
                labeled.append(
                    TranscriptSegment(
                        start=seg.start,
                        end=seg.end,
                        text=seg.text,
                        words=new_words,
                        speaker=speaker,
                    )
                )
            return labeled

    # 2. Fallback: unsupervised spectral clustering (SPEAKER_00..0N)
    signatures: list[np.ndarray] = []
    valid_seg_indices: list[int] = []

    for idx, seg in enumerate(segments):
        s_idx = max(0, int(seg.start * sample_rate))
        e_idx = min(len(samples), int(seg.end * sample_rate))
        sig = _extract_voice_signature(samples[s_idx:e_idx], sample_rate)
        if sig is not None:
            signatures.append(sig)
            valid_seg_indices.append(idx)

    seg_labels: dict[int, str] = {}
    if len(signatures) >= 2:
        matrix = np.vstack(signatures)
        distances = pdist(matrix, metric="cosine")
        distances = np.nan_to_num(distances, nan=0.0, posinf=1.0, neginf=0.0)
        z = linkage(distances, method="average")

        if num_speakers is not None and num_speakers >= 1:
            target_k = min(num_speakers, len(signatures))
            raw_clusters = fcluster(z, t=target_k, criterion="maxclust")
        else:
            raw_clusters = fcluster(z, t=min(0.45, distance_threshold / 4.0), criterion="distance")
            unique_count = len(set(raw_clusters.tolist()))
            if unique_count > max_speakers:
                raw_clusters = fcluster(z, t=max_speakers, criterion="maxclust")

        # Remap cluster IDs in order of first appearance -> SPEAKER_00, SPEAKER_01, ...
        remap: dict[int, str] = {}
        for seg_idx, cid in zip(valid_seg_indices, raw_clusters.tolist()):
            if cid not in remap:
                remap[cid] = f"SPEAKER_{len(remap):02d}"
            seg_labels[seg_idx] = remap[cid]
    elif len(signatures) == 1:
        seg_labels[valid_seg_indices[0]] = "SPEAKER_00"

    labeled_segments: list[TranscriptSegment] = []
    last_speaker = "SPEAKER_00"
    for idx, seg in enumerate(segments):
        speaker = seg_labels.get(idx, last_speaker)
        last_speaker = speaker
        new_words = tuple(
            WordTiming(start=w.start, end=w.end, word=w.word, speaker=speaker)
            for w in seg.words
        )
        labeled_segments.append(
            TranscriptSegment(
                start=seg.start,
                end=seg.end,
                text=seg.text,
                words=new_words,
                speaker=speaker,
            )
        )

    return labeled_segments
