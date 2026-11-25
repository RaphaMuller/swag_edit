from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from src.vision.client import ask_vision_json


class _FakeHttpResponse:
    def __init__(self, body: dict) -> None:
        self._bytes = json.dumps(body).encode("utf-8")

    def read(self) -> bytes:
        return self._bytes

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_ask_vision_json_sends_schema_and_parses_response(tmp_path: Path) -> None:
    img1 = tmp_path / "before.jpg"
    img2 = tmp_path / "after.jpg"
    img1.write_bytes(b"\xff\xd8\xff\xd9")
    img2.write_bytes(b"\xff\xd8\xff\xd9")

    schema = {
        "type": "object",
        "properties": {"cards_visible": {"type": "boolean"}},
        "required": ["cards_visible"],
    }
    captured = {}

    def _fake_urlopen(req, timeout=120):
        captured["payload"] = json.loads(req.data.decode("utf-8"))
        return _FakeHttpResponse({"message": {"content": json.dumps({"cards_visible": True})}})

    with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
        res = ask_vision_json([img1, img2], prompt="Check cards", json_schema=schema)

    assert res.data == {"cards_visible": True}
    assert captured["payload"]["format"] == schema
    assert len(captured["payload"]["messages"][0]["images"]) == 2


def test_ask_vision_json_requires_images() -> None:
    with pytest.raises(ValueError):
        ask_vision_json([], prompt="Test", json_schema={"type": "object"})
