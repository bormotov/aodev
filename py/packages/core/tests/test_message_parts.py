import pytest
from aodev_core.domain import (
    AgentConfig,
    AssistantMessage,
    Capabilities,
    Done,
    GenerationInfo,
    ReasoningDelta,
    ReasoningPart,
    SystemMessage,
    TextDelta,
    TextPart,
    ToolMessage,
    ToolMode,
    UnknownPart,
    Usage,
    UserMessage,
)
from aodev_core.events import ModelDelta, ModelResponded
from aodev_core.inference import CompletionAccumulator
from aodev_core.loop import AgentLoop
from helpers import FakeClock, FakeMemory, FakeStore, FakeToolRegistry, SequentialIds


@pytest.mark.parametrize("mode", [ToolMode.client, ToolMode.native])
@pytest.mark.parametrize("mixed", [False, True])
async def test_empty_deltas_stay_in_diagnostics_only(mode, mixed):
    usage = Usage(prompt_tokens=11, completion_tokens=0)
    parts = (ReasoningPart("reason"), TextPart("answer")) if mixed else ()

    class Backend:
        capabilities = Capabilities(tool_mode=mode, stateful=False, reports_usage=True)

        async def stream(self, request):
            yield ReasoningDelta("", incremental=True)
            if mixed:
                yield ReasoningDelta("reason")
            yield TextDelta("")
            if mixed:
                yield TextDelta("answer")
            yield ReasoningDelta("")
            yield Done(model="actual", usage=usage)

    class Store(FakeStore):
        diagnostics = []

        async def record_completion_diagnostic(self, session_id, turn_id, step, **counts):
            self.diagnostics.append((session_id, turn_id, step, counts))

    store = Store()
    agent = AgentConfig(id="agent", name="test", backend_id="override")
    session = await store.create(agent)
    loop = AgentLoop(Backend(), store, FakeMemory(), FakeToolRegistry())
    events = [
        event
        async for event in loop.run(
            agent, session.id, UserMessage("u1", (TextPart("prompt"),)), turn_id="turn"
        )
    ]
    assert [event.text for event in events if isinstance(event, ModelDelta)] == [
        part.text for part in parts
    ]
    response = next(event.message for event in events if isinstance(event, ModelResponded))
    assert response.content == parts
    assert response.generation.usage == usage
    assert store.diagnostics == [
        (session.id, "turn", 1, {"empty_text": 1, "empty_reasoning": 2, "usage": usage})
    ]


def test_assistant_preserves_parts_and_exposes_text_only():
    message = AssistantMessage(
        "a",
        (TextPart("one"), ReasoningPart("private"), TextPart("two")),
        generation=GenerationInfo("backend"),
    )
    assert message.text == "onetwo"
    assert message.role == "assistant"
    assert message.generation.backend_id == "backend"


@pytest.mark.parametrize("constructor", [UserMessage, SystemMessage])
def test_input_roles_reject_reasoning(constructor):
    with pytest.raises(ValueError):
        constructor("id", (ReasoningPart("private"),))


def test_tool_requires_call_id_and_text_parts():
    with pytest.raises(ValueError):
        ToolMessage("id", "", (TextPart("result"),))
    with pytest.raises(ValueError):
        ToolMessage("id", "call", (ReasoningPart("private"),))


def test_unknown_parts_are_only_accepted_for_storage_read():
    unknown = UnknownPart("future", {"type": "future", "payload": {"x": 1}})
    with pytest.raises(ValueError):
        AssistantMessage("id", (unknown,))
    message = AssistantMessage("id", (unknown,), allow_unknown=True)
    assert message.content == (unknown,)
    assert message.text == ""


def test_accumulator_merges_ordered_parts_and_carries_model():
    acc = CompletionAccumulator()
    for chunk in [
        ReasoningDelta("a"),
        ReasoningDelta("b"),
        TextDelta("c"),
        ReasoningDelta("d"),
        Done(model="actual"),
    ]:
        acc.add(chunk)
    result = acc.completion()
    assert result.content == (ReasoningPart("ab"), TextPart("c"), ReasoningPart("d"))
    assert result.model == "actual"


async def test_loop_stores_reasoning_but_never_replays_it():
    class Backend:
        capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

        requests = []

        async def stream(self, request):
            self.requests.append(request)
            yield ReasoningDelta("private")
            yield TextDelta("answer")
            yield Done(model="actual")

    store = FakeStore()
    agent = AgentConfig(id="agent", name="test", backend_id="override")
    session = await store.create(agent)
    backend = Backend()
    loop = AgentLoop(backend, store, FakeMemory(), FakeToolRegistry(), FakeClock(), SequentialIds())
    first = [
        event async for event in loop.run(agent, session.id, UserMessage("u1", (TextPart("one"),)))
    ]
    second = [
        event async for event in loop.run(agent, session.id, UserMessage("u2", (TextPart("two"),)))
    ]
    assert [event.part for event in first if isinstance(event, ModelDelta)] == ["reasoning", "text"]
    message = next(event.message for event in first if isinstance(event, ModelResponded))
    assert message.content == (ReasoningPart("private"), TextPart("answer"))
    assert message.generation.backend_id == "override" and message.generation.model == "actual"
    history = backend.requests[1].messages
    assert all(
        not any(isinstance(part, (ReasoningPart, UnknownPart)) for part in msg.content)
        for msg in history
    )
    assert any(msg.role == "assistant" and msg.text == "answer" for msg in history)
    assert second
