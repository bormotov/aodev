"""Live integration test against a real llama.cpp model.

Skipped unless ``AODEV_LLAMACPP_MODEL`` is set.
"""

import os

import pytest

pytestmark = pytest.mark.integration


@pytest.mark.skipif(
    not os.environ.get("AODEV_LLAMACPP_MODEL"),
    reason="AODEV_LLAMACPP_MODEL must be set",
)
async def test_llamacpp_live_stream():
    from aodev_inference.llamacpp.backend import LlamaCppBackend

    model_path = os.environ["AODEV_LLAMACPP_MODEL"]
    backend = LlamaCppBackend(backend_id="live", model_path=model_path)

    from aodev_core.domain import CompletionRequest, Message

    request = CompletionRequest(messages=(Message(id="m1", role="user", content="hello"),))
    chunks = [chunk async for chunk in backend.stream(request)]
    assert chunks
    done = chunks[-1]
    from aodev_core.domain import Done

    assert isinstance(done, Done)
    text = "".join(c.text for c in chunks[:-1] if hasattr(c, "text"))
    assert text
