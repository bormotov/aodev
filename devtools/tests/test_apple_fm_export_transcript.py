"""Tests for `aodev-devtools apple-fm export-transcript` (task 4.1)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import pytest
from aodev_devtools.apple_fm import _serialize_transcript, cmd_apple_fm_export_transcript


class _FakeSession:
    """A fake `applefoundationmodels.Session` recording its usage."""

    ready = True
    reason: str | None = None
    fail_generate = False
    instances: list[_FakeSession] = []

    def __init__(self, instructions: str | None = None, tools: Any = None) -> None:
        self.instructions = instructions
        self.tools = tools
        self.generated: list[str] = []
        self.closed = False
        self.transcript = [
            {"role": "user", "content": "hi"},
            {"role": "assistant", "content": "hello"},
        ]
        type(self).instances.append(self)

    @classmethod
    def is_ready(cls) -> bool:
        return cls.ready

    @classmethod
    def get_availability_reason(cls) -> str | None:
        return cls.reason

    def generate(self, prompt: str) -> str:
        if type(self).fail_generate:
            raise RuntimeError("generation failed")
        self.generated.append(prompt)
        return "hello"

    def close(self) -> None:
        self.closed = True


class _FakeSdk:
    """A fake `applefoundationmodels` module exposing the Session class."""

    def __init__(self) -> None:
        self.Session = _FakeSession


@pytest.fixture(autouse=True)
def _reset_fake_session() -> Any:
    _FakeSession.ready = True
    _FakeSession.reason = None
    _FakeSession.fail_generate = False
    _FakeSession.instances = []
    yield


def _args(output: Path, **kwargs: Any) -> argparse.Namespace:
    values = {"output": str(output), "prompt": None, "instructions": None}
    values.update(kwargs)
    return argparse.Namespace(**values)


def test_export_transcript_writes_sdk_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("aodev_devtools.apple_fm.load_sdk", lambda: _FakeSdk())
    output = tmp_path / "fixtures" / "transcript.json"

    exit_code = cmd_apple_fm_export_transcript(_args(output, prompt="hi", instructions="Be nice."))

    assert exit_code == 0
    session = _FakeSession.instances[0]
    assert session.instructions == "Be nice."
    assert session.generated == ["hi"]
    assert session.closed is True
    assert json.loads(output.read_text()) == [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "hello"},
    ]
    assert "Transcript exported" in capsys.readouterr().out


def test_export_transcript_uses_default_prompt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("aodev_devtools.apple_fm.load_sdk", lambda: _FakeSdk())
    output = tmp_path / "transcript.json"

    exit_code = cmd_apple_fm_export_transcript(_args(output))

    assert exit_code == 0
    assert _FakeSession.instances[0].generated == ["Hello, this is a transcript capture session."]


def test_export_transcript_reports_missing_sdk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail_load() -> Any:
        raise ImportError("No module named 'applefoundationmodels'")

    monkeypatch.setattr("aodev_devtools.apple_fm.load_sdk", fail_load)

    exit_code = cmd_apple_fm_export_transcript(_args(tmp_path / "t.json"))

    assert exit_code == 1
    assert "No module named 'applefoundationmodels'" in capsys.readouterr().err


def test_export_transcript_reports_unavailable_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _FakeSession.ready = False
    _FakeSession.reason = "model not ready"
    monkeypatch.setattr("aodev_devtools.apple_fm.load_sdk", lambda: _FakeSdk())

    exit_code = cmd_apple_fm_export_transcript(_args(tmp_path / "t.json"))

    assert exit_code == 1
    assert "model not ready" in capsys.readouterr().err


def test_export_transcript_reports_generation_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _FakeSession.fail_generate = True
    monkeypatch.setattr("aodev_devtools.apple_fm.load_sdk", lambda: _FakeSdk())

    exit_code = cmd_apple_fm_export_transcript(_args(tmp_path / "t.json"))

    assert exit_code == 1
    assert "generation failed" in capsys.readouterr().err


def test_serialize_transcript_handles_nested_values() -> None:
    class Thing:
        def __init__(self) -> None:
            self.value = 1

    assert _serialize_transcript(None) is None
    assert _serialize_transcript("text") == "text"
    assert _serialize_transcript([1, {"a": Thing()}]) == [1, {"a": {"value": 1}}]
