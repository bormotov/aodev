"""Live integration test against a real Ollama server.

Defaults to ``http://localhost:11434`` and model ``gemma4:12b`` when
``AODEV_OLLAMA_URL`` / ``AODEV_OLLAMA_MODEL`` are not set. Override those
environment variables to test a different server or model.
"""

import os

import pytest
from aodev_core.domain import TextPart, UserMessage
from aodev_inference.ollama.backend import OllamaBackend

pytestmark = pytest.mark.integration

DEFAULT_OLLAMA_URL = "http://localhost:11434"
DEFAULT_OLLAMA_MODEL = "gemma4:12b"


async def test_ollama_live_stream():
    url = os.environ.get("AODEV_OLLAMA_URL", DEFAULT_OLLAMA_URL)
    model = os.environ.get("AODEV_OLLAMA_MODEL", DEFAULT_OLLAMA_MODEL)
    # Release the model after the request so later llama.cpp tests have GPU memory.
    backend = OllamaBackend(backend_id="live", base_url=url, model=model, keep_alive="0")

    from aodev_core.domain import CompletionRequest

    request = CompletionRequest(messages=(UserMessage(id="m1", content=(TextPart("hello"),)),))
    chunks = [chunk async for chunk in backend.stream(request)]
    assert chunks
    assert any(isinstance(c, type(chunks[-1])) for c in chunks)
    done = chunks[-1]
    from aodev_core.domain import Done

    assert isinstance(done, Done)
    text = "".join(c.text for c in chunks[:-1] if hasattr(c, "text"))
    assert text
