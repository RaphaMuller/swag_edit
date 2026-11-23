"""Unit tests for audio RMS dynamics, event classification, and transcript alignment."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from scipy.io import wavfile

from src.audio_intel.analyzer import AnalysisConfig, AudioEvent, analyze_audio
from src.audio_intel.diarizer import diarize_segments
from src.audio_intel.transcriber import (
    TranscriptSegment,
    WordTiming,
    align_transcriptions,
    build_dialogue_blocks,
)
from src.audio_intel.voiceprint import cosine_similarity, has_enrolled_voices

SAMPLE_RATE = 16000


def _write_wav(path: Path, samples: np.ndarray) -> Path:
    pcm = np.clip(samples * 32767.0, -32768, 32767).astype(np.int16)
    wavfile.write(str(path), SAMPLE_RATE, pcm)
    return path


def _sine_wave(duration_sec: float, amplitude: float, freq_hz: float = 440.0) -> np.ndarray:
    t = np.linspace(0.0, duration_sec, int(SAMPLE_RATE * duration_sec), endpoint=False)
    return (amplitude * np.sin(2.0 * np.pi * freq_hz * t)).astype(np.float32)


def test_detects_shout_and_abrupt_silence(tmp_path: Path) -> None:
    # 1s quiet -> 1.5s loud shout (~ -3 dBFS) -> 1.5s instant silence
    signal = np.concatenate(
        [
            np.zeros(SAMPLE_RATE * 1, dtype=np.float32),
            _sine_wave(1.5, amplitude=0.9),
            np.zeros(int(SAMPLE_RATE * 1.5), dtype=np.float32),
        ]
    )
    wav_path = _write_wav(tmp_path / "shout.wav", signal)

    duration, events = analyze_audio(wav_path, AnalysisConfig())

    assert duration == 4.0
    assert len(events) == 1
    evt = events[0]
    assert evt.id == "evt_001"
    assert evt.classification == "shout_reaction"
    assert evt.peak_rms_db > -10.0
    assert evt.abrupt_silence is True
    assert 0.75 <= evt.timestamp_start <= 1.25
    assert 2.25 <= evt.timestamp_end <= 2.75


def test_detects_clutch_tension_after_silence(tmp_path: Path) -> None:
    # 5s silence (< -35 dBFS) -> 1.5s loud peak (> -10 dBFS) -> 1s silence
    signal = np.concatenate(
        [
            np.zeros(SAMPLE_RATE * 5, dtype=np.float32),
            _sine_wave(1.5, amplitude=0.85),
            np.zeros(SAMPLE_RATE * 1, dtype=np.float32),
        ]
    )
    wav_path = _write_wav(tmp_path / "clutch.wav", signal)

    _duration, events = analyze_audio(wav_path, AnalysisConfig())

    assert len(events) == 1
    assert events[0].classification == "clutch_tension"


def test_aligns_transcript_and_upgrades_laughter(tmp_path: Path) -> None:
    # Moderate animated peak (~ -14 dBFS): amplitude ~ 0.28 -> RMS ~ 0.198 -> -14.07 dBFS
    signal = np.concatenate(
        [
            np.zeros(SAMPLE_RATE * 1, dtype=np.float32),
            _sine_wave(2.0, amplitude=0.28),
            np.zeros(SAMPLE_RATE * 1, dtype=np.float32),
        ]
    )
    wav_path = _write_wav(tmp_path / "laugh.wav", signal)

    _duration, events = analyze_audio(wav_path, AnalysisConfig())
    assert len(events) == 1
    assert events[0].classification == "animated_speech"

    segments = [
        TranscriptSegment(start=1.1, end=2.8, text="Olha como ele morreu kkkkk"),
    ]
    aligned = align_transcriptions(events, segments)

    assert aligned[0].classification == "laughter"
    assert "kkkkk" in aligned[0].transcription

    serialized = aligned[0].to_dict()
    assert set(serialized.keys()) == {
        "id",
        "timestamp_start",
        "timestamp_end",
        "peak_rms_db",
        "classification",
        "transcription",
        "abrupt_silence",
    }


def test_build_dialogue_blocks_separates_banter_from_peaks() -> None:
    segments = [
        TranscriptSegment(
            start=10.0,
            end=14.0,
            text="ei mano lembra daquela vez",
            words=(WordTiming(10.0, 10.4, "ei"), WordTiming(10.5, 11.0, "mano")),
        ),
        TranscriptSegment(start=15.0, end=19.0, text="que a gente perdeu o dragao"),
        TranscriptSegment(start=50.0, end=54.0, text="vai entra agora mata o Ryze"),
    ]
    events = [
        AudioEvent(
            id="evt_001",
            timestamp_start=51.0,
            timestamp_end=55.0,
            peak_rms_db=-8.0,
            classification="shout_reaction",
        )
    ]

    blocks = build_dialogue_blocks(segments, events=events, pause_gap_sec=3.0)

    assert len(blocks) == 2
    assert blocks[0].has_peak_event is False
    assert len(blocks[0].to_dict()["words"]) == 2
    assert "dragao" in blocks[0].text
    assert blocks[1].has_peak_event is True
    assert "Ryze" in blocks[1].text


def test_diarizer_separates_two_distinct_voice_pitches(tmp_path: Path) -> None:
    # Low voice (140Hz) at 0-1s and 2-3s; High voice (650Hz) at 1-2s and 3-4s
    signal = np.concatenate(
        [
            _sine_wave(1.0, amplitude=0.5, freq_hz=140.0),
            _sine_wave(1.0, amplitude=0.5, freq_hz=650.0),
            _sine_wave(1.0, amplitude=0.5, freq_hz=140.0),
            _sine_wave(1.0, amplitude=0.5, freq_hz=650.0),
        ]
    )
    wav_path = _write_wav(tmp_path / "voices.wav", signal)
    segments = [
        TranscriptSegment(0.05, 0.95, "voz um", (WordTiming(0.1, 0.5, "voz"),)),
        TranscriptSegment(1.05, 1.95, "voz dois", (WordTiming(1.1, 1.5, "dois"),)),
        TranscriptSegment(2.05, 2.95, "voz um de novo", (WordTiming(2.1, 2.5, "novo"),)),
        TranscriptSegment(3.05, 3.95, "voz dois de novo", (WordTiming(3.1, 3.5, "dois"),)),
    ]

    diarized = diarize_segments(wav_path, segments, num_speakers=2, use_voiceprints=False)

    assert diarized[0].speaker == diarized[2].speaker
    assert diarized[1].speaker == diarized[3].speaker
    assert diarized[0].speaker != diarized[1].speaker
    assert diarized[1].words[0].speaker == diarized[1].speaker


def test_voiceprint_cosine_similarity_and_empty_dir(tmp_path: Path) -> None:
    assert has_enrolled_voices(tmp_path) is False
    a = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    b = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    c = np.array([0.0, 1.0, 0.0], dtype=np.float32)
    assert abs(cosine_similarity(a, b) - 1.0) < 1e-5
    assert abs(cosine_similarity(a, c)) < 1e-5
