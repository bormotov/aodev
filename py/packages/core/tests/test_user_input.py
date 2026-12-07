import json

import pytest
from aodev_core.domain import AgentConfig, Author, MemoryToolName, ToolCall, ToolMode
from aodev_core.user_input import (
    ASK_USER_TOOL_NAME,
    ASK_USER_TOOL_SPEC,
    AskUserTool,
    ChoiceMode,
    OptionAnswer,
    TextAnswer,
    UserInputAnswer,
    UserInputCheckpoint,
    UserInputOutcome,
    UserInputPhase,
    ask_user_available,
    build_user_input_request,
    parse_user_input_submission,
    render_user_input_declined,
    session_ask_user_tool,
)
from helpers import SequentialIds

QUESTIONS = {
    "questions": [
        {
            "text": "Which environment?",
            "mode": "single",
            "options": [
                {"label": "Staging", "description": "Pre-production"},
                {"label": "Production"},
            ],
        },
        {
            "text": "Which checks should run?",
            "mode": "multiple",
            "options": [{"label": "Unit"}, {"label": "Integration"}, {"label": "E2E"}],
        },
    ]
}


def _request():
    return build_user_input_request(QUESTIONS, request_id="req-1", ids=SequentialIds("q"))


def test_request_preserves_order_and_allocates_stable_identities() -> None:
    request = _request()

    assert request.id == "req-1"
    assert [question.text for question in request.questions] == [
        "Which environment?",
        "Which checks should run?",
    ]
    assert [question.mode for question in request.questions] == [
        ChoiceMode.single,
        ChoiceMode.multiple,
    ]
    assert [[option.label for option in question.options] for question in request.questions] == [
        ["Staging", "Production"],
        ["Unit", "Integration", "E2E"],
    ]

    ids = [question.id for question in request.questions]
    option_ids = [option.id for question in request.questions for option in question.options]
    assert ids == ["q-1", "q-4"]
    assert option_ids == ["q-2", "q-3", "q-5", "q-6", "q-7"]
    all_ids = ["req-1", *ids, *option_ids]
    assert len(set(all_ids)) == len(all_ids)

    # Identities stay stable for the lifetime of the request.
    assert request.question(ids[0]) is request.questions[0]
    assert request.question(ids[1]).options[2].id == "q-7"


def test_mixed_choice_and_free_text_answers_are_accepted() -> None:
    request = _request()

    answer = parse_user_input_submission(
        request,
        {
            "request_id": "req-1",
            "answers": [
                {"question_id": "q-1", "text": "staging, please"},
                {"question_id": "q-4", "option_ids": ["q-5", "q-6"]},
            ],
        },
    )

    assert answer.request_id == "req-1"
    assert answer.for_question("q-1") == TextAnswer(question_id="q-1", text="staging, please")
    assert answer.for_question("q-4") == OptionAnswer(question_id="q-4", option_ids=("q-5", "q-6"))


def test_free_text_is_offered_per_question_without_a_synthetic_option() -> None:
    request = _request()

    answer = parse_user_input_submission(
        request,
        {
            "request_id": "req-1",
            "answers": [
                {"question_id": "q-1", "option_ids": ["q-3"]},
                {"question_id": "q-4", "text": "unit only"},
            ],
        },
    )

    assert answer.for_question("q-1") == OptionAnswer(question_id="q-1", option_ids=("q-3",))
    assert answer.for_question("q-4") == TextAnswer(question_id="q-4", text="unit only")


class _CountingIds(SequentialIds):
    def __init__(self) -> None:
        super().__init__("q")
        self.allocated = 0

    def new_id(self) -> str:
        self.allocated += 1
        return super().new_id()


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"questions": []},
        {"questions": "not-a-list"},
        {"unknown": []},
        {"questions": [{"text": "Pick", "options": [{"label": "A"}]}]},
        {"questions": [{"text": "   ", "mode": "single", "options": [{"label": "A"}]}]},
        {"questions": [{"text": "Pick", "mode": "yes", "options": [{"label": "A"}]}]},
        {"questions": [{"text": "Pick", "mode": "single", "options": []}]},
        {"questions": [{"text": "Pick", "mode": "single", "options": [{"label": " "}]}]},
        {"questions": [{"text": "Pick", "mode": "single", "options": [{"label": "A", "x": 1}]}]},
        {
            "questions": [
                {"text": "Pick", "mode": "single", "options": [{"label": "A", "description": 7}]}
            ]
        },
        {
            "questions": [
                {"text": "Pick", "mode": "single", "options": [{"label": "A"}], "extra": 1}
            ]
        },
        {
            "questions": [
                {"text": "One", "mode": "single", "options": [{"label": "A"}]},
                {"text": "Two", "mode": "multiple", "options": [{"label": " "}]},
            ]
        },
    ],
)
def test_malformed_request_payloads_are_rejected_as_a_whole(payload) -> None:
    ids = _CountingIds()

    with pytest.raises(ValueError):
        build_user_input_request(payload, request_id="req-1", ids=ids)

    assert ids.allocated == 0


def test_submission_must_answer_every_question_exactly_once() -> None:
    request = _request()

    for payload in (
        {"request_id": "req-1"},
        {
            "request_id": "req-1",
            "answers": [{"question_id": "q-1", "option_ids": ["q-2"]}],
        },
        {
            "request_id": "req-1",
            "answers": [
                {"question_id": "q-1", "option_ids": ["q-2"]},
                {"question_id": "q-1", "text": "again"},
            ],
        },
        {
            "request_id": "req-1",
            "answers": [
                {"question_id": "q-1", "option_ids": ["q-2"]},
                {"question_id": "q-9", "text": "elsewhere"},
            ],
        },
    ):
        with pytest.raises(ValueError):
            parse_user_input_submission(request, payload)


@pytest.mark.parametrize(
    "answers",
    [
        [
            {"question_id": "q-1", "text": "x", "option_ids": ["q-2"]},
            {"question_id": "q-4", "text": "y"},
        ],
        [{"question_id": "q-1"}, {"question_id": "q-4", "text": "y"}],
        [{"question_id": "q-1", "text": "   "}, {"question_id": "q-4", "text": "y"}],
        [{"question_id": "q-1", "option_ids": ["q-7"]}, {"question_id": "q-4", "text": "y"}],
        [{"question_id": "q-1", "option_ids": ["q-2", "q-2"]}, {"question_id": "q-4", "text": "y"}],
        [{"question_id": "q-1", "option_ids": ["q-2", "q-3"]}, {"question_id": "q-4", "text": "y"}],
        [{"question_id": "q-1", "option_ids": ["q-2"]}, {"question_id": "q-4", "option_ids": []}],
    ],
)
def test_malformed_answers_are_rejected_as_a_whole(answers) -> None:
    request = _request()

    with pytest.raises(ValueError):
        parse_user_input_submission(request, {"request_id": "req-1", "answers": answers})


def test_stale_or_foreign_submission_is_rejected() -> None:
    request = _request()

    for payload in (
        {
            "request_id": "other",
            "answers": [{"question_id": "q-1", "text": "x"}, {"question_id": "q-4", "text": "y"}],
        },
        {
            "request_id": "req-1",
            "answers": [{"question_id": "q-1", "text": "x"}, {"question_id": "q-4", "text": "y"}],
            "extra": True,
        },
    ):
        with pytest.raises(ValueError):
            parse_user_input_submission(request, payload)


def test_display_content_stays_literal() -> None:
    request = build_user_input_request(
        {
            "questions": [
                {
                    "text": '  Run `rm -rf`? <b>yes</b>\n"quoted"  ',
                    "mode": "single",
                    "options": [
                        {
                            "label": " Approve & run ",
                            "description": "<script>alert(1)</script>\n{literal}",
                        }
                    ],
                }
            ]
        },
        request_id="req-1",
        ids=SequentialIds("q"),
    )

    question = request.questions[0]
    assert question.text == '  Run `rm -rf`? <b>yes</b>\n"quoted"  '
    assert question.options[0].label == " Approve & run "
    assert question.options[0].description == "<script>alert(1)</script>\n{literal}"

    answer = parse_user_input_submission(
        request, {"request_id": "req-1", "answers": [{"question_id": "q-1", "text": " <i>no</i> "}]}
    )
    assert answer.for_question("q-1") == TextAnswer(question_id="q-1", text=" <i>no</i> ")


def test_ask_user_tool_schema_advertises_structured_questions() -> None:
    assert ASK_USER_TOOL_SPEC.name == ASK_USER_TOOL_NAME == "ask_user"
    description = ASK_USER_TOOL_SPEC.description
    assert "materially affect scope" in description
    assert "externally observable behavior" in description
    assert "compatibility, or acceptance criteria" in description
    assert "you must ask through this tool before continuing" in description
    assert "waiting for the user's response is a normal and expected part of the workflow" in (
        description
    )
    assert "not an error" in description
    assert "Do not make material decisions on the user's behalf and do not guess." in description
    assert "For minor details you may make reasonable assumptions (record them)" in description
    assert "single- or multiple-choice" in description
    assert "free text" in description
    parameters = ASK_USER_TOOL_SPEC.parameters
    assert parameters["required"] == ["questions"]
    assert parameters["additionalProperties"] is False
    question_schema = parameters["properties"]["questions"]["items"]
    assert question_schema["required"] == ["text", "mode", "options"]
    assert question_schema["additionalProperties"] is False
    assert question_schema["properties"]["mode"]["enum"] == ["single", "multiple"]
    option_schema = question_schema["properties"]["options"]["items"]
    assert option_schema["required"] == ["label"]
    assert option_schema["additionalProperties"] is False


def test_tool_call_arguments_build_the_request() -> None:
    call = ToolCall(id="call-1", name=ASK_USER_TOOL_NAME, arguments=QUESTIONS)

    request = build_user_input_request(call.arguments, request_id="req-1", ids=SequentialIds("q"))

    assert [question.id for question in request.questions] == ["q-1", "q-4"]


class _RecordingAdapter:
    """Turn-scoped human input double that records the requests it receives."""

    def __init__(self, handler=None) -> None:
        self.requests: list[tuple[ToolCall, object]] = []
        self._handler = handler

    async def request_answer(self, call: ToolCall, request) -> UserInputAnswer:
        self.requests.append((call, request))
        if self._handler is None:
            raise AssertionError("an ineligible context must not wait for a user")
        return self._handler(request)


def test_ask_user_requires_an_adapter_and_resumable_client_execution() -> None:
    adapter = _RecordingAdapter()

    assert ask_user_available(adapter, ToolMode.client) is True
    assert ask_user_available(adapter, ToolMode.native) is False
    assert ask_user_available(adapter, ToolMode.none) is False
    assert ask_user_available(adapter, None) is False
    assert ask_user_available(None, ToolMode.client) is False


def test_registration_is_scoped_to_the_eligible_turn() -> None:
    adapter = _RecordingAdapter()
    ids = SequentialIds("q")

    tool = session_ask_user_tool(adapter, ids, ToolMode.client)
    assert tool is not None
    assert tool.spec == ASK_USER_TOOL_SPEC

    assert session_ask_user_tool(adapter, ids, ToolMode.native) is None
    assert session_ask_user_tool(adapter, ids, ToolMode.none) is None
    assert session_ask_user_tool(adapter, ids, None) is None


def test_contexts_without_an_injected_adapter_never_wait_or_create_requests() -> None:
    """Subagent, background and memory-save passes never inject the adapter."""
    adapter = _RecordingAdapter()

    for mode in (ToolMode.client, ToolMode.native, ToolMode.none):
        assert session_ask_user_tool(None, SequentialIds("q"), mode) is None

    assert adapter.requests == []


def test_memory_save_selection_cannot_carry_ask_user() -> None:
    # Memory-save passes build their tool selection from the agent's memory
    # tool names only, and those cannot name ask_user.
    with pytest.raises(ValueError):
        AgentConfig(id="agent-1", name="aodev", memory_tools=(ASK_USER_TOOL_NAME,))
    with pytest.raises(ValueError):
        MemoryToolName(ASK_USER_TOOL_NAME)


async def test_ask_user_tool_waits_through_the_adapter_and_renders_the_answer() -> None:
    request_payload = {
        "questions": [
            {
                "text": "Deploy where?",
                "mode": "single",
                "options": [{"label": "Staging"}, {"label": "Production"}],
            }
        ]
    }
    # The answer uses the identifiers of the request the adapter receives.
    adapter = _RecordingAdapter(
        lambda request: UserInputAnswer(
            request_id=request.id,
            answers=(TextAnswer(question_id=request.questions[0].id, text="staging"),),
        )
    )
    tool = AskUserTool(adapter, SequentialIds("q"))
    call = ToolCall(id="call-1", name=ASK_USER_TOOL_NAME, arguments=request_payload)

    result = await tool.invoke(call)

    assert [received.id for received, _ in adapter.requests] == ["call-1"]
    assert result.tool_call_id == "call-1"
    assert json.loads(result.content) == [
        {"question_id": "q-2", "question": "Deploy where?", "answer": "staging"}
    ]


async def test_malformed_call_reports_a_tool_error_without_a_pending_request() -> None:
    adapter = _RecordingAdapter()
    tool = AskUserTool(adapter, SequentialIds("q"))

    with pytest.raises(ValueError):
        await tool.invoke(
            ToolCall(id="call-1", name=ASK_USER_TOOL_NAME, arguments={"questions": []})
        )

    assert adapter.requests == []


# -- declined results and typed resolution outcomes ----------------------


def _checkpoint(phase, *, answer=None, outcome=None):
    request = _request()
    return UserInputCheckpoint(
        turn_id="turn-1",
        session_id="session-1",
        request_id=request.id,
        call_id="call-1",
        request=request,
        phase=phase,
        actor=Author(kind="human", id="local-human"),
        history_position=2,
        answer=answer,
        outcome=outcome,
    )


def test_declined_result_is_machine_readable() -> None:
    assert json.loads(render_user_input_declined()) == {"declined": True}
    # The marker is stable: it identifies the decline without question data.
    assert "question" not in render_user_input_declined()


def test_ready_checkpoint_requires_a_matching_typed_outcome() -> None:
    request = _request()
    answer = UserInputAnswer(
        request_id=request.id,
        answers=(TextAnswer(question_id=request.questions[0].id, text="staging"),),
    )

    # Valid typed resolutions construct.
    answered = _checkpoint(UserInputPhase.ready, answer=answer, outcome=UserInputOutcome.answered)
    assert answered.outcome is UserInputOutcome.answered
    dismissed = _checkpoint(UserInputPhase.ready, outcome=UserInputOutcome.dismissed)
    assert dismissed.answer is None

    # Pending carries no resolution.
    with pytest.raises(ValueError):
        _checkpoint(UserInputPhase.pending, outcome=UserInputOutcome.dismissed)
    with pytest.raises(ValueError):
        _checkpoint(UserInputPhase.pending, answer=answer, outcome=UserInputOutcome.answered)

    # Ready requires a coherent outcome and payload.
    with pytest.raises(ValueError):
        _checkpoint(UserInputPhase.ready)
    with pytest.raises(ValueError):
        _checkpoint(UserInputPhase.ready, answer=answer)
    with pytest.raises(ValueError):
        _checkpoint(UserInputPhase.ready, outcome=UserInputOutcome.answered)
    with pytest.raises(ValueError):
        _checkpoint(UserInputPhase.ready, answer=answer, outcome=UserInputOutcome.dismissed)


def test_invalid_submissions_remain_rejected_alongside_dismissal() -> None:
    """The decline path shares the validation contract; nothing loosened."""
    request = _request()
    question_id = request.questions[0].id

    for payload in (
        {
            "request_id": request.id,
            "answers": [{"question_id": question_id, "text": "x", "option_ids": ["q-2"]}],
        },
        {"request_id": request.id, "answers": []},
        {
            "request_id": request.id,
            "answers": [{"question_id": "q-9", "text": "x"}],
        },
        {"request_id": "other", "answers": [{"question_id": question_id, "text": "x"}]},
    ):
        with pytest.raises(ValueError):
            parse_user_input_submission(request, payload)

    # A valid submission still parses beside the decline path.
    accepted = parse_user_input_submission(
        request,
        {
            "request_id": request.id,
            "answers": [
                {"question_id": request.questions[0].id, "text": "x"},
                {"question_id": request.questions[1].id, "text": "y"},
            ],
        },
    )
    assert accepted.request_id == request.id
