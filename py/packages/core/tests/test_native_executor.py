"""Tests for the loop-owned native tool executor (task 2.3)."""

from __future__ import annotations

import threading

from aodev_core.authors import builtin_tool_author, native_executor_author
from aodev_core.domain import ToolCall
from aodev_core.errors import ToolExecutionError, ToolNotFound
from aodev_core.tools import NativeToolExecutor
from helpers import RecordingTool


def _run_in_thread(target) -> threading.Thread:
    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    return thread


async def test_submit_blocks_until_execute_delivers_the_result() -> None:
    tool = RecordingTool("echo")
    executor = NativeToolExecutor()
    call = ToolCall(id="call-1", name="echo", arguments={"raw": "a"})

    results: list = []
    thread = _run_in_thread(lambda: results.append(executor.submit(call)))
    thread.join(timeout=0.05)
    assert thread.is_alive(), "submit should block until the loop executes the call"

    result = await executor.execute(call, (tool, builtin_tool_author("echo")))
    thread.join(timeout=1.0)
    assert not thread.is_alive()
    assert result.content == "result for echo"
    assert results == [result]


async def test_execute_before_submit_is_delivered_to_the_late_submitter() -> None:
    tool = RecordingTool("echo")
    executor = NativeToolExecutor()
    call = ToolCall(id="call-1", name="echo")

    result = await executor.execute(call, (tool, builtin_tool_author("echo")))

    results: list = []
    thread = _run_in_thread(lambda: results.append(executor.submit(call)))
    thread.join(timeout=1.0)
    assert not thread.is_alive()
    assert results == [result]


async def test_reject_releases_the_submitter_with_error_text() -> None:
    executor = NativeToolExecutor()
    call = ToolCall(id="call-1", name="echo")

    results: list = []
    thread = _run_in_thread(lambda: results.append(executor.submit(call)))
    thread.join(timeout=0.05)
    assert thread.is_alive()

    executor.reject(call, "no budget")
    thread.join(timeout=1.0)
    assert not thread.is_alive()
    assert results[0].tool_call_id == "call-1"
    assert results[0].content == "[tool error] no budget"


async def test_abort_releases_every_blocked_submitter() -> None:
    executor = NativeToolExecutor()
    first = ToolCall(id="call-1", name="echo")
    second = ToolCall(id="call-2", name="echo")

    results: list = []
    threads = [
        _run_in_thread(lambda c=call: results.append(executor.submit(c)))
        for call in (first, second)
    ]
    threads[0].join(timeout=0.05)
    assert all(thread.is_alive() for thread in threads)

    executor.abort("turn ended")
    for thread in threads:
        thread.join(timeout=1.0)
        assert not thread.is_alive()
    assert {result.tool_call_id for result in results} == {"call-1", "call-2"}
    assert all(result.content.startswith("[aborted] turn ended") for result in results)


async def test_submit_after_abort_returns_error_text_without_blocking() -> None:
    executor = NativeToolExecutor()
    executor.abort("turn ended")

    results: list = []
    thread = _run_in_thread(
        lambda: results.append(executor.submit(ToolCall(id="call-1", name="echo")))
    )
    thread.join(timeout=1.0)
    assert not thread.is_alive()
    assert results[0].content == "[aborted] turn ended"


async def test_execute_with_unknown_tool_returns_error_text() -> None:
    executor = NativeToolExecutor()
    result = await executor.execute(ToolCall(id="call-1", name="missing"), ToolNotFound("missing"))

    assert result.tool_call_id == "call-1"
    assert result.content == "[tool error] The requested tool is unknown."


async def test_execute_with_failing_tool_returns_error_text() -> None:
    tool = RecordingTool("echo", error=RuntimeError("boom"))
    executor = NativeToolExecutor()

    result = await executor.execute(
        ToolCall(id="call-1", name="echo"), (tool, builtin_tool_author("echo"))
    )

    assert result.tool_call_id == "call-1"
    assert result.content == "[tool error] An internal error prevented the tool from completing."


async def test_safe_diagnostic_is_single_line_bounded_and_delivered_to_the_callback() -> None:
    error = ToolExecutionError("Target\nwas not found.\t" + "🧪" * 150, detail="private error")
    tool = RecordingTool("echo", error=error)
    executor = NativeToolExecutor()
    call = ToolCall(id="call-1", name="echo")

    result = await executor.execute(call, (tool, builtin_tool_author("echo")))

    assert executor.submit(call) == result
    assert result.content.startswith("[tool error] Target was not found. 🧪")
    assert result.content.endswith("...")
    assert len(result.content.encode("utf-8")) <= 512
    assert len(result.content.splitlines()) == 1
    assert "private error" not in result.content


# -- producer identity ----------------------------------------------------


async def test_diagnostics_from_a_failing_tool_name_the_runtime() -> None:
    """The tool never produced this text, so it is not attributed to it."""

    tool = RecordingTool("echo", error=RuntimeError("boom"))
    executor = NativeToolExecutor()

    result = await executor.execute(
        ToolCall(id="call-1", name="echo"), (tool, builtin_tool_author("echo"))
    )

    assert result.content == "[tool error] An internal error prevented the tool from completing."
    assert result.author == native_executor_author()
    # Distinct from the identity the registry gives the tool itself.
    assert result.author != builtin_tool_author("echo")
    # Result-to-call linkage still uses the call id.
    assert result.tool_call_id == "call-1"


async def test_diagnostics_from_an_unknown_tool_name_the_runtime() -> None:
    executor = NativeToolExecutor()

    result = await executor.execute(ToolCall(id="call-1", name="missing"), ToolNotFound("missing"))

    assert result.content == "[tool error] The requested tool is unknown."
    assert result.author == native_executor_author()
    assert result.tool_call_id == "call-1"


async def test_rejected_and_aborted_diagnostics_name_the_runtime() -> None:
    executor = NativeToolExecutor()
    call = ToolCall(id="call-1", name="echo")

    results: list = []
    thread = _run_in_thread(lambda: results.append(executor.submit(call)))
    thread.join(timeout=0.05)
    executor.reject(call, "no budget")
    thread.join(timeout=1.0)

    assert results[0].author == native_executor_author()
    assert results[0].tool_call_id == "call-1"


async def test_successful_output_keeps_the_tool_not_the_runtime() -> None:
    tool = RecordingTool("echo")
    executor = NativeToolExecutor()
    call = ToolCall(id="call-1", name="echo")

    result = await executor.execute(call, (tool, builtin_tool_author("echo")))

    assert result.content == "result for echo"
    assert result.author == builtin_tool_author("echo")
