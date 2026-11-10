"""Live integration test against a real Ollama server.

Skipped unless both ``AODEV_OLLAMA_URL`` and ``AODEV_OLLAMA_MODEL`` are set.
"""

import os

import pytest
from aodev_inference.ollama.backend import OllamaBackend

pytestmark = pytest.mark.integration


@pytest.mark.skipif(
    not os.environ.get("AODEV_OLLAMA_URL") or not os.environ.get("AODEV_OLLAMA_MODEL"),
    reason="AODEV_OLLAMA_URL and AODEV_OLLAMA_MODEL must be set",
)
async def test_ollama_live_stream():
    url = os.environ["AODEV_OLLAMA_URL"]
    model = os.environ["AODEV_OLLAMA_MODEL"]
    backend = OllamaBackend(backend_id="live", base_url=url, model=model)

    from aodev_core.domain import CompletionRequest, Message

    request = CompletionRequest(messages=(Message(id="m1", role="user", content="hello"),))
    chunks = [chunk async for chunk in backend.stream(request)]
    assert chunks
    assert any(isinstance(c, type(chunks[-1])) for c in chunks)
    done = chunks[-1]
    from aodev_core.domain import Done

    assert isinstance(done, Done)
    text = "".join(c.text for c in chunks[:-1] if hasattr(c, "text"))
    assert text
