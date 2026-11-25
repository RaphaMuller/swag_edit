from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from src.audio.transcriber import transcribe_match, transcribe_track


@dataclass
class _FakeWord:
    word: str
    start: float
    end: float
    probability: float = 0.95


@dataclass
class _FakeSegment:
    start: float
    end: float
    text: str
    words: list[_FakeWord]


class _FakeWhisperModel:
    def __init__(self, responses: dict[str, list[_FakeSegment]]) -> None:
        self.responses = responses
        self.calls: list[dict] = []

    def transcribe(self, audio_path: str, **kwargs):
        self.calls.append({"audio_path": audio_path, **kwargs})
        key = Path(audio_path).name
        return self.responses.get(key, []), {"language": kwargs.get("language", "pt")}


def test_transcribe_track_applies_video_offset_and_skips_empty(tmp_path: Path) -> None:
    wav = tmp_path / "rapha.wav"
    wav.write_bytes(b"RIFF")

    fake = _FakeWhisperModel(
        {
            "rapha.wav": [
                _FakeSegment(start=1.0, end=2.0, text="   ", words=[]),
                _FakeSegment(
                    start=2.5,
                    end=3.75,
                    text="  Olha esse dano! ",
                    words=[
                        _FakeWord("Olha", 2.5, 2.8, 0.98),
                        _FakeWord("esse", 2.85, 3.1, 0.94),
                        _FakeWord("dano!", 3.15, 3.75, 0.99),
                    ],
                ),
            ]
        }
    )

    lines = transcribe_track(
        wav_path=wav,
        speaker="Rapha",
        user_id="123",
        offset_ms=1500.0,
        model=fake,
        decode_with_ffmpeg=False,
    )

    assert len(lines) == 1
    line = lines[0]
    assert line.speaker == "Rapha"
    assert line.user_id == "123"
    assert line.text == "Olha esse dano!"
    assert line.start_ms == 4000
    assert line.end_ms == 5250
    assert [w.word for w in line.words] == ["Olha", "esse", "dano!"]
    assert line.words[0].start_ms == 4000
    assert line.words[-1].end_ms == 5250
    assert fake.calls[0]["word_timestamps"] is True
    assert fake.calls[0]["vad_filter"] is True


def test_transcribe_match_merges_speakers_chronologically_and_writes_json(tmp_path: Path) -> None:
    rapha_wav = tmp_path / "rapha.wav"
    amigo_wav = tmp_path / "amigo.wav"
    rapha_wav.write_bytes(b"RIFF")
    amigo_wav.write_bytes(b"RIFF")

    fake = _FakeWhisperModel(
        {
            "rapha.wav": [
                _FakeSegment(start=5.0, end=6.0, text="Matei!", words=[]),
                _FakeSegment(start=1.0, end=2.0, text="Vou entrar", words=[]),
            ],
            "amigo.wav": [
                _FakeSegment(start=2.5, end=3.5, text="To indo junto", words=[]),
            ],
        }
    )

    out_json = tmp_path / "out" / "transcript.json"
    result = transcribe_match(
        tracks=[
            {"wav_path": str(rapha_wav), "speaker": "Rapha", "user_id": "123"},
            {"wav_path": str(amigo_wav), "speaker": "AmigoA", "user_id": "456"},
        ],
        session_id="rec_001",
        marker_name="Partida 1",
        video_offset_ms=1000.0,
        output_json=out_json,
        model=fake,
        decode_with_ffmpeg=False,
    )

    assert [(l.speaker, l.start_ms, l.text) for l in result.lines] == [
        ("Rapha", 2000, "Vou entrar"),
        ("AmigoA", 3500, "To indo junto"),
        ("Rapha", 6000, "Matei!"),
    ]
    assert out_json.is_file()
    saved = json.loads(out_json.read_text(encoding="utf-8"))
    assert saved["session_id"] == "rec_001"
    assert len(saved["lines"]) == 3


def test_transcribe_track_skips_pre_video_lines(tmp_path: Path) -> None:
    wav = tmp_path / "rapha.wav"
    wav.write_bytes(b"RIFF")

    fake = _FakeWhisperModel(
        {
            "rapha.wav": [
                _FakeSegment(start=1.0, end=5.0, text="Antes do OBS", words=[]),
                _FakeSegment(start=12.0, end=14.0, text="Ja gravando", words=[]),
            ]
        }
    )

    lines = transcribe_track(
        wav_path=wav,
        speaker="Rapha",
        user_id="123",
        offset_ms=-10_000.0,
        model=fake,
        decode_with_ffmpeg=False,
    )

    assert len(lines) == 1
    assert lines[0].text == "Ja gravando"
    assert lines[0].start_ms == 2000
    assert lines[0].end_ms == 4000
