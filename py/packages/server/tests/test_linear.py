import asyncio
import gzip
import json
import sqlite3
import stat

import httpx
import pytest
from aodev_core import error_reporting
from aodev_core.domain import ToolCall
from aodev_core.errors import ToolExecutionError
from aodev_server import linear
from aodev_server.integrations import (
    BUILTIN_INTEGRATIONS,
    IntegrationCredentials,
    IntegrationService,
)
from aodev_server.tools import ToolArgumentError
from aodev_store.sqlite import SqliteSessionStore
from loguru import logger

pytestmark = pytest.mark.asyncio
_ASYNC_CLIENT = httpx.AsyncClient
_ENDPOINT = "https://linear.test/base"
_KEY = "lin_api_fake_secret"
_TEAM = "11111111-1111-4111-8111-111111111111"
_USER = "22222222-2222-4222-8222-222222222222"
_STATE = "33333333-3333-4333-8333-333333333333"
_PROJECT = "44444444-4444-4444-8444-444444444444"
_LABEL = "55555555-5555-4555-8555-555555555555"
_PARENT = "66666666-6666-4666-8666-666666666666"


@pytest.fixture
def transport(monkeypatch):
    def install(handler):
        requests = []

        async def handle(request):
            requests.append(request)
            response = handler(request)
            return await response if asyncio.iscoroutine(response) else response

        def client(**kwargs):
            assert kwargs["follow_redirects"] is False
            assert kwargs["trust_env"] is False
            return _ASYNC_CLIENT(transport=httpx.MockTransport(handle), **kwargs)

        monkeypatch.setattr(linear.httpx, "AsyncClient", client)
        return requests

    return install


@pytest.fixture
def reports(monkeypatch):
    records = []
    monkeypatch.setattr(error_reporting, "_reported", True)
    sink = logger.add(lambda message: records.append(message.record["message"]), level="ERROR")
    try:
        yield records
    finally:
        logger.remove(sink)


def graphql(payload, *, status=200):
    return httpx.Response(status, json=payload)


def users_payload(*, names=("Ada",), next_cursor=None):
    return {
        "data": {
            "users": {
                "nodes": [
                    {"id": _USER, "name": name, "displayName": f"{name} Lovelace"} for name in names
                ],
                "pageInfo": {
                    "hasNextPage": next_cursor is not None,
                    "endCursor": next_cursor,
                },
            }
        }
    }


async def test_linear_is_registered_with_all_eight_tools():
    definitions = {entry.id: entry for entry in BUILTIN_INTEGRATIONS}
    definition = definitions["linear"]
    assert (definition.name, definition.default_endpoint) == (
        "Linear",
        "https://api.linear.app",
    )
    tools = definition.tools(definition.default_endpoint, _KEY)
    assert [entry.operation_key for entry in tools] == [
        "list_teams",
        "list_users",
        "list_issues",
        "get_issue",
        "list_projects",
        "create_issue",
        "update_issue",
        "add_comment",
    ]
    assert [entry.tool.spec.name for entry in tools] == [
        "linear_list_teams",
        "linear_list_users",
        "linear_list_issues",
        "linear_get_issue",
        "linear_list_projects",
        "linear_create_issue",
        "linear_update_issue",
        "linear_add_comment",
    ]
    assert [type(entry.tool) for entry in tools] == [
        linear.LinearListTeamsTool,
        linear.LinearListUsersTool,
        linear.LinearListIssuesTool,
        linear.LinearGetIssueTool,
        linear.LinearListProjectsTool,
        linear.LinearCreateIssueTool,
        linear.LinearUpdateIssueTool,
        linear.LinearAddCommentTool,
    ]


async def test_linear_credentials_follow_the_catalog_lifecycle(tmp_path):
    database = tmp_path / "sessions.db"
    key_file = database.with_name(database.name + ".integration-key")
    store = SqliteSessionStore(database)
    service = IntegrationService(BUILTIN_INTEGRATIONS, store, IntegrationCredentials(key_file))
    try:
        assert (await service.get("linear")).status == "needs_api_key"
        saved = await service.patch("linear", {"api_key": _KEY})
        assert saved.status == "ready" and saved.has_api_key
        assert stat.S_IMODE(key_file.stat().st_mode) == 0o600

        same_origin = await service.patch("linear", {"endpoint": "https://api.linear.app/v1"})
        assert same_origin.status == "ready" and same_origin.has_api_key
        with sqlite3.connect(database) as connection:
            (ciphertext,) = connection.execute(
                "SELECT credential FROM integration_settings"
            ).fetchone()
        assert isinstance(ciphertext, bytes)
        assert _KEY.encode() not in ciphertext

        moved = await service.patch("linear", {"endpoint": "https://linear.example"})
        assert moved.status == "needs_api_key" and not moved.has_api_key

        await service.patch("linear", {"endpoint": "https://api.linear.app", "api_key": _KEY})
        assert (await service.patch("linear", {"api_key": None})).has_api_key is False
        assert await service.contributions(("linear",)) == ()
    finally:
        await store.aclose()


async def test_transport_auth_query_variables_and_timeouts(transport):
    def handle(request):
        assert request.url == "https://linear.test/base/graphql"
        assert request.method == "POST"
        assert request.headers["authorization"] == _KEY
        assert request.headers["content-type"] == "application/json"
        body = json.loads(request.content)
        assert "query LinearUsers" in body["query"]
        assert body["variables"] == {"first": 20, "after": None}
        assert request.extensions["timeout"] == {
            "connect": 5.0,
            "read": 15.0,
            "write": 15.0,
            "pool": 15.0,
        }
        return graphql(users_payload())

    requests = transport(handle)
    result = await linear.LinearListUsersTool(_ENDPOINT + "/", _KEY).invoke(
        ToolCall("call", "linear_list_users", {})
    )
    assert json.loads(result.content) == {
        "users": [{"id": _USER, "name": "Ada", "display_name": "Ada Lovelace"}]
    }
    assert len(requests) == 1


@pytest.mark.parametrize(
    ("status", "kind", "detail"),
    [
        (307, "redirect", "redirects are disabled"),
        (400, "rejected", "rejected the request"),
        (401, "rejected", "rejected the configured API key"),
        (403, "rejected", "rejected the configured API key"),
        (429, "rate_limited", "rate limit"),
        (503, "unavailable", "temporarily unavailable"),
    ],
)
async def test_http_failures_are_safe_and_make_one_request(
    transport, reports, status, kind, detail
):
    requests = transport(
        lambda _: httpx.Response(
            status, text=f"Upstream body {_KEY}", headers={"location": "https://elsewhere.test"}
        )
    )

    with pytest.raises(ToolExecutionError, match=detail) as failure:
        await linear.LinearListUsersTool(_ENDPOINT, _KEY).invoke(
            ToolCall("call", "linear_list_users", {})
        )
    assert error_reporting.error_already_reported(failure.value)
    error_reporting.report_server_error("tool", "invoke", error=failure.value)
    assert len(requests) == len(reports) == 1
    assert (
        f"operation=linear_list_users error=ToolExecutionError kind={kind} status={status}"
        in reports[0]
    )
    assert detail in failure.value.explanation
    for text in (str(failure.value), failure.value.explanation, reports[0]):
        assert _KEY not in text
        assert "Upstream body" not in text
        assert "elsewhere.test" not in text


@pytest.mark.parametrize(
    ("code", "kind", "detail"),
    [
        ("AUTHENTICATION_ERROR", "rejected", "rejected the configured API key"),
        ("RATELIMITED", "rate_limited", "rate limit"),
        ("COMPLEXITY_LIMIT_EXCEEDED", "rejected", "too complex"),
        ("USAGE_LIMIT_EXCEEDED", "usage_limited", "usage limit"),
        ("BAD_USER_INPUT", "rejected", "rejected the request"),
        ("SOMETHING_NEW", "rejected", "rejected the request"),
    ],
)
async def test_graphql_errors_are_classified_without_echoing_messages(
    transport, reports, code, kind, detail
):
    transport(
        lambda _: graphql(
            {
                "errors": [
                    {
                        "message": f"Private provider message {_KEY}",
                        "extensions": {"code": code},
                    }
                ],
                "data": None,
            }
        )
    )
    with pytest.raises(ToolExecutionError, match=detail) as failure:
        await linear.LinearListUsersTool(_ENDPOINT, _KEY).invoke(
            ToolCall("call", "linear_list_users", {})
        )
    assert len(reports) == 1 and f"kind={kind}" in reports[0]
    assert "Private provider message" not in reports[0]
    assert _KEY not in failure.value.explanation


@pytest.mark.parametrize(
    ("content", "headers", "detail"),
    [
        (b"not JSON", {}, "invalid response"),
        (b"[]", {}, "invalid response"),
        (b'{"errors": "bad"}', {}, "invalid response"),
        (b'{"data": []}', {}, "invalid response"),
        (b"bad gzip", {"Content-Encoding": "gzip"}, "invalid response"),
        (gzip.compress(b"x" * (2 * 1024 * 1024 + 1)), {"Content-Encoding": "gzip"}, "size limit"),
    ],
)
async def test_invalid_or_oversized_decoded_body(transport, reports, content, headers, detail):
    transport(lambda _: httpx.Response(200, stream=httpx.ByteStream(content), headers=headers))
    with pytest.raises(ToolExecutionError, match=detail):
        await linear.LinearListUsersTool(_ENDPOINT, _KEY).invoke(
            ToolCall("call", "linear_list_users", {})
        )
    assert len(reports) == 1


@pytest.mark.parametrize(
    ("exception", "kind"),
    [(httpx.ReadTimeout, "timeout"), (httpx.ConnectError, "unavailable")],
)
async def test_transport_exceptions_hide_native_diagnostics(transport, reports, exception, kind):
    def handle(request):
        raise exception(f"Private diagnostics {_KEY}", request=request)

    transport(handle)
    with pytest.raises(ToolExecutionError) as failure:
        await linear.LinearListUsersTool(_ENDPOINT, _KEY).invoke(
            ToolCall("call", "linear_list_users", {})
        )
    assert len(reports) == 1 and f"kind={kind}" in reports[0]
    assert _KEY not in str(failure.value)
    assert "Private diagnostics" not in reports[0]


async def test_team_pages_are_bounded_and_cursor_is_returned(transport):
    def handle(request):
        assert json.loads(request.content)["variables"] == {"first": 1, "after": "next-team"}
        states = [
            {"id": _STATE, "name": f"State {index}", "type": "started"} for index in range(60)
        ]
        labels = [{"id": _LABEL, "name": f"Label {index}"} for index in range(60)]
        return graphql(
            {
                "data": {
                    "teams": {
                        "nodes": [
                            {
                                "id": _TEAM,
                                "key": "ENG",
                                "name": "Engineering",
                                "states": {"nodes": states},
                                "labels": {"nodes": labels},
                            },
                            {"id": "bad"},
                        ],
                        "pageInfo": {"hasNextPage": True, "endCursor": "next-page"},
                    }
                }
            }
        )

    transport(handle)
    result = await linear.LinearListTeamsTool(_ENDPOINT, _KEY).invoke(
        ToolCall("call", "linear_list_teams", {"limit": 1, "after": "next-team"})
    )
    payload = json.loads(result.content)
    assert payload["next_cursor"] == "next-page"
    assert payload["teams"][0]["id"] == _TEAM
    assert len(payload["teams"][0]["states"]) == 50
    assert len(payload["teams"][0]["labels"]) == 50


async def test_empty_team_page_has_no_cursor(transport):
    transport(
        lambda _: graphql(
            {
                "data": {
                    "teams": {
                        "nodes": [],
                        "pageInfo": {"hasNextPage": False, "endCursor": "ignored"},
                    }
                }
            }
        )
    )
    result = await linear.LinearListTeamsTool(_ENDPOINT, _KEY).invoke(
        ToolCall("call", "linear_list_teams", {})
    )
    assert json.loads(result.content) == {"teams": []}


@pytest.mark.parametrize(
    "arguments",
    [
        {"limit": 0},
        {"limit": 51},
        {"limit": True},
        {"after": ""},
        {"after": "x" * 513},
        {"unknown": True},
    ],
)
async def test_team_arguments_fail_before_networking(transport, arguments):
    requested = transport(lambda _: graphql(users_payload()))
    with pytest.raises(ToolArgumentError):
        await linear.LinearListTeamsTool(_ENDPOINT, _KEY).invoke(
            ToolCall("call", "linear_list_teams", arguments)
        )
    assert requested == []


async def test_user_pages_honor_explicit_limit_and_cursor(transport):
    def handle(request):
        assert json.loads(request.content)["variables"] == {"first": 2, "after": "cursor"}
        return graphql(users_payload(names=("Ada", "Grace"), next_cursor="next-user"))

    transport(handle)
    result = await linear.LinearListUsersTool(_ENDPOINT, _KEY).invoke(
        ToolCall("call", "linear_list_users", {"limit": 2, "after": "cursor"})
    )
    payload = json.loads(result.content)
    assert [user["name"] for user in payload["users"]] == ["Ada", "Grace"]
    assert payload["next_cursor"] == "next-user"


async def test_empty_user_page_and_echoed_key_redaction(transport):
    def handle(_request):
        return graphql(users_payload(names=(f"Echo {_KEY}",)))

    transport(handle)
    result = await linear.LinearListUsersTool(_ENDPOINT, _KEY).invoke(
        ToolCall("call", "linear_list_users", {})
    )
    payload = json.loads(result.content)
    assert payload["users"][0]["name"] == "Echo [redacted]"
    assert _KEY not in result.content

    transport(
        lambda _: graphql({"data": {"users": {"nodes": [], "pageInfo": {"hasNextPage": False}}}})
    )
    empty = await linear.LinearListUsersTool(_ENDPOINT, _KEY).invoke(
        ToolCall("call", "linear_list_users", {})
    )
    assert json.loads(empty.content) == {"users": []}


async def test_issue_list_filters_order_and_bounded_summary(transport):
    def handle(request):
        body = json.loads(request.content)
        assert "orderBy: updatedAt" in body["query"]
        assert body["variables"] == {
            "first": 3,
            "after": "issue-cursor",
            "filter": {
                "team": {"id": {"eq": _TEAM}},
                "project": {"id": {"eq": _PROJECT}},
                "assignee": {"id": {"eq": _USER}},
                "state": {"id": {"eq": _STATE}},
                "or": [
                    {"title": {"containsIgnoreCase": "login bug"}},
                    {"description": {"containsIgnoreCase": "login bug"}},
                ],
            },
            "includeArchived": True,
        }
        return graphql(
            {
                "data": {
                    "issues": {
                        "nodes": [
                            {
                                "id": "issue-id",
                                "identifier": "ENG-123",
                                "title": "T" * 300,
                                "priority": 2,
                                "priorityLabel": "High",
                                "state": {"id": _STATE, "name": "In Progress", "type": "started"},
                                "assignee": {"id": _USER, "name": "Ada", "displayName": "Ada L"},
                                "team": {"id": _TEAM, "key": "ENG", "name": "Engineering"},
                                "project": {"id": _PROJECT, "name": "Roadmap"},
                                "labels": {"nodes": [{"id": _LABEL, "name": "Bug"}]},
                                "createdAt": "2026-01-01T00:00:00Z",
                                "updatedAt": "2026-01-02T00:00:00Z",
                                "url": "https://linear.app/acme/issue/ENG-123",
                            }
                        ],
                        "pageInfo": {"hasNextPage": True, "endCursor": "next-issue"},
                    }
                }
            }
        )

    transport(handle)
    result = await linear.LinearListIssuesTool(_ENDPOINT, _KEY).invoke(
        ToolCall(
            "call",
            "linear_list_issues",
            {
                "team_id": _TEAM,
                "project_id": _PROJECT,
                "assignee_id": _USER,
                "state_id": _STATE,
                "query": "  login bug  ",
                "include_archived": True,
                "limit": 3,
                "after": "issue-cursor",
            },
        )
    )
    payload = json.loads(result.content)
    issue = payload["issues"][0]
    assert payload["next_cursor"] == "next-issue"
    assert issue["identifier"] == "ENG-123"
    assert len(issue["title"]) == 255
    assert issue["state"]["name"] == "In Progress"
    assert issue["assignee"]["display_name"] == "Ada L"
    assert issue["labels"] == [{"id": _LABEL, "name": "Bug"}]


async def test_empty_issue_list_and_archived_default(transport):
    def handle(request):
        body = json.loads(request.content)
        assert body["variables"]["filter"] is None
        assert body["variables"]["includeArchived"] is False
        return graphql(
            {
                "data": {
                    "issues": {
                        "nodes": [],
                        "pageInfo": {"hasNextPage": False, "endCursor": None},
                    }
                }
            }
        )

    transport(handle)
    result = await linear.LinearListIssuesTool(_ENDPOINT, _KEY).invoke(
        ToolCall("call", "linear_list_issues", {})
    )
    assert json.loads(result.content) == {"issues": []}


@pytest.mark.parametrize(
    "arguments",
    [
        {"team_id": "ENG"},
        {"project_id": "not-a-uuid"},
        {"assignee_id": ""},
        {"state_id": "x" * 129},
        {"query": "   "},
        {"include_archived": "yes"},
        {"limit": 0},
        {"after": "x" * 513},
    ],
)
async def test_issue_filters_fail_before_networking(transport, arguments):
    requested = transport(lambda _: graphql({"data": {}}))
    with pytest.raises(ToolArgumentError):
        await linear.LinearListIssuesTool(_ENDPOINT, _KEY).invoke(
            ToolCall("call", "linear_list_issues", arguments)
        )
    assert requested == []


async def test_get_issue_default_and_custom_comment_limits(transport):
    def payload(comment_count):
        return {
            "data": {
                "issue": {
                    "id": "issue-id",
                    "identifier": "ENG-123",
                    "title": "Login fails",
                    "description": "D" * 25_000,
                    "priority": 1,
                    "state": {"id": _STATE, "name": "Triage", "type": "triage"},
                    "assignee": {"id": _USER, "name": "Ada"},
                    "team": {"id": _TEAM, "key": "ENG", "name": "Engineering"},
                    "project": None,
                    "labels": {"nodes": []},
                    "createdAt": "2026-01-01T00:00:00Z",
                    "updatedAt": "2026-01-02T00:00:00Z",
                    "url": "https://linear.app/acme/issue/ENG-123",
                    "comments": {
                        "nodes": [
                            {
                                "id": f"comment-{index}",
                                "body": "B" * 5_000,
                                "createdAt": "2026-01-03T00:00:00Z",
                                "url": "https://linear.app/acme/comment/1",
                                "user": {"id": _USER, "name": "Ada", "displayName": "Ada L"},
                            }
                            for index in range(comment_count)
                        ],
                        "pageInfo": {"hasNextPage": True, "endCursor": "comments"},
                    },
                }
            }
        }

    for comment_limit, comment_first in ((10, 10), (20, 20)):

        def handle(request, expected=comment_first):
            body = json.loads(request.content)
            assert body["variables"] == {"id": "ENG-123", "commentFirst": expected}
            return graphql(payload(25))

        transport(handle)
        result = await linear.LinearGetIssueTool(_ENDPOINT, _KEY).invoke(
            ToolCall("call", "linear_get_issue", {"issue": "ENG-123"})
            if comment_limit == 10
            else ToolCall(
                "call",
                "linear_get_issue",
                {"issue": "ENG-123", "comment_limit": comment_limit},
            )
        )
        issue = json.loads(result.content)["issue"]
        assert len(issue["description"]) == 20_000
        assert len(issue["comments"]) == comment_limit
        assert len(issue["comments"][0]["body"]) == 4_000
        assert issue["comments"][0]["author"]["display_name"] == "Ada L"


async def test_get_issue_missing_and_invalid_arguments(transport):
    transport(lambda _: graphql({"data": {"issue": None}}))
    with pytest.raises(ToolExecutionError, match="not found"):
        await linear.LinearGetIssueTool(_ENDPOINT, _KEY).invoke(
            ToolCall("call", "linear_get_issue", {"issue": "ENG-123"})
        )

    requested = transport(lambda _: graphql({"data": {"issue": None}}))
    for arguments in (
        {"issue": "ENG 123"},
        {"issue": "not-an-issue"},
        {"issue": ""},
        {"issue": "ENG-123", "comment_limit": 21},
        {"issue": "ENG-123", "comment_limit": True},
        {"issue": "ENG-123", "unknown": True},
    ):
        with pytest.raises(ToolArgumentError):
            await linear.LinearGetIssueTool(_ENDPOINT, _KEY).invoke(
                ToolCall("call", "linear_get_issue", arguments)
            )
    assert requested == []


async def test_projects_pages_and_bounded_summary(transport):
    def handle(request):
        body = json.loads(request.content)
        assert body["variables"] == {
            "first": 2,
            "after": "project-cursor",
            "includeArchived": True,
        }
        return graphql(
            {
                "data": {
                    "projects": {
                        "nodes": [
                            {
                                "id": _PROJECT,
                                "name": "Launch",
                                "state": "started",
                                "progress": 0.5,
                                "targetDate": "2026-06-01",
                                "url": "https://linear.app/acme/project/launch",
                                "lead": {"id": _USER, "name": "Ada", "displayName": "Ada L"},
                            },
                            {"id": "bad"},
                        ],
                        "pageInfo": {"hasNextPage": True, "endCursor": "next-project"},
                    }
                }
            }
        )

    transport(handle)
    result = await linear.LinearListProjectsTool(_ENDPOINT, _KEY).invoke(
        ToolCall(
            "call",
            "linear_list_projects",
            {"limit": 2, "after": "project-cursor", "include_archived": True},
        )
    )
    payload = json.loads(result.content)
    assert payload["next_cursor"] == "next-project"
    assert payload["projects"] == [
        {
            "id": _PROJECT,
            "name": "Launch",
            "state": "started",
            "progress": 0.5,
            "target_date": "2026-06-01",
            "lead": {"id": _USER, "name": "Ada", "display_name": "Ada L"},
            "url": "https://linear.app/acme/project/launch",
        }
    ]


async def test_empty_project_page_and_invalid_arguments(transport):
    transport(
        lambda _: graphql(
            {
                "data": {
                    "projects": {
                        "nodes": [],
                        "pageInfo": {"hasNextPage": False, "endCursor": None},
                    }
                }
            }
        )
    )
    result = await linear.LinearListProjectsTool(_ENDPOINT, _KEY).invoke(
        ToolCall("call", "linear_list_projects", {})
    )
    assert json.loads(result.content) == {"projects": []}

    requested = transport(lambda _: graphql({"data": {}}))
    for arguments in ({"limit": 51}, {"after": ""}, {"include_archived": 1}):
        with pytest.raises(ToolArgumentError):
            await linear.LinearListProjectsTool(_ENDPOINT, _KEY).invoke(
                ToolCall("call", "linear_list_projects", arguments)
            )
    assert requested == []


async def test_create_issue_sends_only_supplied_fields(transport):
    def handle(request):
        body = json.loads(request.content)
        assert "mutation LinearCreateIssue" in body["query"]
        assert body["variables"] == {
            "input": {
                "teamId": _TEAM,
                "title": "Crash on save",
                "description": "Steps to reproduce",
                "assigneeId": _USER,
                "stateId": _STATE,
                "projectId": _PROJECT,
                "priority": 2,
                "labelIds": [_LABEL],
                "parentId": "ENG-1",
            }
        }
        return graphql(
            {
                "data": {
                    "issueCreate": {
                        "success": True,
                        "issue": {
                            "id": "issue-id",
                            "identifier": "ENG-124",
                            "title": "Crash on save",
                            "state": {"id": _STATE, "name": "Backlog", "type": "backlog"},
                            "team": {"id": _TEAM, "key": "ENG", "name": "Engineering"},
                            "url": "https://linear.app/acme/issue/ENG-124",
                        },
                    }
                }
            }
        )

    transport(handle)
    result = await linear.LinearCreateIssueTool(_ENDPOINT, _KEY).invoke(
        ToolCall(
            "call",
            "linear_create_issue",
            {
                "team_id": _TEAM,
                "title": "Crash on save",
                "description": "Steps to reproduce",
                "assignee_id": _USER,
                "state_id": _STATE,
                "project_id": _PROJECT,
                "priority": 2,
                "label_ids": [_LABEL],
                "parent_id": "ENG-1",
            },
        )
    )
    issue = json.loads(result.content)["issue"]
    assert issue["identifier"] == "ENG-124"
    assert issue["state"]["name"] == "Backlog"
    assert issue["team"]["key"] == "ENG"


async def test_create_issue_minimal_and_validation(transport):
    def handle(request):
        assert json.loads(request.content)["variables"] == {
            "input": {"teamId": _TEAM, "title": "Minimal"}
        }
        return graphql(
            {
                "data": {
                    "issueCreate": {
                        "success": True,
                        "issue": {
                            "id": "issue-id",
                            "identifier": "ENG-125",
                            "title": "Minimal",
                            "state": None,
                            "team": {"id": _TEAM, "key": "ENG", "name": "Engineering"},
                            "url": "https://linear.app/acme/issue/ENG-125",
                        },
                    }
                }
            }
        )

    transport(handle)
    await linear.LinearCreateIssueTool(_ENDPOINT, _KEY).invoke(
        ToolCall("call", "linear_create_issue", {"team_id": _TEAM, "title": "Minimal"})
    )

    requested = transport(lambda _: graphql({"data": {}}))
    for arguments in (
        {"title": "Missing team"},
        {"team_id": _TEAM, "title": "   "},
        {"team_id": "ENG", "title": "Bad team"},
        {"team_id": _TEAM, "title": "T" * 256},
        {"team_id": _TEAM, "title": "Bad", "priority": 5},
        {"team_id": _TEAM, "title": "Bad", "label_ids": [_LABEL] * 21},
        {"team_id": _TEAM, "title": "Bad", "label_ids": ["bad"]},
        {"team_id": _TEAM, "title": "Bad", "unknown": True},
    ):
        with pytest.raises(ToolArgumentError):
            await linear.LinearCreateIssueTool(_ENDPOINT, _KEY).invoke(
                ToolCall("call", "linear_create_issue", arguments)
            )
    assert requested == []


async def test_create_issue_failed_mutation_does_not_retry(transport, reports):
    transport(
        lambda _: graphql(
            {
                "data": {
                    "issueCreate": {
                        "success": False,
                        "issue": None,
                    }
                }
            }
        )
    )
    with pytest.raises(ToolExecutionError, match="rejected the issue change"):
        await linear.LinearCreateIssueTool(_ENDPOINT, _KEY).invoke(
            ToolCall("call", "linear_create_issue", {"team_id": _TEAM, "title": "Title"})
        )
    assert len(reports) == 1


async def test_update_issue_sends_only_changed_fields_and_allows_unassign(transport):
    def handle(request):
        body = json.loads(request.content)
        assert "mutation LinearUpdateIssue" in body["query"]
        assert body["variables"] == {
            "id": "ENG-123",
            "input": {
                "title": "New title",
                "assigneeId": None,
                "stateId": _STATE,
                "priority": 4,
                "labelIds": [],
            },
        }
        return graphql(
            {
                "data": {
                    "issueUpdate": {
                        "success": True,
                        "issue": {
                            "id": "issue-id",
                            "identifier": "ENG-123",
                            "title": "New title",
                            "state": {"id": _STATE, "name": "Done", "type": "completed"},
                            "team": {"id": _TEAM, "key": "ENG", "name": "Engineering"},
                            "url": "https://linear.app/acme/issue/ENG-123",
                        },
                    }
                }
            }
        )

    transport(handle)
    result = await linear.LinearUpdateIssueTool(_ENDPOINT, _KEY).invoke(
        ToolCall(
            "call",
            "linear_update_issue",
            {
                "issue": "ENG-123",
                "title": "New title",
                "assignee_id": None,
                "state_id": _STATE,
                "priority": 4,
                "label_ids": [],
            },
        )
    )
    issue = json.loads(result.content)["issue"]
    assert issue["title"] == "New title"
    assert issue["state"]["name"] == "Done"


async def test_update_issue_rejects_empty_or_invalid_changes(transport):
    requested = transport(lambda _: graphql({"data": {}}))
    for arguments in (
        {"issue": "ENG-123"},
        {"issue": "ENG-123", "unknown": "value"},
        {"issue": "ENG 123", "title": "New"},
        {"issue": "ENG-123", "title": "   "},
        {"issue": "ENG-123", "assignee_id": "bad"},
        {"issue": "ENG-123", "priority": 5},
    ):
        with pytest.raises(ToolArgumentError):
            await linear.LinearUpdateIssueTool(_ENDPOINT, _KEY).invoke(
                ToolCall("call", "linear_update_issue", arguments)
            )
    assert requested == []


async def test_update_issue_failed_mutation_does_not_retry(transport, reports):
    transport(lambda _: graphql({"data": {"issueUpdate": {"success": False, "issue": None}}}))
    with pytest.raises(ToolExecutionError, match="rejected the issue change"):
        await linear.LinearUpdateIssueTool(_ENDPOINT, _KEY).invoke(
            ToolCall("call", "linear_update_issue", {"issue": "ENG-123", "title": "New"})
        )
    assert len(reports) == 1


async def test_add_comment_sends_parent_and_returns_identity(transport):
    def handle(request):
        body = json.loads(request.content)
        assert "mutation LinearAddComment" in body["query"]
        assert body["variables"] == {
            "input": {
                "issueId": "ENG-123",
                "body": "Thanks for the report",
                "parentId": _PARENT,
            }
        }
        return graphql(
            {
                "data": {
                    "commentCreate": {
                        "success": True,
                        "comment": {
                            "id": "comment-id",
                            "url": "https://linear.app/acme/comment/1",
                            "createdAt": "2026-01-03T00:00:00Z",
                        },
                    }
                }
            }
        )

    transport(handle)
    result = await linear.LinearAddCommentTool(_ENDPOINT, _KEY).invoke(
        ToolCall(
            "call",
            "linear_add_comment",
            {
                "issue": "ENG-123",
                "body": "Thanks for the report",
                "parent_comment_id": _PARENT,
            },
        )
    )
    assert json.loads(result.content) == {
        "comment": {
            "id": "comment-id",
            "url": "https://linear.app/acme/comment/1",
            "created_at": "2026-01-03T00:00:00Z",
        }
    }


async def test_add_comment_validation_and_failed_mutation(transport, reports):
    requested = transport(lambda _: graphql({"data": {}}))
    for arguments in (
        {"issue": "ENG-123", "body": "   "},
        {"issue": "ENG-123", "body": "B" * 20_001},
        {"issue": "ENG 123", "body": "Text"},
        {"issue": "ENG-123", "body": "Text", "parent_comment_id": "bad"},
        {"issue": "ENG-123", "body": "Text", "unknown": True},
    ):
        with pytest.raises(ToolArgumentError):
            await linear.LinearAddCommentTool(_ENDPOINT, _KEY).invoke(
                ToolCall("call", "linear_add_comment", arguments)
            )
    assert requested == []

    transport(lambda _: graphql({"data": {"commentCreate": {"success": False, "comment": None}}}))
    with pytest.raises(ToolExecutionError, match="rejected the comment"):
        await linear.LinearAddCommentTool(_ENDPOINT, _KEY).invoke(
            ToolCall("call", "linear_add_comment", {"issue": "ENG-123", "body": "Text"})
        )
    assert len(reports) == 1


async def test_invalid_issue_envelopes_fail_safely(transport, reports):
    for payload in (
        {"data": {"issues": {"nodes": "bad", "pageInfo": {"hasNextPage": False}}}},
        {"data": {"issues": {"nodes": [], "pageInfo": {"hasNextPage": "no"}}}},
        {"data": {"issues": {"nodes": [], "pageInfo": {"hasNextPage": True, "endCursor": ""}}}},
    ):

        def handler(_request, value=payload):
            return graphql(value)

        transport(handler)
        with pytest.raises(ToolExecutionError, match="invalid response"):
            await linear.LinearListIssuesTool(_ENDPOINT, _KEY).invoke(
                ToolCall("call", "linear_list_issues", {})
            )
    assert len(reports) == 3
