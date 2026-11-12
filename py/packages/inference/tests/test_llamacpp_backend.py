"""Unit tests for the LlamaCppBackend using a fake model factory."""

from typing import Any

import pytest
from aodev_core.domain import (
    CompletionRequest,
    Done,
    TextPart,
    ToolCallChunk,
    UserMessage,
)
from aodev_core.errors import BackendError, BackendErrorKind
from aodev_core.protocols import IdGenerator
from aodev_inference.llamacpp.backend import LlamaCppBackend


class SequentialIds(IdGenerator):
    def __init__(self, prefix: str = "call") -> None:
        self._prefix = prefix
        self._count = 0

    def new_id(self) -> str:
        self._count += 1
        return f"{self._prefix}-{self._count}"


class FakeModel:
    """A fake llama.cpp model that streams canned chunks."""

    def __init__(self, chunks: list[dict[str, Any]]) -> None:
        self._chunks = chunks
        self.created = False
        self.destroyed = False

    def create_chat_completion(self, **kwargs: Any):
        self.created = True
        return iter(self._chunks)

    def destroy(self) -> None:
        self.destroyed = True


def text_chunks(text: str) -> list[dict[str, Any]]:
    return [
        {"choices": [{"delta": {"content": text}, "finish_reason": None}]},
        {"choices": [{"delta": {}, "finish_reason": "stop"}]},
    ]


def tool_chunks() -> list[dict[str, Any]]:
    return [
        {
            "choices": [
                {
                    "delta": {
                        "tool_calls": [
                            {
                                "id": "call-1",
                                "function": {"name": "echo", "arguments": {"raw": "a"}},
                            }
                        ]
                    },
                    "finish_reason": None,
                }
            ]
        },
        {"choices": [{"delta": {}, "finish_reason": "stop"}]},
    ]


async def collect(backend, request):
    return [chunk async for chunk in backend.stream(request)]


def text_request():
    return CompletionRequest(messages=(UserMessage(id="m1", content=(TextPart("hello"),)),))


async def test_streamed_text_emits_text_delta() -> None:
    model = FakeModel(text_chunks("hello world"))
    backend = LlamaCppBackend(
        backend_id="llamacpp",
        model_path="/models/llama.gguf",
        model_factory=lambda: model,
    )
    chunks = await collect(backend, text_request())

    assert [chunk.text for chunk in chunks[:-1]] == ["hello world"]
    assert isinstance(chunks[-1], Done)
    assert chunks[-1].finish_reason == "stop"
    assert model.created is True


async def test_tool_call_emitted_as_chunk() -> None:
    model = FakeModel(tool_chunks())
    backend = LlamaCppBackend(
        backend_id="llamacpp",
        model_path="/models/llama.gguf",
        supports_tools=True,
        model_factory=lambda: model,
    )
    chunks = await collect(backend, text_request())

    assert isinstance(chunks[0], ToolCallChunk)
    assert chunks[0].call.id == "call-1"
    assert chunks[0].call.name == "echo"
    assert chunks[0].call.arguments == {"raw": "a"}
    assert isinstance(chunks[-1], Done)


async def test_tools_rejected_when_supports_tools_false() -> None:
    from aodev_core.domain import ToolSpec

    model = FakeModel(text_chunks("hello"))
    backend = LlamaCppBackend(
        backend_id="llamacpp",
        model_path="/models/llama.gguf",
        supports_tools=False,
        model_factory=lambda: model,
    )
    request = CompletionRequest(
        messages=(UserMessage(id="m1", content=(TextPart("hello"),)),),
        tools=(ToolSpec(name="echo"),),
    )
    with pytest.raises(BackendError) as excinfo:
        await collect(backend, request)

    assert excinfo.value.kind is BackendErrorKind.REJECTED


async def test_missing_model_file_is_model_not_found() -> None:
    backend = LlamaCppBackend(
        backend_id="llamacpp",
        model_path="/nonexistent/model.gguf",
    )
    with pytest.raises(BackendError) as excinfo:
        await collect(backend, text_request())

    assert excinfo.value.kind is BackendErrorKind.MODEL_NOT_FOUND


async def test_cancellation_stops_stream() -> None:
    chunks_list = text_chunks("delta-1") + text_chunks("delta-2")
    model = FakeModel(chunks_list)
    backend = LlamaCppBackend(
        backend_id="llamacpp",
        model_path="/models/llama.gguf",
        model_factory=lambda: model,
    )
    stream = backend.stream(text_request())
    first = await anext(stream)
    assert first.text == "delta-1"
    await stream.aclose()


async def test_aclose_releases_model() -> None:
    model = FakeModel(text_chunks("hello"))
    backend = LlamaCppBackend(
        backend_id="llamacpp",
        model_path="/models/llama.gguf",
        model_factory=lambda: model,
    )
    await collect(backend, text_request())
    assert model.created is True
    assert model.destroyed is False

    await backend.aclose()
    assert backend._model is None


async def test_check_reports_available_for_existing_file(tmp_path) -> None:
    model_file = tmp_path / "model.gguf"
    model_file.write_bytes(b"\x00" * 100)

    backend = LlamaCppBackend(
        backend_id="llamacpp",
        model_path=str(model_file),
    )
    status = await backend.check()

    assert status.ok is True
    assert model_file.name in status.detail


async def test_check_reports_missing_file() -> None:
    backend = LlamaCppBackend(
        backend_id="llamacpp",
        model_path="/nonexistent/model.gguf",
    )
    status = await backend.check()

    assert status.ok is False
    assert "not found" in status.detail


async def test_check_resolves_model_from_hub(tmp_path, monkeypatch) -> None:
    """check() resolves a Hugging Face model id before inspecting the file."""

    from aodev_inference.llamacpp import backend as backend_mod

    model_file = tmp_path / "model.gguf"
    model_file.write_bytes(b"\x00" * 100)
    monkeypatch.setattr(
        backend_mod,
        "_resolve_model_from_hub",
        lambda model_id: str(model_file),
    )

    backend = LlamaCppBackend(
        backend_id="llamacpp",
        model="meta-llama/Llama-2-7b-chat-hf",
    )
    status = await backend.check()

    assert status.ok is True
    assert model_file.name in status.detail


async def test_model_param_resolves_from_cache(tmp_path, monkeypatch):
    """Model specified by HF Hub name resolves from local HF cache."""
    from aodev_inference.llamacpp import backend as backend_mod

    # Patch _resolve_model_from_hub to return a fake path
    monkeypatch.setattr(
        backend_mod,
        "_resolve_model_from_hub",
        lambda model_id: (
            "/cached/models--meta-llama--Llama-2-7b-chat-hf/snapshots/abc123/model.gguf"
        ),
    )

    model = FakeModel(text_chunks("hello"))
    backend = LlamaCppBackend(
        backend_id="llamacpp",
        model="meta-llama/Llama-2-7b-chat-hf",
        model_factory=lambda: model,
    )

    chunks = await collect(backend, text_request())
    assert [chunk.text for chunk in chunks[:-1]] == ["hello"]
    assert isinstance(chunks[-1], Done)
    assert model.created is True


async def test_resolve_model_from_hub_download_on_miss(tmp_path, monkeypatch):
    """_resolve_model_from_hub downloads model when not in cache."""
    from aodev_inference.llamacpp import backend as backend_mod

    downloaded = []

    def fake_hf_hub_download(repo_id, filename):
        assert repo_id == "meta-llama/Llama-2-7b-chat-hf"
        assert filename.endswith(".gguf")
        downloaded.append((repo_id, filename))
        return f"/downloaded/{filename}"

    def fake_list_repo_files(repo_id):
        return ["model.gguf", "config.json"]

    monkeypatch.setattr("huggingface_hub.hf_hub_download", fake_hf_hub_download)
    monkeypatch.setattr("huggingface_hub.list_repo_files", fake_list_repo_files)

    result = backend_mod._resolve_model_from_hub("meta-llama/Llama-2-7b-chat-hf")
    assert result == "/downloaded/model.gguf"
    assert len(downloaded) == 1
    assert downloaded[0][0] == "meta-llama/Llama-2-7b-chat-hf"


async def test_resolve_model_from_hub_missing_model(tmp_path, monkeypatch):
    """_resolve_model_from_hub raises ModelNotFound for missing HF model."""
    from aodev_inference.llamacpp.backend import _resolve_model_from_hub

    def fake_list_repo_files(repo_id):
        raise Exception("Not found")

    monkeypatch.setattr("huggingface_hub.list_repo_files", fake_list_repo_files)

    with pytest.raises(BackendError) as excinfo:
        _resolve_model_from_hub("nonexistent/model")

    assert excinfo.value.kind is BackendErrorKind.MODEL_NOT_FOUND


async def test_resolve_model_from_hub_cache_hit(tmp_path, monkeypatch):
    """_resolve_model_from_hub finds GGUF file in local HF cache."""
    from aodev_inference.llamacpp.backend import _resolve_model_from_hub

    cache_dir = tmp_path / ".cache" / "huggingface" / "hub"
    cache_dir.mkdir(parents=True)
    model_dir = cache_dir / "models--meta-llama--Llama-2-7b-chat-hf" / "snapshots" / "abc123"
    model_dir.mkdir(parents=True)
    (model_dir / "model.gguf").write_bytes(b"\x00" * 100)

    monkeypatch.setenv("HOME", str(tmp_path))
    result = _resolve_model_from_hub("meta-llama/Llama-2-7b-chat-hf")
    assert result == str(model_dir / "model.gguf")
