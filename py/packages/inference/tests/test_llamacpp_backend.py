"""Unit tests for the LlamaCppBackend using a fake model factory."""

import asyncio
import sys
import threading
from types import SimpleNamespace
from typing import Any

import pytest
from aodev_core.domain import (
    CompletionRequest,
    Done,
    ReasoningDelta,
    TextDelta,
    TextPart,
    ToolCallChunk,
    UserMessage,
)
from aodev_core.errors import BackendError, BackendErrorKind
from aodev_core.protocols import IdGenerator
from aodev_inference.llamacpp.backend import LlamaCppBackend


@pytest.mark.parametrize("n_ctx", [0, 4096])
async def test_llama_constructor_receives_context_setting(monkeypatch, n_ctx: int) -> None:
    received: dict[str, Any] = {}

    def fake_llama(**kwargs: Any) -> FakeModel:
        received.update(kwargs)
        return FakeModel(text_chunks("ok"))

    monkeypatch.setitem(sys.modules, "llama_cpp", SimpleNamespace(Llama=fake_llama))
    monkeypatch.setattr("aodev_inference.llamacpp.backend._gguf_size", lambda _: 1)
    backend = LlamaCppBackend(backend_id="llamacpp", model_path="/models/model.gguf", n_ctx=n_ctx)

    await backend._ensure_loaded()

    assert received["n_ctx"] == n_ctx


def test_backend_constructor_defaults_to_metadata_context() -> None:
    backend = LlamaCppBackend(backend_id="llamacpp")
    assert backend._n_ctx == 0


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


async def test_json_tool_call_content_frame_emitted_as_chunk() -> None:
    import json

    from aodev_core.domain import ToolSpec

    model = FakeModel(
        text_chunks(
            "<tool_call>"
            + json.dumps({"name": "ask_user", "arguments": {"questions": []}})
            + "</tool_call>"
        )
    )
    backend = LlamaCppBackend(
        backend_id="llamacpp",
        model_path="/models/llama.gguf",
        supports_tools=True,
        model_factory=lambda: model,
    )
    request = CompletionRequest(
        messages=text_request().messages,
        tools=(ToolSpec(name="ask_user"),),
    )

    chunks = await collect(backend, request)

    assert isinstance(chunks[0], ToolCallChunk)
    assert chunks[0].call.name == "ask_user"
    assert chunks[0].call.arguments == {"questions": []}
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


async def test_unset_model_fails_readiness_and_generation_before_import() -> None:
    backend = LlamaCppBackend(backend_id="llamacpp")
    status = await backend.check()
    assert not status.ok
    assert "Set model_path to a GGUF file or model to a Hugging Face model ID" in status.detail
    with pytest.raises(BackendError) as excinfo:
        [chunk async for chunk in backend.stream(text_request())]
    assert excinfo.value.kind is BackendErrorKind.MODEL_REQUIRED
    assert status.detail == excinfo.value.detail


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


async def test_streamed_deltas_are_marked_incremental() -> None:
    model = FakeModel(text_chunks("hello world"))
    backend = LlamaCppBackend(
        backend_id="llamacpp",
        model_path="/models/llama.gguf",
        model_factory=lambda: model,
    )
    chunks = await collect(backend, text_request())

    deltas = [chunk for chunk in chunks if isinstance(chunk, (TextDelta, ReasoningDelta))]
    assert deltas
    assert all(delta.incremental for delta in deltas)


class GatedFakeModel(FakeModel):
    """A fake model whose stream pauses after the first yielded chunk."""

    def __init__(self, chunks: list[dict[str, Any]]) -> None:
        super().__init__(chunks)
        self.gate = threading.Event()
        self.consumed = 0

    def create_chat_completion(self, **kwargs: Any):
        self.created = True

        def generate():
            for index, chunk in enumerate(self._chunks):
                if index >= 1:
                    self.gate.wait(timeout=5.0)
                self.consumed += 1
                yield chunk

        return generate()


async def test_early_close_stops_the_worker_at_a_token_boundary() -> None:
    chunks = [
        {"choices": [{"delta": {"content": f"delta-{index}"}, "finish_reason": None}]}
        for index in range(8)
    ]
    chunks.append({"choices": [{"delta": {}, "finish_reason": "stop"}]})
    model = GatedFakeModel(chunks)
    backend = LlamaCppBackend(
        backend_id="llamacpp",
        model_path="/models/llama.gguf",
        model_factory=lambda: model,
    )

    stream = backend.stream(text_request())
    first = await anext(stream)
    assert isinstance(first, TextDelta)
    assert first.incremental is True
    assert model.consumed == 1

    # Closing sets the cancellation flag first, then waits for the worker;
    # release the gate so the worker observes it at the next token boundary.
    closing = asyncio.create_task(stream.aclose())
    await asyncio.sleep(0)
    model.gate.set()
    await closing

    assert model.consumed == 2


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
    assert model.destroyed is True


async def test_request_model_is_used_without_a_backend_default(monkeypatch) -> None:
    from aodev_inference.llamacpp import backend as backend_module

    model = FakeModel(text_chunks("selected"))
    resolved = []
    monkeypatch.setattr(
        backend_module,
        "_resolve_model_from_hub",
        lambda model_id: resolved.append(model_id) or f"/cache/{model_id.split('/')[-1]}.gguf",
    )
    backend = LlamaCppBackend(
        backend_id="llamacpp",
        model_factory=lambda: model,
    )
    request = CompletionRequest(
        messages=(UserMessage(id="m1", content=(TextPart("hello"),)),),
        model="org/selected-model",
    )

    chunks = await collect(backend, request)

    assert resolved == ["org/selected-model"]
    assert model.created is True
    assert isinstance(chunks[-1], Done)
    assert chunks[-1].model == "selected-model.gguf"


async def test_switching_request_models_releases_previous_native_model(monkeypatch) -> None:
    from aodev_inference.llamacpp import backend as backend_module

    models = [FakeModel(text_chunks("first")), FakeModel(text_chunks("second"))]
    monkeypatch.setattr(
        backend_module,
        "_resolve_model_from_hub",
        lambda model_id: f"/cache/{model_id.split('/')[-1]}.gguf",
    )
    backend = LlamaCppBackend(
        backend_id="llamacpp",
        model_path="/models/configured.gguf",
        model_factory=lambda: models.pop(0),
    )

    await collect(backend, CompletionRequest(messages=text_request().messages, model="org/first"))
    first_model = backend._model_obj
    assert first_model is not None
    assert first_model.destroyed is False

    await collect(backend, CompletionRequest(messages=text_request().messages, model="org/second"))
    assert first_model.destroyed is True
    assert backend._loaded_model_path == "/cache/second.gguf"

    current_model = backend._model_obj
    await backend.aclose()
    assert current_model is not None and current_model.destroyed is True


async def test_model_switch_waits_until_the_current_generation_finishes(monkeypatch) -> None:
    from aodev_inference.llamacpp import backend as backend_module

    first_model = GatedFakeModel(text_chunks("first"))
    second_model = FakeModel(text_chunks("second"))
    created = []
    monkeypatch.setattr(
        backend_module,
        "_resolve_model_from_hub",
        lambda model_id: f"/cache/{model_id.split('/')[-1]}.gguf",
    )

    def model_factory():
        model = (first_model, second_model)[len(created)]
        created.append(model)
        return model

    backend = LlamaCppBackend(backend_id="llamacpp", model_factory=model_factory)
    first_stream = backend.stream(
        CompletionRequest(messages=text_request().messages, model="org/first")
    )
    first_delta = await anext(first_stream)
    assert isinstance(first_delta, TextDelta)

    second_generation = asyncio.create_task(
        collect(
            backend,
            CompletionRequest(messages=text_request().messages, model="org/second"),
        )
    )
    await asyncio.sleep(0.01)
    assert created == [first_model]
    assert first_model.destroyed is False

    first_model.gate.set()
    first_rest = [chunk async for chunk in first_stream]
    second_chunks = await second_generation

    assert isinstance(first_rest[-1], Done)
    assert isinstance(second_chunks[-1], Done)
    assert first_model.destroyed is True
    assert second_model.created is True
    await backend.aclose()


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


async def test_resolve_model_from_hub_downloads_requested_quantization(monkeypatch) -> None:
    from aodev_inference.llamacpp.backend import _resolve_model_from_hub

    downloaded: list[tuple[str, str]] = []
    repo_id = "ibm-granite/granite-4.0-h-350m-GGUF"

    def fake_list_repo_files(requested_repo: str) -> list[str]:
        assert requested_repo == repo_id
        return [
            "granite-4.0-h-350m-Q2_K.gguf",
            "granite-4.0-h-350m-Q4_K_M.gguf",
        ]

    def fake_download(*, repo_id: str, filename: str) -> str:
        downloaded.append((repo_id, filename))
        return f"/downloaded/{filename}"

    monkeypatch.setattr("huggingface_hub.list_repo_files", fake_list_repo_files)
    monkeypatch.setattr("huggingface_hub.hf_hub_download", fake_download)
    monkeypatch.setattr(
        "aodev_inference.llamacpp.backend.os.path.expanduser", lambda _: "/empty/hf-cache"
    )

    result = _resolve_model_from_hub(f"{repo_id}:Q4_K_M")

    assert result == "/downloaded/granite-4.0-h-350m-Q4_K_M.gguf"
    assert downloaded == [(repo_id, "granite-4.0-h-350m-Q4_K_M.gguf")]


async def test_resolve_model_from_hub_missing_model(tmp_path, monkeypatch):
    """_resolve_model_from_hub raises ModelNotFound for missing HF model."""
    import httpx
    from aodev_inference.llamacpp.backend import _resolve_model_from_hub
    from huggingface_hub.utils import RepositoryNotFoundError

    def fake_list_repo_files(repo_id):
        response = httpx.Response(404, request=httpx.Request("GET", "https://huggingface.co"))
        raise RepositoryNotFoundError("Not found", response=response)

    monkeypatch.setattr("huggingface_hub.list_repo_files", fake_list_repo_files)

    with pytest.raises(BackendError) as excinfo:
        _resolve_model_from_hub("nonexistent/model")

    assert excinfo.value.kind is BackendErrorKind.MODEL_NOT_FOUND


@pytest.mark.parametrize(
    ("has_gguf", "kind", "expected"),
    [
        (False, BackendErrorKind.MODEL_NOT_FOUND, "has no GGUF files"),
        (True, BackendErrorKind.LOAD_FAILED, "Could not download the GGUF"),
    ],
)
async def test_hub_resolution_failure_survives_generation_and_checks(
    monkeypatch, has_gguf, kind, expected
):
    monkeypatch.setattr(
        "huggingface_hub.list_repo_files", lambda _: ["test.gguf"] if has_gguf else ["config.json"]
    )

    def fail_download(**_kwargs):
        raise OSError("private artifact URL and exception")

    monkeypatch.setattr("huggingface_hub.hf_hub_download", fail_download)
    backend = LlamaCppBackend(backend_id="llamacpp", model="fixture/model")
    with pytest.raises(BackendError) as caught:
        await collect(backend, text_request())
    assert caught.value.kind is kind
    assert expected in caught.value.detail
    assert "fixture/model" in caught.value.detail
    assert "private" not in caught.value.detail
    for load in (False, True):
        status = await backend.check(load=load)
        assert not status.ok and status.detail == caught.value.detail


async def test_corrupt_gguf_fails_loading_without_echoing_native_exception(tmp_path, monkeypatch):
    model_path = tmp_path / "corrupt.gguf"
    model_path.write_bytes(b"corrupt")

    def fail_load(**_kwargs):
        raise ValueError("cannot read /private/path/corrupt.gguf")

    monkeypatch.setattr("llama_cpp.Llama", fail_load)
    backend = LlamaCppBackend(backend_id="llamacpp", model_path=str(model_path))
    assert (await backend.check()).ok
    with pytest.raises(BackendError) as caught:
        await collect(backend, text_request())
    assert caught.value.kind is BackendErrorKind.LOAD_FAILED
    assert "corrupt.gguf" in caught.value.detail and "private" not in caught.value.detail
    assert "ValueError: cannot read <path>" in caught.value.detail
    full_check = await backend.check(load=True)
    assert not full_check.ok and full_check.detail == caught.value.detail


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


async def test_resolve_model_from_hub_cache_selects_requested_quantization(tmp_path, monkeypatch):
    from aodev_inference.llamacpp.backend import _resolve_model_from_hub

    cache_dir = tmp_path / ".cache" / "huggingface" / "hub"
    model_dir = cache_dir / "models--ibm-granite--granite-4.0-h-350m-GGUF" / "snapshots" / "abc123"
    model_dir.mkdir(parents=True)
    for filename in ("granite-4.0-h-350m-Q2_K.gguf", "granite-4.0-h-350m-Q4_K_M.gguf"):
        (model_dir / filename).write_bytes(b"\x00" * 100)
    monkeypatch.setenv("HOME", str(tmp_path))

    result = _resolve_model_from_hub("ibm-granite/granite-4.0-h-350m-GGUF:Q4_K_M")

    assert result == str(model_dir / "granite-4.0-h-350m-Q4_K_M.gguf")


def fragmented_tool_chunks() -> list[dict[str, Any]]:
    """One call streamed as index-keyed name and JSON argument fragments."""
    return [
        {
            "choices": [
                {
                    "delta": {
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": "call-1",
                                "function": {"name": "echo", "arguments": '{"raw": '},
                            }
                        ]
                    },
                    "finish_reason": None,
                }
            ]
        },
        {
            "choices": [
                {
                    "delta": {"tool_calls": [{"index": 0, "function": {"arguments": '"a"}'}}]},
                    "finish_reason": None,
                }
            ]
        },
        {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
    ]


async def test_fragmented_tool_calls_are_assembled_before_done() -> None:
    model = FakeModel(fragmented_tool_chunks())
    backend = LlamaCppBackend(
        backend_id="llamacpp",
        model_path="/models/llama.gguf",
        supports_tools=True,
        model_factory=lambda: model,
        ids=SequentialIds(),
    )
    chunks = await collect(backend, text_request())

    assert len(chunks) == 2
    assert isinstance(chunks[0], ToolCallChunk)
    assert chunks[0].call.id == "call-1"
    assert chunks[0].call.name == "echo"
    assert chunks[0].call.arguments == {"raw": "a"}
    assert isinstance(chunks[-1], Done)
    assert chunks[-1].finish_reason == "tool_calls"


async def test_json_argument_strings_are_parsed() -> None:
    model = FakeModel(
        [
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "function": {"name": "echo", "arguments": '{"raw": "z"}'},
                                }
                            ]
                        },
                        "finish_reason": None,
                    }
                ]
            },
            {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
        ]
    )
    backend = LlamaCppBackend(
        backend_id="llamacpp",
        model_path="/models/llama.gguf",
        supports_tools=True,
        model_factory=lambda: model,
        ids=SequentialIds(),
    )
    chunks = await collect(backend, text_request())

    assert chunks[0].call.arguments == {"raw": "z"}


async def test_interleaved_indices_are_emitted_in_index_order() -> None:
    model = FakeModel(
        [
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {"index": 1, "function": {"name": "ls", "arguments": "{}"}},
                            ]
                        },
                        "finish_reason": None,
                    }
                ]
            },
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "id": "first",
                                    "function": {"name": "cd", "arguments": '{"path": "."}'},
                                },
                            ]
                        },
                        "finish_reason": None,
                    }
                ]
            },
            {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
        ]
    )
    backend = LlamaCppBackend(
        backend_id="llamacpp",
        model_path="/models/llama.gguf",
        supports_tools=True,
        model_factory=lambda: model,
        ids=SequentialIds(prefix="gen"),
    )
    chunks = await collect(backend, text_request())

    calls = [chunk.call for chunk in chunks if isinstance(chunk, ToolCallChunk)]
    assert [(c.id, c.name) for c in calls] == [("first", "cd"), ("gen-1", "ls")]
    assert isinstance(chunks[-1], Done)


async def test_malformed_completion_fails_without_dispatch() -> None:
    """Invalid JSON arguments fail with bad_response and dispatch no call."""
    model = FakeModel(
        [
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "id": "call-1",
                                    "function": {"name": "echo", "arguments": '{"raw": SECRET'},
                                }
                            ]
                        },
                        "finish_reason": None,
                    }
                ]
            },
            {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
        ]
    )
    backend = LlamaCppBackend(
        backend_id="llamacpp",
        model_path="/models/llama.gguf",
        supports_tools=True,
        model_factory=lambda: model,
        ids=SequentialIds(),
    )
    seen = []
    with pytest.raises(BackendError) as excinfo:
        async for chunk in backend.stream(text_request()):
            seen.append(chunk)

    assert excinfo.value.kind is BackendErrorKind.BAD_RESPONSE
    assert "SECRET" not in str(excinfo.value)
    assert not any(isinstance(chunk, ToolCallChunk) for chunk in seen)


async def test_incomplete_structured_arguments_fail_with_bad_response() -> None:
    """Generation ending before the arguments finish dispatches nothing."""
    model = FakeModel(
        [
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "id": "call-1",
                                    "function": {"name": "echo", "arguments": '{"raw": '},
                                },
                            ]
                        },
                        "finish_reason": None,
                    }
                ]
            },
            {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
        ]
    )
    backend = LlamaCppBackend(
        backend_id="llamacpp",
        model_path="/models/llama.gguf",
        supports_tools=True,
        model_factory=lambda: model,
        ids=SequentialIds(),
    )
    seen = []
    with pytest.raises(BackendError) as excinfo:
        async for chunk in backend.stream(text_request()):
            seen.append(chunk)

    assert excinfo.value.kind is BackendErrorKind.BAD_RESPONSE
    assert not any(isinstance(chunk, ToolCallChunk) for chunk in seen)


async def test_cancellation_discards_pending_calls() -> None:
    chunks_list = [
        {
            "choices": [
                {
                    "delta": {
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": "call-1",
                                "function": {"name": "echo", "arguments": '{"raw": '},
                            },
                        ]
                    },
                    "finish_reason": None,
                }
            ]
        },
        {"choices": [{"delta": {"content": "still streaming"}, "finish_reason": None}]},
        {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
    ]
    model = FakeModel(chunks_list)
    backend = LlamaCppBackend(
        backend_id="llamacpp",
        model_path="/models/llama.gguf",
        supports_tools=True,
        model_factory=lambda: model,
        ids=SequentialIds(),
    )
    stream = backend.stream(text_request())
    seen = []
    async for chunk in stream:
        seen.append(chunk)
        if getattr(chunk, "text", None) == "still streaming":
            break
    await stream.aclose()

    assert not any(isinstance(chunk, ToolCallChunk) for chunk in seen)
    assert isinstance(seen[-1], TextDelta)


async def test_text_streaming_still_flows_alongside_tool_calls() -> None:
    model = FakeModel(
        [
            {"choices": [{"delta": {"content": "thinking"}, "finish_reason": None}]},
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "id": "call-1",
                                    "function": {"name": "echo", "arguments": "{}"},
                                },
                            ]
                        },
                        "finish_reason": None,
                    }
                ]
            },
            {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
        ]
    )
    backend = LlamaCppBackend(
        backend_id="llamacpp",
        model_path="/models/llama.gguf",
        supports_tools=True,
        model_factory=lambda: model,
        ids=SequentialIds(),
    )
    chunks = await collect(backend, text_request())

    assert [type(chunk).__name__ for chunk in chunks] == [
        "TextDelta",
        "ToolCallChunk",
        "Done",
    ]
    assert chunks[0].text == "thinking"


def gemma_frame_chunks(frame_text: str) -> list[dict[str, Any]]:
    """Stream a Gemma 4 tool-call frame inside response content."""
    return [
        {"choices": [{"delta": {"content": frame_text}, "finish_reason": None}]},
        {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
    ]


Q = '<|"|>'


def gemma_call_frame(name: str, arguments: str) -> str:
    """One Gemma 4 tool-call frame per the model's canonical template."""
    return f"<|tool_call>call:{name}{{{arguments}}}<tool_call|>"


def tools_request():
    from aodev_core.domain import ToolSpec

    return CompletionRequest(
        messages=(UserMessage(id="m1", content=(TextPart("hello"),)),),
        tools=(ToolSpec(name="cd"),),
    )


def gemma_backend(model, **kwargs):
    return LlamaCppBackend(
        backend_id="llamacpp",
        model_path="/models/llama.gguf",
        chat_format="gemma",
        supports_tools=True,
        model_factory=lambda: model,
        ids=SequentialIds(prefix="gen"),
        **kwargs,
    )


async def test_gemma_frame_in_content_becomes_a_typed_call() -> None:
    frame_text = gemma_call_frame("cd", "path:" + Q + "src" + Q)
    model = FakeModel(gemma_frame_chunks("prefix " + frame_text + " suffix"))
    chunks = await collect(gemma_backend(model), tools_request())

    text = "".join(chunk.text for chunk in chunks if isinstance(chunk, TextDelta))
    calls = [chunk.call for chunk in chunks if isinstance(chunk, ToolCallChunk)]
    assert text == "prefix  suffix"
    assert [(c.name, c.arguments) for c in calls] == [("cd", {"path": "src"})]
    assert calls[0].id == "gen-1"
    assert isinstance(chunks[-1], Done)


async def test_gemma_frame_split_across_content_deltas() -> None:
    frame_text = gemma_call_frame("echo", "raw:" + Q + "a" + Q)
    cut = len("<|tool_call>call:") + 10
    model = FakeModel(
        [
            {"choices": [{"delta": {"content": frame_text[:cut]}, "finish_reason": None}]},
            {"choices": [{"delta": {"content": frame_text[cut:]}, "finish_reason": None}]},
            {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
        ]
    )
    chunks = await collect(gemma_backend(model), tools_request())

    calls = [chunk.call for chunk in chunks if isinstance(chunk, ToolCallChunk)]
    assert [(c.name, c.arguments) for c in calls] == [("echo", {"raw": "a"})]
    assert not any(isinstance(chunk, TextDelta) for chunk in chunks)


async def test_gemma_frames_stay_text_when_no_tools_are_advertised() -> None:
    frame_text = gemma_call_frame("cd", "path:" + Q + "src" + Q)
    model = FakeModel(gemma_frame_chunks(frame_text))
    backend = gemma_backend(model)
    request = CompletionRequest(messages=(UserMessage(id="m1", content=(TextPart("hi"),)),))

    chunks = await collect(backend, request)

    text = "".join(chunk.text for chunk in chunks if isinstance(chunk, TextDelta))
    assert frame_text in text
    assert not any(isinstance(chunk, ToolCallChunk) for chunk in chunks)


async def test_gemma_frames_stay_text_without_a_recognized_template() -> None:
    frame_text = gemma_call_frame("cd", "path:" + Q + "src" + Q)
    model = FakeModel(gemma_frame_chunks(frame_text))
    backend = LlamaCppBackend(
        backend_id="llamacpp",
        model_path="/models/llama.gguf",
        chat_format="llama-3",
        supports_tools=True,
        model_factory=lambda: model,
        ids=SequentialIds(prefix="gen"),
    )

    chunks = await collect(backend, tools_request())

    text = "".join(chunk.text for chunk in chunks if isinstance(chunk, TextDelta))
    assert frame_text in text
    assert not any(isinstance(chunk, ToolCallChunk) for chunk in chunks)


async def test_structured_calls_take_precedence_over_matching_frames() -> None:
    frame_text = gemma_call_frame("cd", "path:" + Q + "src" + Q)
    model = FakeModel(
        [
            {"choices": [{"delta": {"content": frame_text}, "finish_reason": None}]},
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "id": "provider-1",
                                    "function": {"name": "cd", "arguments": '{"path": "src"}'},
                                }
                            ]
                        },
                        "finish_reason": None,
                    }
                ]
            },
            {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
        ]
    )
    chunks = await collect(gemma_backend(model), tools_request())

    calls = [chunk.call for chunk in chunks if isinstance(chunk, ToolCallChunk)]
    assert [(c.id, c.name, c.arguments) for c in calls] == [("provider-1", "cd", {"path": "src"})]


async def test_conflicting_frame_and_structured_calls_are_ambiguous() -> None:
    frame_text = gemma_call_frame("cd", "path:" + Q + "src" + Q)
    model = FakeModel(
        [
            {"choices": [{"delta": {"content": frame_text}, "finish_reason": None}]},
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "id": "provider-1",
                                    "function": {"name": "cd", "arguments": '{"path": "other"}'},
                                }
                            ]
                        },
                        "finish_reason": None,
                    }
                ]
            },
            {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
        ]
    )
    seen = []
    with pytest.raises(BackendError) as excinfo:
        async for chunk in gemma_backend(model).stream(tools_request()):
            seen.append(chunk)

    assert excinfo.value.kind is BackendErrorKind.BAD_RESPONSE
    assert not any(isinstance(chunk, ToolCallChunk) for chunk in seen)


async def test_incomplete_frame_at_generation_end_fails_without_dispatch() -> None:
    incomplete = "<|tool_call>call:cd{path:" + Q + "x" + Q
    model = FakeModel(
        [
            {"choices": [{"delta": {"content": incomplete}, "finish_reason": None}]},
            {"choices": [{"delta": {}, "finish_reason": "length"}]},
        ]
    )
    seen = []
    with pytest.raises(BackendError) as excinfo:
        async for chunk in gemma_backend(model).stream(tools_request()):
            seen.append(chunk)

    assert excinfo.value.kind is BackendErrorKind.BAD_RESPONSE
    assert not any(isinstance(chunk, ToolCallChunk) for chunk in seen)


async def test_gemma_model_identity_enables_frame_decoding_without_chat_format() -> None:
    frame_text = gemma_call_frame("cd", "path:" + Q + "src" + Q)
    model = FakeModel(gemma_frame_chunks(frame_text))
    backend = LlamaCppBackend(
        backend_id="llamacpp",
        model="google/gemma-4-12B-it-qat-q4_0-gguf",
        supports_tools=True,
        model_factory=lambda: model,
        ids=SequentialIds(prefix="gen"),
    )

    chunks = await collect(backend, tools_request())

    calls = [chunk.call for chunk in chunks if isinstance(chunk, ToolCallChunk)]
    assert [(c.name, c.arguments) for c in calls] == [("cd", {"path": "src"})]
