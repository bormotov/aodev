"""Integration tests for Apple Foundation Models backend (task 4.2).

These tests require the `apple-foundation-models` SDK and supported Apple
Silicon hardware with Apple Intelligence available. They are marked with both
`integration` and `apple_fm` markers and are skipped by default.

To run:
    uv run pytest -m integration -m apple_fm
"""

from __future__ import annotations

from typing import Any

import pytest
from aodev_core.domain import (
    AssistantMessage,
    CompletionRequest,
    Done,
    TextDelta,
    TextPart,
    UserMessage,
)
from aodev_inference.apple_fm.backend import AppleFmBackend
from aodev_inference.apple_fm.sdk import is_available, load_sdk

# Mark all tests in this module with both markers.
pytestmark = [
    pytest.mark.integration,
    pytest.mark.apple_fm,
]


def _require_ready() -> Any:
    """Skip the test unless the Apple SDK and Apple Intelligence are ready."""
    if not is_available():
        pytest.skip("apple-foundation-models SDK not available")
    sdk = load_sdk()
    try:
        availability = sdk.Session.check_availability()
        reason = sdk.Session.get_availability_reason()
        ready = sdk.Session.is_ready()
    except Exception as exc:  # noqa: BLE001 - availability probe is best effort
        pytest.skip(f"availability check failed: {exc}")
    if int(availability) != 1 or not ready:
        pytest.skip(f"Apple Intelligence not available: {reason or availability}")
    return sdk


def _request(text: str, *, conversation_id: str | None = None) -> CompletionRequest:
    return CompletionRequest(
        messages=(UserMessage(id="m1", content=(TextPart(text),)),),
        conversation_id=conversation_id,
    )


# -- availability -----------------------------------------------------------


async def test_apple_fm_check_reports_ready() -> None:
    _require_ready()
    backend = AppleFmBackend(backend_id="test-apple")

    status = await backend.check()

    assert status.ok is True
    assert "ready" in status.detail


# -- plain generation -------------------------------------------------------


async def test_apple_fm_plain_turn() -> None:
    _require_ready()
    backend = AppleFmBackend(backend_id="test-apple")

    request = _request("Reply with a short greeting.")
    chunks = [chunk async for chunk in backend.stream(request)]

    text_chunks = [c for c in chunks if isinstance(c, TextDelta)]
    assert len(text_chunks) >= 1
    assert isinstance(chunks[-1], Done)
    assert chunks[-1].finish_reason == "stop"
    await backend.aclose()


# -- two-turn reuse ---------------------------------------------------------


async def test_apple_fm_two_turn_reuse() -> None:
    """Two turns with aligned history reuse the SDK session."""

    _require_ready()
    backend = AppleFmBackend(backend_id="test-apple")

    first = _request("Remember the word 'pineapple'.", conversation_id="conv-reuse")
    chunks1 = [chunk async for chunk in backend.stream(first)]
    assert isinstance(chunks1[-1], Done)
    reply_text = "".join(c.text for c in chunks1 if isinstance(c, TextDelta))

    second = CompletionRequest(
        messages=(
            UserMessage(id="m1", content=(TextPart("Remember the word 'pineapple'."),)),
            AssistantMessage(id="a1", content=(TextPart(reply_text),)),
            UserMessage(id="m2", content=(TextPart("What word did I ask you to remember?"),)),
        ),
        conversation_id="conv-reuse",
    )
    chunks2 = [chunk async for chunk in backend.stream(second)]
    assert isinstance(chunks2[-1], Done)
    answer = "".join(c.text for c in chunks2 if isinstance(c, TextDelta))
    assert "pineapple" in answer.lower()

    # the aligned request reused the cached session instead of rebuilding
    assert len(backend._sessions) == 1
    await backend.aclose()
