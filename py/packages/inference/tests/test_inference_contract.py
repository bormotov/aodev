"""Protocol contract tests for inference backends.

Every implementation must pass these tests. Add a factory to
``IMPLEMENTATIONS`` when a real backend arrives; the tests assert only what the
``InferenceBackend`` protocol promises, never stub-specific text.
"""

from __future__ import annotations

import pytest
from aodev_core.domain import Completion, CompletionRequest, Message
from aodev_core.protocols import InferenceBackend
from aodev_inference import StubInferenceBackend

IMPLEMENTATIONS = [
    pytest.param(lambda: StubInferenceBackend("contract"), id="stub"),
]


@pytest.fixture(params=IMPLEMENTATIONS)
def backend(request: pytest.FixtureRequest) -> InferenceBackend:
    return request.param()


def text_request(content: str = "hello") -> CompletionRequest:
    return CompletionRequest(messages=(Message(id="message-1", role="user", content=content),))


async def test_backend_satisfies_the_protocol(backend: InferenceBackend) -> None:
    assert isinstance(backend, InferenceBackend)


async def test_complete_returns_a_completion_for_a_text_prompt(
    backend: InferenceBackend,
) -> None:
    completion = await backend.complete(text_request())

    assert isinstance(completion, Completion)
    assert completion.content is not None or completion.tool_calls


async def test_complete_is_deterministic_for_the_same_request(
    backend: InferenceBackend,
) -> None:
    request = text_request()

    first = await backend.complete(request)
    second = await backend.complete(request)

    assert first == second
