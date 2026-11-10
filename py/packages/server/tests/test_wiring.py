from aodev_core.events import TurnFinished
from aodev_server.wiring import build_stub_graph


async def test_wiring_runs_one_turn_and_returns_a_stub_reply() -> None:
    graph = await build_stub_graph(session_id="session-1")

    events = [event async for event in graph.loop.run(graph.agent, graph.session_id, "hello")]

    assert isinstance(events[-1], TurnFinished)
    reply = events[-1].message.content
    assert "[stub-inference backend=stub]" in reply
    assert "user: hello" in reply
    assert "No real inference was performed." in reply
