"""Pure mapping between domain objects and llama.cpp chat format."""

import asyncio

from aodev_core.authors import agent_author, builtin_tool_author, local_human_author
from aodev_core.domain import (
    AssistantMessage,
    Done,
    SystemMessage,
    TextDelta,
    TextPart,
    ToolCall,
    ToolMessage,
    ToolSpec,
    UserMessage,
)
from aodev_core.inference import collect_completion
from aodev_core.protocols import IdGenerator
from aodev_inference.llamacpp.mapping import (
    chunks_from_message,
    done_from_response,
    messages_to_llamacpp,
    tools_to_llamacpp,
)


class SequentialIds(IdGenerator):
    def __init__(self, prefix: str = "call") -> None:
        self._prefix = prefix
        self._count = 0

    def new_id(self) -> str:
        self._count += 1
        return f"{self._prefix}-{self._count}"


def test_messages_to_llamacpp_converts_roles_and_content() -> None:
    messages = [
        SystemMessage(id="m1", content=(TextPart("Be nice."),)),
        UserMessage(id="m2", content=(TextPart("hello"),)),
        AssistantMessage(id="m3", content=(TextPart("hi there"),)),
    ]

    result = messages_to_llamacpp(messages)

    assert result == [
        {"role": "system", "content": "Be nice."},
        {"role": "user", "content": "hello"},
        {"role": "assistant", "content": "hi there"},
    ]


def test_assistant_tool_calls_map_to_llamacpp() -> None:
    messages = [
        AssistantMessage(
            id="m1",
            content=(TextPart(""),),
            tool_calls=(ToolCall(id="call-1", name="echo", arguments={"raw": "a"}),),
        ),
    ]

    result = messages_to_llamacpp(messages)

    assert result == [
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": "call-1",
                    "function": {
                        "name": "echo",
                        "arguments": {"raw": "a"},
                    },
                }
            ],
        }
    ]


def test_second_request_carries_result_name_and_call_association() -> None:
    """The continuation request wires the call, its result and their link.

    The active Gemma 4 template requires call arguments as an object and
    resolves the result's name via the call id, falling back to ``name``.
    """
    messages = [
        UserMessage(id="m1", content=(TextPart("hello"),)),
        AssistantMessage(
            id="m2",
            content=(TextPart(""),),
            tool_calls=(ToolCall(id="call-1", name="cd", arguments={"path": "src"}),),
        ),
        ToolMessage(id="m3", content=(TextPart("src"),), tool_call_id="call-1"),
    ]

    result = messages_to_llamacpp(messages)

    assistant = result[1]
    assert assistant["tool_calls"][0]["id"] == "call-1"
    assert assistant["tool_calls"][0]["function"]["name"] == "cd"
    # Arguments travel as an object in the expected wire format.
    assert assistant["tool_calls"][0]["function"]["arguments"] == {"path": "src"}
    tool = result[2]
    assert tool["role"] == "tool"
    assert tool["content"] == "src"
    assert tool["name"] == "cd"
    assert tool["tool_call_id"] == assistant["tool_calls"][0]["id"]


def test_tool_result_carries_result_name_and_call_id() -> None:
    messages = [
        AssistantMessage(
            id="m1",
            content=(TextPart(""),),
            tool_calls=(ToolCall(id="call-1", name="echo", arguments={}),),
        ),
        ToolMessage(id="m2", content=(TextPart("ok"),), tool_call_id="call-1"),
    ]

    result = messages_to_llamacpp(messages)

    assert result[1] == {
        "role": "tool",
        "content": "ok",
        "tool_call_id": "call-1",
        "name": "echo",
    }


def test_tool_result_without_known_call_omits_name() -> None:
    messages = [ToolMessage(id="m1", content=(TextPart("ok"),), tool_call_id="unknown")]

    result = messages_to_llamacpp(messages)

    assert result[0] == {
        "role": "tool",
        "content": "ok",
        "tool_call_id": "unknown",
    }


def test_tools_to_llamacpp_maps_name_description_and_parameters() -> None:
    tools = (ToolSpec(name="echo", description="say something", parameters={"x": "str"}),)

    result = tools_to_llamacpp(tools)

    assert result == [
        {
            "type": "function",
            "function": {
                "name": "echo",
                "description": "say something",
                "parameters": {"x": "str"},
            },
        }
    ]


def test_chunks_from_message_extracts_text_delta() -> None:
    chunks = chunks_from_message({"content": "hello world"}, SequentialIds())

    assert chunks == [TextDelta("hello world")]


def test_chunks_from_message_extracts_tool_calls() -> None:
    chunks = chunks_from_message(
        {
            "content": "doing it",
            "tool_calls": [
                {"id": "call-1", "function": {"name": "echo", "arguments": {"raw": "a"}}},
            ],
        },
        SequentialIds(),
    )

    assert len(chunks) == 2
    assert chunks[0].text == "doing it"
    assert chunks[1].call.id == "call-1"
    assert chunks[1].call.name == "echo"
    assert chunks[1].call.arguments == {"raw": "a"}


def test_missing_tool_call_id_is_generated() -> None:
    ids = SequentialIds()
    chunks = chunks_from_message(
        {
            "content": "running",
            "tool_calls": [{"function": {"name": "echo", "arguments": {}}}],
        },
        ids,
    )

    assert chunks[1].call.id == "call-1"


def test_done_from_response_uses_done_reason_and_usage() -> None:
    done = done_from_response(
        {"done": True, "done_reason": "stop", "prompt_eval_count": 4, "eval_count": 7}
    )

    assert done.finish_reason == "stop"
    assert done.usage is not None
    assert done.usage.prompt_tokens == 4
    assert done.usage.completion_tokens == 7


def test_done_from_response_defaults_to_stop() -> None:
    done = done_from_response({"done": True})

    assert done.finish_reason == "stop"
    assert done.usage is None


def test_collect_completion_round_trip_maps_tool_calls() -> None:
    message = {
        "content": "running",
        "tool_calls": [
            {"id": "call-1", "function": {"name": "echo", "arguments": {"raw": "a"}}},
            {
                "function": {"name": "echo", "arguments": {"raw": "b"}},
            },
        ],
    }

    async def chunks():
        for chunk in chunks_from_message(message, SequentialIds(prefix="gen")):
            yield chunk
        yield Done()

    completion = asyncio.run(collect_completion(chunks()))

    assert completion.text == "running"
    ids_out = [call.id for call in completion.tool_calls]
    assert ids_out[0] == "call-1"
    assert ids_out[1] != ""
    assert ids_out[1] != ids_out[0]


def test_prompt_omits_reasoning_and_unknown_parts():
    from aodev_core.domain import AssistantMessage, ReasoningPart, TextPart, UnknownPart

    message = AssistantMessage(
        id="m",
        content=(
            ReasoningPart("secret"),
            TextPart("visible"),
            UnknownPart("future", {"type": "future", "data": "hidden"}),
        ),
        allow_unknown=True,
    )
    assert messages_to_llamacpp([message]) == [{"role": "assistant", "content": "visible"}]


# -- ToolCallAssembler (structured delta assembly) ---------------------------


def fragment(
    *,
    index: int | None = None,
    call_id: str | None = None,
    name: str | None = None,
    arguments=...,
) -> dict:
    """Build one streamed ``delta.tool_calls`` fragment."""

    call: dict = {}
    if index is not None:
        call["index"] = index
    if call_id is not None:
        call["id"] = call_id
    function: dict = {}
    if name is not None:
        function["name"] = name
    if arguments is not ...:
        function["arguments"] = arguments
    if function:
        call["function"] = function
    return call


def assemble(fragments, ids: IdGenerator | None = None):
    from aodev_inference.llamacpp.mapping import ToolCallAssembler

    assembler = ToolCallAssembler(ids or SequentialIds())
    for raw in fragments:
        assembler.add(raw)
    return assembler.complete()


def test_assembler_keeps_complete_object_form() -> None:
    calls = assemble([fragment(call_id="call-1", name="echo", arguments={"raw": "a"})])

    assert [(c.id, c.name, c.arguments) for c in calls] == [("call-1", "echo", {"raw": "a"})]


def test_assembler_accepts_json_argument_string() -> None:
    calls = assemble([fragment(index=0, call_id="call-1", name="echo", arguments='{"raw": "a"}')])

    assert [(c.id, c.name, c.arguments) for c in calls] == [("call-1", "echo", {"raw": "a"})]


def test_assembler_joins_json_argument_fragments() -> None:
    calls = assemble(
        [
            fragment(index=0, call_id="call-1", name="echo", arguments='{"raw": '),
            fragment(index=0, arguments='"a"}'),
        ]
    )

    assert [(c.id, c.name, c.arguments) for c in calls] == [("call-1", "echo", {"raw": "a"})]


def test_assembler_joins_split_name_fragments() -> None:
    calls = assemble(
        [
            fragment(index=0, call_id="call-1", name="ec", arguments="{}"),
            fragment(index=0, name="ho"),
        ]
    )

    assert [(c.name, c.arguments) for c in calls] == [("echo", {})]


def test_assembler_orders_interleaved_indices() -> None:
    calls = assemble(
        [
            fragment(index=1, call_id="call-b", name="second", arguments='{"b": '),
            fragment(index=0, call_id="call-a", name="first", arguments='{"a": '),
            fragment(index=1, arguments="2}"),
            fragment(index=0, arguments="1}"),
        ]
    )

    assert [(c.id, c.name, c.arguments) for c in calls] == [
        ("call-a", "first", {"a": 1}),
        ("call-b", "second", {"b": 2}),
    ]


def test_assembler_generates_ids_for_calls_without_provider_ids() -> None:
    calls = assemble(
        [
            fragment(index=0, name="echo", arguments={}),
            fragment(index=1, name="ls", arguments={}),
        ],
        ids=SequentialIds(prefix="gen"),
    )

    assert [c.id for c in calls] == ["gen-1", "gen-2"]


def test_assembler_retains_provider_ids_when_present() -> None:
    calls = assemble(
        [
            fragment(index=0, call_id="provider-1", name="echo", arguments={}),
            fragment(index=1, name="ls", arguments={}),
        ],
        ids=SequentialIds(prefix="gen"),
    )

    assert [c.id for c in calls] == ["provider-1", "gen-1"]


def test_assembler_treats_unindexed_fragments_as_complete_calls() -> None:
    calls = assemble(
        [
            fragment(call_id="call-1", name="echo", arguments={"raw": "a"}),
            fragment(call_id="call-2", name="ls", arguments={}),
        ]
    )

    assert [c.id for c in calls] == ["call-1", "call-2"]


def test_assembler_defaults_missing_arguments_to_empty_object() -> None:
    calls = assemble([fragment(index=0, call_id="call-1", name="echo")])

    assert calls[0].arguments == {}


def test_assembler_rejects_non_object_fragment() -> None:
    import pytest
    from aodev_core.errors import BackendErrorKind

    with pytest.raises(Exception) as excinfo:
        assemble(["not-an-object"])
    assert excinfo.value.kind is BackendErrorKind.BAD_RESPONSE


def test_assembler_rejects_missing_function() -> None:
    import pytest

    with pytest.raises(Exception) as excinfo:
        assemble([{"index": 0, "id": "call-1"}])
    assert "function" in str(excinfo.value)


def test_assembler_rejects_missing_name() -> None:
    import pytest

    with pytest.raises(Exception) as excinfo:
        assemble([fragment(index=0, call_id="call-1", arguments='{"a": 1}')])
    assert "name" in str(excinfo.value)


def test_assembler_rejects_invalid_json_arguments_without_leaking_them() -> None:
    import pytest

    with pytest.raises(Exception) as excinfo:
        assemble([fragment(index=0, call_id="call-1", name="echo", arguments='{"raw": SECRET')])

    assert "SECRET" not in str(excinfo.value)


def test_assembler_rejects_arguments_that_decode_to_a_non_object() -> None:
    import pytest

    with pytest.raises(Exception) as excinfo:
        assemble([fragment(index=0, name="echo", arguments="[1, 2]")])
    assert "object" in str(excinfo.value)


def test_assembler_rejects_non_string_non_object_arguments() -> None:
    import pytest

    with pytest.raises(Exception) as excinfo:
        assemble([fragment(index=0, name="echo", arguments=5)])
    assert "object or JSON text" in str(excinfo.value)


def test_assembler_rejects_mixed_argument_forms() -> None:
    import pytest

    with pytest.raises(Exception) as excinfo:
        assemble(
            [
                fragment(index=0, name="echo", arguments={"raw": "a"}),
                fragment(index=0, arguments='{"raw": '),
            ]
        )
    assert "mix" in str(excinfo.value)


def test_assembler_rejects_conflicting_ids_across_fragments() -> None:
    import pytest

    with pytest.raises(Exception) as excinfo:
        assemble(
            [
                fragment(index=0, call_id="call-1", name="echo", arguments="{}"),
                fragment(index=0, call_id="call-2", arguments="{}"),
            ]
        )
    assert "id" in str(excinfo.value)


def test_assembler_rejects_incomplete_fragment_with_unusable_index() -> None:
    """A fragment whose index is not an integer still must be a complete call."""
    import pytest

    with pytest.raises(Exception) as excinfo:
        assemble([{"index": "x"}])
    assert "function" in str(excinfo.value)


# -- GemmaFrameDecoder and dual representations ------------------------------

FRAME_START = "<|tool_call>call:"
FRAME_END = "<tool_call|>"
Q = '<|"|>'


def frame(name: str, arguments: str) -> str:
    """Build a Gemma 4 tool-call frame per the model's canonical template."""
    return f"{FRAME_START}{name}{{{arguments}}}{FRAME_END}"


def decode(parts, ids: IdGenerator | None = None):
    """Feed content parts through a frame decoder; return (tail, calls)."""
    from aodev_inference.llamacpp.mapping import GemmaFrameDecoder

    decoder = GemmaFrameDecoder(ids or SequentialIds(prefix="gen"))
    visible = "".join(decoder.feed(part) for part in parts)
    tail, calls = decoder.complete()
    return visible + tail, calls


def test_frame_split_across_deltas_becomes_one_call() -> None:
    full = frame("cd", f"path:{Q}src{Q}")
    cut = len(FRAME_START) + 8
    text, calls = decode([full[:cut], full[cut:]])

    assert text == ""
    assert [(c.name, c.arguments) for c in calls] == [("cd", {"path": "src"})]
    assert calls[0].id == "gen-1"


def test_frame_preserves_surrounding_text() -> None:
    text, calls = decode(["before ", frame("echo", f"raw:{Q}hi{Q}"), " after"])

    assert text == "before  after"
    assert [(c.name, c.arguments) for c in calls] == [("echo", {"raw": "hi"})]


def test_frame_arguments_keep_embedded_quotes_and_newlines() -> None:
    escaped = "raw:" + Q + 'a "quoted" value\nwith newline' + Q
    text, calls = decode([frame("echo", escaped)])

    assert text == ""
    assert calls[0].arguments == {"raw": 'a "quoted" value\nwith newline'}


def test_frame_arguments_accept_nested_values_numbers_and_lists() -> None:
    body = "cd{path:" + Q + "src" + Q + ",depth:2,flags:[a," + Q + "b c" + Q + "],meta:{n:1}}"
    text, calls = decode([frame_body(body)])

    assert text == ""
    assert calls[0].arguments == {
        "path": "src",
        "depth": 2,
        "flags": ["a", "b c"],
        "meta": {"n": 1},
    }


def frame_body(body: str) -> str:
    return f"{FRAME_START}{body}{FRAME_END}"


def test_repeated_identical_frames_produce_repeated_calls() -> None:
    text, calls = decode([frame("echo", "") + " and " + frame("echo", "")])

    assert text == " and "
    assert [c.name for c in calls] == ["echo", "echo"]


def test_plain_text_and_marker_like_content_stay_text() -> None:
    text, calls = decode(["ordinary prose", ' and {"json": "without a frame"}'])

    assert text == 'ordinary prose and {"json": "without a frame"}'
    assert calls == []


def test_partial_frame_prefix_at_end_is_plain_text() -> None:
    text, calls = decode(["truncated <|tool_ca"])

    assert text == "truncated <|tool_ca"
    assert calls == []


def test_incomplete_frame_at_end_fails_with_bad_response() -> None:
    import pytest
    from aodev_core.errors import BackendErrorKind

    with pytest.raises(Exception) as excinfo:
        decode([FRAME_START + "echo{raw:" + Q + "unfinished" + Q])

    assert excinfo.value.kind is BackendErrorKind.BAD_RESPONSE
    assert "incomplete" in str(excinfo.value)


def test_frame_without_name_is_malformed() -> None:
    import pytest

    with pytest.raises(Exception) as excinfo:
        decode([frame_body("{}")])
    assert "name" in str(excinfo.value)


def test_frame_with_unterminated_arguments_is_malformed_without_leaking_them() -> None:
    import pytest

    with pytest.raises(Exception) as excinfo:
        decode([FRAME_START + "echo{raw:" + Q + "SECRET" + FRAME_END])
    assert "SECRET" not in str(excinfo.value)


def test_pending_frame_data_is_bounded() -> None:
    import pytest
    from aodev_inference.llamacpp.mapping import MAX_PENDING_FRAME_BYTES

    oversized = FRAME_START + "x" * (MAX_PENDING_FRAME_BYTES + 1)
    with pytest.raises(Exception) as excinfo:
        decode([oversized])
    assert "size limit" in str(excinfo.value)


def test_reconcile_prefers_structured_calls_when_representations_agree() -> None:
    from aodev_inference.llamacpp.mapping import reconcile_calls

    structured = [ToolCall(id="call-1", name="echo", arguments={"raw": "a"})]
    framed = [ToolCall(id="gen-1", name="echo", arguments={"raw": "a"})]

    assert reconcile_calls(structured, framed) == structured


def test_reconcile_uses_framed_calls_when_only_frames_exist() -> None:
    from aodev_inference.llamacpp.mapping import reconcile_calls

    framed = [ToolCall(id="gen-1", name="echo", arguments={})]

    assert reconcile_calls([], framed) == framed
    assert reconcile_calls(framed, []) == framed


def test_reconcile_rejects_conflicting_representations() -> None:
    import pytest
    from aodev_core.errors import BackendError, BackendErrorKind
    from aodev_inference.llamacpp.mapping import reconcile_calls

    structured = [ToolCall(id="call-1", name="echo", arguments={"raw": "a"})]
    framed = [ToolCall(id="gen-1", name="echo", arguments={"raw": "b"})]

    with pytest.raises(Exception) as excinfo:
        reconcile_calls(structured, framed)
    assert excinfo.value.kind is BackendErrorKind.BAD_RESPONSE

    with pytest.raises(BackendError):
        reconcile_calls(structured, framed + framed)


def test_json_tool_call_frame_decodes_object_arguments() -> None:
    import json

    text, calls = decode(
        [
            "before <tool_call>",
            json.dumps({"name": "ask_user", "arguments": {"questions": []}}),
            "</tool_call> after",
        ]
    )

    assert text == "before  after"
    assert [(call.name, call.arguments) for call in calls] == [("ask_user", {"questions": []})]


def test_json_tool_call_frame_decodes_json_string_arguments() -> None:
    import json

    arguments = json.dumps({"questions": [{"text": "what tool you see?", "options": ["#0"]}]})
    frame_text = "<tool_call>" + json.dumps({"name": "ask_user", "arguments": arguments})
    text, calls = decode([frame_text[:13], frame_text[13:] + "</tool_call>"])

    assert text == ""
    assert calls[0].arguments == {"questions": [{"text": "what tool you see?", "options": ["#0"]}]}


def test_malformed_json_tool_call_frame_fails_without_echoing_payload() -> None:
    import pytest
    from aodev_core.errors import BackendErrorKind

    with pytest.raises(Exception) as excinfo:
        decode(['<tool_call>{"name":"ask_user","arguments":"SECRET"}</tool_call>'])

    assert excinfo.value.kind is BackendErrorKind.BAD_RESPONSE
    assert "SECRET" not in str(excinfo.value)


def test_authors_do_not_reach_the_llamacpp_payload() -> None:
    """Author identity is transcript metadata, never model input."""

    plain = [
        UserMessage(id="m2", content=(TextPart("hello"),)),
        AssistantMessage(
            id="m3",
            content=(TextPart("hi"),),
            tool_calls=(ToolCall(id="c1", name="echo"),),
        ),
        ToolMessage(id="m4", tool_call_id="c1", content=(TextPart("ok"),)),
    ]
    authored = [
        UserMessage(id="m2", content=(TextPart("hello"),), author=local_human_author()),
        AssistantMessage(
            id="m3",
            content=(TextPart("hi"),),
            tool_calls=(ToolCall(id="c1", name="echo"),),
            author=agent_author("agent-1"),
        ),
        ToolMessage(
            id="m4",
            tool_call_id="c1",
            content=(TextPart("ok"),),
            author=builtin_tool_author("echo"),
        ),
    ]

    payload = messages_to_llamacpp(authored)

    assert payload == messages_to_llamacpp(plain)
    assert all("author" not in entry for entry in payload)
