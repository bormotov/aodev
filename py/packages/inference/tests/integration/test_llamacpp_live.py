"""Live integration test against a real llama.cpp model.

Defaults to Hugging Face model ``google/gemma-4-12B-it-qat-q4_0-gguf`` when
``AODEV_LLAMACPP_MODEL`` is not set. Override that environment variable to
test a different model or a local GGUF path.

``AODEV_LLAMACPP_MODEL`` may be either:

* a path to a local GGUF file, or
* a Hugging Face model id (e.g. ``google/gemma-4-12B-it-qat-q4_0-gguf``).
  In the latter case the test looks for a cached GGUF under
  ``~/.cache/huggingface/hub/models--<org>--<repo>/snapshots/<hash>/``.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from aodev_core.domain import TextPart, UserMessage

pytestmark = pytest.mark.integration

HF_CACHE = Path.home() / ".cache" / "huggingface" / "hub"

DEFAULT_LLAMACPP_MODEL = "google/gemma-4-12B-it-qat-q4_0-gguf"


def _resolve_model_path(model_ref: str) -> str:
    """Resolve a model reference to a local GGUF path.

    If ``model_ref`` is an existing local path it is returned as-is.
    Otherwise it is treated as a Hugging Face model id and the test looks
    for a cached GGUF file under ``~/.cache/huggingface/hub``.  If nothing
    is cached the reference is returned unchanged so the backend reports
    ``model_not_found`` as it would today.
    """

    if os.path.exists(model_ref):
        return model_ref

    cache_dir = HF_CACHE / f"models--{model_ref.replace('/', '--')}"
    if cache_dir.is_dir():
        for snapshot in sorted(cache_dir.glob("snapshots/*")):
            gguf = next(snapshot.glob("*.gguf"), None)
            if gguf is not None:
                return str(gguf)

    return model_ref


async def test_llamacpp_live_stream(llamacpp_n_ctx: int, run_llamacpp_in_subprocess):
    if await run_llamacpp_in_subprocess():
        return
    from aodev_inference.llamacpp.backend import LlamaCppBackend

    model_ref = os.environ.get("AODEV_LLAMACPP_MODEL", DEFAULT_LLAMACPP_MODEL)
    model_path = _resolve_model_path(model_ref)
    backend = LlamaCppBackend(backend_id="live", model_path=model_path, n_ctx=llamacpp_n_ctx)

    from aodev_core.domain import CompletionRequest

    request = CompletionRequest(messages=(UserMessage(id="m1", content=(TextPart("hello"),)),))
    try:
        chunks = [chunk async for chunk in backend.stream(request)]
    finally:
        # Free the model deterministically so later llama.cpp tests do not race
        # llama.cpp's global teardown during their own generation.
        await backend.aclose()
    assert chunks
    done = chunks[-1]
    from aodev_core.domain import Done

    assert isinstance(done, Done)
    text = "".join(c.text for c in chunks[:-1] if hasattr(c, "text"))
    assert text
