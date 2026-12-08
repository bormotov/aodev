"""Bounded Linear GraphQL tools."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Any

import httpx
from aodev_core.domain import ToolCall, ToolResult, ToolSpec
from aodev_core.error_reporting import report_server_error
from aodev_core.errors import ToolExecutionError

from aodev_server.tools import ToolArgumentError, checked_arguments

_MAX_RESPONSE_BYTES = 2 * 1024 * 1024
_TIMEOUT = httpx.Timeout(15.0, connect=5.0)
_DEFAULT_LIMIT = 20
_MAX_LIMIT = 50
_MAX_CURSOR_CHARS = 512
_MAX_ID_CHARS = 128
_MAX_TITLE_CHARS = 255
_MAX_DESCRIPTION_CHARS = 20_000
_MAX_COMMENT_BODY_CHARS = 20_000
_MAX_QUERY_CHARS = 200
_MAX_LABEL_IDS = 20
_DEFAULT_COMMENT_LIMIT = 10
_MAX_COMMENT_LIMIT = 20
_MAX_TEXT_CHARS = 4_000
_MAX_URL_CHARS = 2_048
_MAX_NAME_CHARS = 1_000
_MAX_PRIORITY = 4
LINEAR_TOOL_NAMES = frozenset(
    {
        "linear_list_teams",
        "linear_list_users",
        "linear_list_issues",
        "linear_get_issue",
        "linear_list_projects",
        "linear_create_issue",
        "linear_update_issue",
        "linear_add_comment",
    }
)
_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_IDENTIFIER = re.compile(r"[A-Za-z][A-Za-z0-9]{0,15}-\d{1,12}")

_AUTH_CODES = {
    "AUTHENTICATION_ERROR",
    "UNAUTHENTICATED",
    "FORBIDDEN",
    "PERMISSION_DENIED",
    "ACCESS_DENIED",
}
_RATE_CODES = {"RATELIMITED", "RATE_LIMITED"}
_COMPLEXITY_CODES = {"COMPLEXITY_LIMIT_EXCEEDED", "QUERY_TOO_COMPLEX"}
_USAGE_CODES = {"USAGE_LIMIT_EXCEEDED", "USAGE_LIMITED"}
_REJECTED_CODES = {
    "BAD_USER_INPUT",
    "GRAPHQL_VALIDATION_FAILED",
    "INVALID_INPUT",
    "VALIDATION_FAILED",
}

_TEAMS_QUERY = """
query LinearTeams($first: Int!, $after: String) {
  teams(first: $first, after: $after) {
    nodes {
      id
      key
      name
      states(first: 50) { nodes { id name type } }
      labels(first: 50) { nodes { id name } }
    }
    pageInfo { hasNextPage endCursor }
  }
}
"""

_USERS_QUERY = """
query LinearUsers($first: Int!, $after: String) {
  users(first: $first, after: $after) {
    nodes { id name displayName }
    pageInfo { hasNextPage endCursor }
  }
}
"""

_ISSUES_QUERY = """
query LinearIssues(
  $first: Int!
  $after: String
  $filter: IssueFilter
  $includeArchived: Boolean!
) {
  issues(
    first: $first
    after: $after
    filter: $filter
    orderBy: updatedAt
    includeArchived: $includeArchived
  ) {
    nodes {
      id
      identifier
      title
      priority
      priorityLabel
      state { id name type }
      assignee { id name displayName }
      team { id key name }
      project { id name }
      labels { nodes { id name } }
      createdAt
      updatedAt
      url
    }
    pageInfo { hasNextPage endCursor }
  }
}
"""

_ISSUE_QUERY = """
query LinearIssue($id: String!, $commentFirst: Int!) {
  issue(id: $id) {
    id
    identifier
    title
    description
    priority
    priorityLabel
    state { id name type }
    assignee { id name displayName }
    team { id key name }
    project { id name }
    labels { nodes { id name } }
    createdAt
    updatedAt
    url
    comments(first: $commentFirst) {
      nodes {
        id
        body
        createdAt
        url
        user { id name displayName }
      }
      pageInfo { hasNextPage endCursor }
    }
  }
}
"""

_PROJECTS_QUERY = """
query LinearProjects(
  $first: Int!
  $after: String
  $includeArchived: Boolean!
) {
  projects(
    first: $first
    after: $after
    includeArchived: $includeArchived
    orderBy: updatedAt
  ) {
    nodes {
      id
      name
      state
      progress
      targetDate
      url
      lead { id name displayName }
    }
    pageInfo { hasNextPage endCursor }
  }
}
"""

_CREATE_ISSUE_MUTATION = """
mutation LinearCreateIssue($input: IssueCreateInput!) {
  issueCreate(input: $input) {
    success
    issue {
      id
      identifier
      title
      state { id name type }
      team { id key name }
      url
    }
  }
}
"""

_UPDATE_ISSUE_MUTATION = """
mutation LinearUpdateIssue($id: String!, $input: IssueUpdateInput!) {
  issueUpdate(id: $id, input: $input) {
    success
    issue {
      id
      identifier
      title
      state { id name type }
      team { id key name }
      url
    }
  }
}
"""

_ADD_COMMENT_MUTATION = """
mutation LinearAddComment($input: CommentCreateInput!) {
  commentCreate(input: $input) {
    success
    comment {
      id
      url
      createdAt
    }
  }
}
"""


def _required_text(value: object, name: str, limit: int) -> str:
    message = f"{name} must be nonblank text of at most {limit} characters"
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ToolArgumentError(message)
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ToolArgumentError(message) from None
    return value


def _optional_text(value: object, name: str, limit: int, *, allow_empty: bool = True) -> str:
    message = f"{name} must be text of at most {limit} characters"
    if not isinstance(value, str) or len(value) > limit or (not allow_empty and not value.strip()):
        raise ToolArgumentError(message)
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ToolArgumentError(message) from None
    return value


def _uuid(value: object, name: str) -> str:
    if not isinstance(value, str) or len(value) > _MAX_ID_CHARS or not _UUID.fullmatch(value):
        raise ToolArgumentError(f"{name} must be a Linear UUID")
    return value


def _issue_ref(value: object, name: str) -> str:
    if (
        not isinstance(value, str)
        or not _UUID.fullmatch(value)
        and not _IDENTIFIER.fullmatch(value)
    ):
        raise ToolArgumentError(f"{name} must be a Linear issue UUID or identifier")
    return value


def _optional_uuid(arguments: Mapping[str, Any], name: str) -> str | None:
    if name not in arguments:
        return None
    value = arguments[name]
    if value is None:
        raise ToolArgumentError(f"{name} must be a Linear UUID")
    return _uuid(value, name)


def _read_limit(arguments: Mapping[str, Any]) -> int:
    value = arguments.get("limit", _DEFAULT_LIMIT)
    if type(value) is not int or not 1 <= value <= _MAX_LIMIT:
        raise ToolArgumentError(f"limit must be an integer from 1 to {_MAX_LIMIT}")
    return value


def _cursor(arguments: Mapping[str, Any]) -> str | None:
    value = arguments.get("after")
    if value is None:
        return None
    if not isinstance(value, str) or not value or len(value) > _MAX_CURSOR_CHARS:
        raise ToolArgumentError(
            f"after must be a nonblank cursor of at most {_MAX_CURSOR_CHARS} characters"
        )
    return value


def _include_archived(arguments: Mapping[str, Any]) -> bool:
    value = arguments.get("include_archived", False)
    if type(value) is not bool:
        raise ToolArgumentError("include_archived must be a boolean")
    return value


def _optional_priority(arguments: Mapping[str, Any]) -> int | None:
    if "priority" not in arguments:
        return None
    value = arguments["priority"]
    if type(value) is not int or not 0 <= value <= _MAX_PRIORITY:
        raise ToolArgumentError(f"priority must be an integer from 0 to {_MAX_PRIORITY}")
    return value


def _label_ids(arguments: Mapping[str, Any]) -> list[str] | None:
    if "label_ids" not in arguments:
        return None
    value = arguments["label_ids"]
    if not isinstance(value, list) or len(value) > _MAX_LABEL_IDS:
        raise ToolArgumentError(
            f"label_ids must be an array of at most {_MAX_LABEL_IDS} Linear UUIDs"
        )
    return [_uuid(item, "label_ids") for item in value]


def _comment_limit(arguments: Mapping[str, Any]) -> int:
    value = arguments.get("comment_limit", _DEFAULT_COMMENT_LIMIT)
    if type(value) is not int or not 1 <= value <= _MAX_COMMENT_LIMIT:
        raise ToolArgumentError(f"comment_limit must be an integer from 1 to {_MAX_COMMENT_LIMIT}")
    return value


class LinearTool:
    operation: str

    def __init__(self, endpoint: str, api_key: str) -> None:
        self._endpoint = endpoint.rstrip("/")
        self._api_key = api_key

    async def _query(
        self, operation: str, query: str, variables: Mapping[str, Any]
    ) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(
                timeout=_TIMEOUT, follow_redirects=False, trust_env=False
            ) as client:
                async with client.stream(
                    "POST",
                    f"{self._endpoint}/graphql",
                    headers={"Authorization": self._api_key},
                    json={"query": query, "variables": variables},
                ) as response:
                    status = response.status_code
                    if response.is_redirect:
                        raise self._failure(
                            "Linear redirected the request; redirects are disabled.",
                            kind="redirect",
                            status=status,
                        )
                    if status in (401, 403):
                        raise self._failure(
                            "Linear rejected the configured API key or its permissions.",
                            kind="rejected",
                            status=status,
                        )
                    if status == 429:
                        raise self._failure(
                            "Linear rate limit reached. Try again later.",
                            kind="rate_limited",
                            status=status,
                        )
                    if status >= 500:
                        raise self._failure(
                            "Linear is temporarily unavailable.",
                            kind="unavailable",
                            status=status,
                        )
                    if status != 200:
                        raise self._failure(
                            "Linear rejected the request.",
                            kind="rejected",
                            status=status,
                        )
                    data = bytearray()
                    async for chunk in response.aiter_bytes():
                        if len(data) + len(chunk) > _MAX_RESPONSE_BYTES:
                            raise self._failure(
                                "Linear response exceeded the size limit.",
                                kind="bad_response",
                            )
                        data.extend(chunk)
        except httpx.TimeoutException:
            raise self._failure("Linear request timed out.", kind="timeout") from None
        except httpx.DecodingError:
            raise self._invalid_response() from None
        except httpx.HTTPError:
            raise self._failure("Linear could not be reached.", kind="unavailable") from None

        try:
            result = json.loads(data)
        except (ValueError, RecursionError):
            raise self._invalid_response() from None
        if not isinstance(result, dict):
            raise self._invalid_response()
        errors = result.get("errors")
        if errors is not None:
            if not isinstance(errors, list):
                raise self._invalid_response()
            if errors:
                raise self._graphql_failure(errors)
        data_value = result.get("data")
        if not isinstance(data_value, dict):
            raise self._invalid_response()
        return data_value

    def _graphql_failure(self, errors: list[Any]) -> ToolExecutionError:
        codes = set()
        for error in errors:
            if not isinstance(error, dict):
                return self._invalid_response()
            extensions = error.get("extensions")
            if isinstance(extensions, dict) and isinstance(code := extensions.get("code"), str):
                codes.add(code.upper())
        if codes & _AUTH_CODES:
            return self._failure(
                "Linear rejected the configured API key or its permissions.",
                kind="rejected",
            )
        if codes & _RATE_CODES:
            return self._failure("Linear rate limit reached. Try again later.", kind="rate_limited")
        if codes & _COMPLEXITY_CODES:
            return self._failure(
                "Linear rejected the query because it is too complex.", kind="rejected"
            )
        if codes & _USAGE_CODES:
            return self._failure(
                "Linear usage limit reached. Try again later.", kind="usage_limited"
            )
        if codes & _REJECTED_CODES:
            return self._failure("Linear rejected the request.", kind="rejected")
        return self._failure("Linear rejected the request.", kind="rejected")

    def _failure(self, detail: str, *, kind: str, status: int | None = None) -> ToolExecutionError:
        error = ToolExecutionError(detail)
        report_server_error(
            "integration",
            f"linear_{self.operation}",
            error=error,
            kind=kind,
            status=status,
            diagnostic=detail,
        )
        return error

    def _invalid_response(self, *, status: int | None = None) -> ToolExecutionError:
        return self._failure(
            "Linear returned an invalid response.", kind="bad_response", status=status
        )

    def _safe_text(self, value: str, limit: int) -> str:
        if self._api_key:
            value = value.replace(self._api_key, "[redacted]")
        return value[:limit].encode("utf-8", errors="replace").decode("utf-8")

    def _text(self, value: object, limit: int) -> str | None:
        if not isinstance(value, str):
            return None
        return self._safe_text(value, limit)

    def _required(self, row: Mapping[str, Any], field: str, limit: int) -> str:
        value = self._text(row.get(field), limit)
        if value is None or not value.strip():
            raise self._invalid_response()
        return value

    def _url(self, value: object) -> str | None:
        if not isinstance(value, str):
            return None
        value = self._safe_text(value, _MAX_URL_CHARS)
        if not value.startswith(("https://", "http://")):
            return None
        return value

    def _connection(
        self, data: Mapping[str, Any], field: str
    ) -> tuple[Mapping[str, Any], list[Any], str | None]:
        connection = data.get(field)
        if not isinstance(connection, dict):
            raise self._invalid_response()
        nodes = connection.get("nodes")
        if not isinstance(nodes, list):
            raise self._invalid_response()
        page_info = connection.get("pageInfo")
        if not isinstance(page_info, dict):
            raise self._invalid_response()
        has_next = page_info.get("hasNextPage")
        if type(has_next) is not bool:
            raise self._invalid_response()
        next_cursor = None
        if has_next:
            cursor = page_info.get("endCursor")
            if (
                not isinstance(cursor, str)
                or not cursor
                or len(cursor) > _MAX_CURSOR_CHARS
                or (self._api_key and self._api_key in cursor)
            ):
                raise self._invalid_response()
            next_cursor = cursor
        return connection, nodes, next_cursor

    def _user(self, value: object) -> dict[str, Any] | None:
        if not isinstance(value, dict):
            return None
        identifier = self._text(value.get("id"), _MAX_ID_CHARS)
        if identifier is None:
            return None
        user: dict[str, Any] = {"id": identifier}
        name = self._text(value.get("name"), _MAX_NAME_CHARS)
        display_name = self._text(value.get("displayName"), _MAX_NAME_CHARS)
        if name is not None:
            user["name"] = name
        if display_name is not None:
            user["display_name"] = display_name
        return user

    def _label(self, value: object) -> dict[str, str] | None:
        if not isinstance(value, dict):
            return None
        identifier = self._text(value.get("id"), _MAX_ID_CHARS)
        if identifier is None:
            return None
        label = {"id": identifier}
        if (name := self._text(value.get("name"), _MAX_NAME_CHARS)) is not None:
            label["name"] = name
        return label

    def _labels(self, value: object) -> list[dict[str, str]]:
        if not isinstance(value, dict):
            return []
        nodes = value.get("nodes")
        if not isinstance(nodes, list):
            return []
        return [entry for item in nodes[:50] if (entry := self._label(item)) is not None]

    def _team(self, value: object) -> dict[str, Any] | None:
        if not isinstance(value, dict):
            return None
        identifier = self._text(value.get("id"), _MAX_ID_CHARS)
        if identifier is None:
            return None
        team: dict[str, Any] = {"id": identifier}
        for field in ("key", "name"):
            if (item := self._text(value.get(field), _MAX_NAME_CHARS)) is not None:
                team[field] = item
        return team

    def _state(self, value: object) -> dict[str, str] | None:
        if not isinstance(value, dict):
            return None
        identifier = self._text(value.get("id"), _MAX_ID_CHARS)
        if identifier is None:
            return None
        state = {"id": identifier}
        for field in ("name", "type"):
            if (item := self._text(value.get(field), _MAX_NAME_CHARS)) is not None:
                state[field] = item
        return state

    def _issue_summary(self, value: object) -> dict[str, Any]:
        if not isinstance(value, dict):
            raise self._invalid_response()
        issue: dict[str, Any] = {
            "id": self._required(value, "id", _MAX_ID_CHARS),
            "identifier": self._required(value, "identifier", _MAX_ID_CHARS),
            "title": self._required(value, "title", _MAX_TITLE_CHARS),
        }
        for field in ("priority", "priorityLabel", "createdAt", "updatedAt"):
            item = value.get(field)
            if isinstance(item, str):
                issue[field] = self._safe_text(item, _MAX_NAME_CHARS)
            elif type(item) is int:
                issue[field] = item
        if (state := self._state(value.get("state"))) is not None:
            issue["state"] = state
        if (team := self._team(value.get("team"))) is not None:
            issue["team"] = team
        if isinstance(project := value.get("project"), dict):
            project_id = self._text(project.get("id"), _MAX_ID_CHARS)
            if project_id is not None:
                project_value: dict[str, str] = {"id": project_id}
                if (name := self._text(project.get("name"), _MAX_NAME_CHARS)) is not None:
                    project_value["name"] = name
                issue["project"] = project_value
        if (assignee := self._user(value.get("assignee"))) is not None:
            issue["assignee"] = assignee
        if labels := self._labels(value.get("labels")):
            issue["labels"] = labels
        if (url := self._url(value.get("url"))) is not None:
            issue["url"] = url
        return issue

    def _project(self, value: object) -> dict[str, Any] | None:
        if not isinstance(value, dict):
            return None
        identifier = self._text(value.get("id"), _MAX_ID_CHARS)
        name = self._text(value.get("name"), _MAX_NAME_CHARS)
        if identifier is None or name is None:
            return None
        project: dict[str, Any] = {"id": identifier, "name": name}
        if (state := self._text(value.get("state"), _MAX_NAME_CHARS)) is not None:
            project["state"] = state
        if isinstance(progress := value.get("progress"), (int, float)) and not isinstance(
            progress, bool
        ):
            project["progress"] = progress
        if (target_date := self._text(value.get("targetDate"), _MAX_NAME_CHARS)) is not None:
            project["target_date"] = target_date
        if (lead := self._user(value.get("lead"))) is not None:
            project["lead"] = lead
        if (url := self._url(value.get("url"))) is not None:
            project["url"] = url
        return project

    def _comment(self, value: object) -> dict[str, Any] | None:
        if not isinstance(value, dict):
            return None
        identifier = self._text(value.get("id"), _MAX_ID_CHARS)
        body = self._text(value.get("body"), _MAX_TEXT_CHARS)
        if identifier is None or body is None:
            return None
        comment: dict[str, Any] = {"id": identifier, "body": body}
        for field in ("createdAt",):
            if (item := self._text(value.get(field), _MAX_NAME_CHARS)) is not None:
                comment[field] = item
        if (url := self._url(value.get("url"))) is not None:
            comment["url"] = url
        if (author := self._user(value.get("user"))) is not None:
            comment["author"] = author
        return comment

    @staticmethod
    def _result(call: ToolCall, payload: object) -> ToolResult:
        return ToolResult(call.id, json.dumps(payload, ensure_ascii=False, separators=(",", ":")))


class LinearListTeamsTool(LinearTool):
    operation = "list_teams"
    spec = ToolSpec(
        name="linear_list_teams",
        description="List Linear teams with their workflow states and labels.",
        parameters={
            "type": "object",
            "properties": {
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": _MAX_LIMIT,
                    "default": _DEFAULT_LIMIT,
                },
                "after": {"type": "string", "maxLength": _MAX_CURSOR_CHARS},
            },
            "additionalProperties": False,
        },
    )

    async def invoke(self, call: ToolCall) -> ToolResult:
        arguments = checked_arguments(call, "limit", "after")
        limit = _read_limit(arguments)
        after = _cursor(arguments)
        data = await self._query(self.operation, _TEAMS_QUERY, {"first": limit, "after": after})
        _, nodes, next_cursor = self._connection(data, "teams")
        teams = []
        for row in nodes[:limit]:
            if not isinstance(row, dict):
                continue
            identifier = self._text(row.get("id"), _MAX_ID_CHARS)
            name = self._text(row.get("name"), _MAX_NAME_CHARS)
            if identifier is None or name is None:
                continue
            team: dict[str, Any] = {"id": identifier, "name": name}
            if (key := self._text(row.get("key"), _MAX_NAME_CHARS)) is not None:
                team["key"] = key
            states_connection = row.get("states")
            states = []
            if isinstance(states_connection, dict) and isinstance(
                state_nodes := states_connection.get("nodes"), list
            ):
                states = [
                    state for item in state_nodes[:50] if (state := self._state(item)) is not None
                ]
            team["states"] = states
            labels_connection = row.get("labels")
            labels = []
            if isinstance(labels_connection, dict) and isinstance(
                label_nodes := labels_connection.get("nodes"), list
            ):
                labels = [
                    label for item in label_nodes[:50] if (label := self._label(item)) is not None
                ]
            team["labels"] = labels
            teams.append(team)
        payload: dict[str, Any] = {"teams": teams}
        if next_cursor is not None:
            payload["next_cursor"] = next_cursor
        return self._result(call, payload)


class LinearListUsersTool(LinearTool):
    operation = "list_users"
    spec = ToolSpec(
        name="linear_list_users",
        description="List Linear users with their IDs, names and display names.",
        parameters={
            "type": "object",
            "properties": {
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": _MAX_LIMIT,
                    "default": _DEFAULT_LIMIT,
                },
                "after": {"type": "string", "maxLength": _MAX_CURSOR_CHARS},
            },
            "additionalProperties": False,
        },
    )

    async def invoke(self, call: ToolCall) -> ToolResult:
        arguments = checked_arguments(call, "limit", "after")
        limit = _read_limit(arguments)
        after = _cursor(arguments)
        data = await self._query(self.operation, _USERS_QUERY, {"first": limit, "after": after})
        _, nodes, next_cursor = self._connection(data, "users")
        users = [user for item in nodes[:limit] if (user := self._user(item)) is not None]
        payload: dict[str, Any] = {"users": users}
        if next_cursor is not None:
            payload["next_cursor"] = next_cursor
        return self._result(call, payload)


class LinearListIssuesTool(LinearTool):
    operation = "list_issues"
    spec = ToolSpec(
        name="linear_list_issues",
        description="List Linear issues ordered by most recently updated with optional filters.",
        parameters={
            "type": "object",
            "properties": {
                "team_id": {"type": "string", "maxLength": _MAX_ID_CHARS},
                "project_id": {"type": "string", "maxLength": _MAX_ID_CHARS},
                "assignee_id": {"type": "string", "maxLength": _MAX_ID_CHARS},
                "state_id": {"type": "string", "maxLength": _MAX_ID_CHARS},
                "query": {"type": "string", "maxLength": _MAX_QUERY_CHARS},
                "include_archived": {"type": "boolean", "default": False},
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": _MAX_LIMIT,
                    "default": _DEFAULT_LIMIT,
                },
                "after": {"type": "string", "maxLength": _MAX_CURSOR_CHARS},
            },
            "additionalProperties": False,
        },
    )

    async def invoke(self, call: ToolCall) -> ToolResult:
        arguments = checked_arguments(
            call,
            "team_id",
            "project_id",
            "assignee_id",
            "state_id",
            "query",
            "include_archived",
            "limit",
            "after",
        )
        limit = _read_limit(arguments)
        after = _cursor(arguments)
        include_archived = _include_archived(arguments)
        query = arguments.get("query")
        if query is not None:
            query = _required_text(query, "query", _MAX_QUERY_CHARS).strip()
        filters: dict[str, Any] = {}
        for field, key in (
            ("team_id", "team"),
            ("project_id", "project"),
            ("assignee_id", "assignee"),
            ("state_id", "state"),
        ):
            value = _optional_uuid(arguments, field)
            if value is not None:
                filters[key] = {"id": {"eq": value}}
        if query is not None:
            filters["or"] = [
                {"title": {"containsIgnoreCase": query}},
                {"description": {"containsIgnoreCase": query}},
            ]
        data = await self._query(
            self.operation,
            _ISSUES_QUERY,
            {
                "first": limit,
                "after": after,
                "filter": filters or None,
                "includeArchived": include_archived,
            },
        )
        _, nodes, next_cursor = self._connection(data, "issues")
        issues = [self._issue_summary(item) for item in nodes[:limit]]
        payload: dict[str, Any] = {"issues": issues}
        if next_cursor is not None:
            payload["next_cursor"] = next_cursor
        return self._result(call, payload)


class LinearGetIssueTool(LinearTool):
    operation = "get_issue"
    spec = ToolSpec(
        name="linear_get_issue",
        description="Read one Linear issue and a bounded set of its comments.",
        parameters={
            "type": "object",
            "properties": {
                "issue": {"type": "string", "maxLength": _MAX_ID_CHARS},
                "comment_limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": _MAX_COMMENT_LIMIT,
                    "default": _DEFAULT_COMMENT_LIMIT,
                },
            },
            "required": ["issue"],
            "additionalProperties": False,
        },
    )

    async def invoke(self, call: ToolCall) -> ToolResult:
        arguments = checked_arguments(call, "issue", "comment_limit")
        issue_ref = _issue_ref(arguments.get("issue"), "issue")
        comment_limit = _comment_limit(arguments)
        data = await self._query(
            self.operation,
            _ISSUE_QUERY,
            {"id": issue_ref, "commentFirst": comment_limit},
        )
        issue_value = data.get("issue")
        if issue_value is None:
            raise self._failure("Linear issue was not found.", kind="not_found")
        issue = self._issue_summary(issue_value)
        description = self._text(issue_value.get("description"), _MAX_DESCRIPTION_CHARS)
        if description is not None:
            issue["description"] = description
        comments_connection = issue_value.get("comments")
        comments = []
        if isinstance(comments_connection, dict) and isinstance(
            nodes := comments_connection.get("nodes"), list
        ):
            comments = [
                comment
                for item in nodes[:comment_limit]
                if (comment := self._comment(item)) is not None
            ]
        issue["comments"] = comments
        return self._result(call, {"issue": issue})


class LinearListProjectsTool(LinearTool):
    operation = "list_projects"
    spec = ToolSpec(
        name="linear_list_projects",
        description="List Linear projects ordered by most recently updated.",
        parameters={
            "type": "object",
            "properties": {
                "include_archived": {"type": "boolean", "default": False},
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": _MAX_LIMIT,
                    "default": _DEFAULT_LIMIT,
                },
                "after": {"type": "string", "maxLength": _MAX_CURSOR_CHARS},
            },
            "additionalProperties": False,
        },
    )

    async def invoke(self, call: ToolCall) -> ToolResult:
        arguments = checked_arguments(call, "include_archived", "limit", "after")
        limit = _read_limit(arguments)
        after = _cursor(arguments)
        include_archived = _include_archived(arguments)
        data = await self._query(
            self.operation,
            _PROJECTS_QUERY,
            {"first": limit, "after": after, "includeArchived": include_archived},
        )
        _, nodes, next_cursor = self._connection(data, "projects")
        projects = [
            project for item in nodes[:limit] if (project := self._project(item)) is not None
        ]
        payload: dict[str, Any] = {"projects": projects}
        if next_cursor is not None:
            payload["next_cursor"] = next_cursor
        return self._result(call, payload)


class LinearCreateIssueTool(LinearTool):
    operation = "create_issue"
    spec = ToolSpec(
        name="linear_create_issue",
        description="Create a Linear issue in a team.",
        parameters={
            "type": "object",
            "properties": {
                "team_id": {"type": "string", "maxLength": _MAX_ID_CHARS},
                "title": {"type": "string", "minLength": 1, "maxLength": _MAX_TITLE_CHARS},
                "description": {"type": "string", "maxLength": _MAX_DESCRIPTION_CHARS},
                "assignee_id": {"type": "string", "maxLength": _MAX_ID_CHARS},
                "state_id": {"type": "string", "maxLength": _MAX_ID_CHARS},
                "project_id": {"type": "string", "maxLength": _MAX_ID_CHARS},
                "priority": {"type": "integer", "minimum": 0, "maximum": _MAX_PRIORITY},
                "label_ids": {
                    "type": "array",
                    "maxItems": _MAX_LABEL_IDS,
                    "items": {"type": "string", "maxLength": _MAX_ID_CHARS},
                },
                "parent_id": {"type": "string", "maxLength": _MAX_ID_CHARS},
            },
            "required": ["team_id", "title"],
            "additionalProperties": False,
        },
    )

    async def invoke(self, call: ToolCall) -> ToolResult:
        arguments = checked_arguments(
            call,
            "team_id",
            "title",
            "description",
            "assignee_id",
            "state_id",
            "project_id",
            "priority",
            "label_ids",
            "parent_id",
        )
        issue_input: dict[str, Any] = {
            "teamId": _uuid(arguments.get("team_id"), "team_id"),
            "title": _required_text(arguments.get("title"), "title", _MAX_TITLE_CHARS),
        }
        if "description" in arguments:
            issue_input["description"] = _optional_text(
                arguments["description"], "description", _MAX_DESCRIPTION_CHARS
            )
        for field, key in (
            ("assignee_id", "assigneeId"),
            ("state_id", "stateId"),
            ("project_id", "projectId"),
        ):
            if (value := _optional_uuid(arguments, field)) is not None:
                issue_input[key] = value
        if (priority := _optional_priority(arguments)) is not None:
            issue_input["priority"] = priority
        if (labels := _label_ids(arguments)) is not None:
            issue_input["labelIds"] = labels
        if "parent_id" in arguments:
            issue_input["parentId"] = _issue_ref(arguments["parent_id"], "parent_id")
        data = await self._query(self.operation, _CREATE_ISSUE_MUTATION, {"input": issue_input})
        issue = self._mutation_issue(data, "issueCreate")
        return self._result(call, {"issue": issue})

    def _mutation_issue(self, data: Mapping[str, Any], field: str) -> dict[str, Any]:
        mutation = data.get(field)
        if not isinstance(mutation, dict):
            raise self._invalid_response()
        if mutation.get("success") is not True:
            raise self._failure("Linear rejected the issue change.", kind="rejected")
        return self._issue_summary(mutation.get("issue"))


class LinearUpdateIssueTool(LinearTool):
    operation = "update_issue"
    spec = ToolSpec(
        name="linear_update_issue",
        description=(
            "Update a Linear issue's title, description, assignee, state, project or priority."
        ),
        parameters={
            "type": "object",
            "properties": {
                "issue": {"type": "string", "maxLength": _MAX_ID_CHARS},
                "title": {"type": "string", "minLength": 1, "maxLength": _MAX_TITLE_CHARS},
                "description": {"type": "string", "maxLength": _MAX_DESCRIPTION_CHARS},
                "assignee_id": {"type": ["string", "null"], "maxLength": _MAX_ID_CHARS},
                "state_id": {"type": "string", "maxLength": _MAX_ID_CHARS},
                "project_id": {"type": "string", "maxLength": _MAX_ID_CHARS},
                "priority": {"type": "integer", "minimum": 0, "maximum": _MAX_PRIORITY},
                "label_ids": {
                    "type": "array",
                    "maxItems": _MAX_LABEL_IDS,
                    "items": {"type": "string", "maxLength": _MAX_ID_CHARS},
                },
            },
            "required": ["issue"],
            "additionalProperties": False,
        },
    )

    async def invoke(self, call: ToolCall) -> ToolResult:
        allowed = (
            "issue",
            "title",
            "description",
            "assignee_id",
            "state_id",
            "project_id",
            "priority",
            "label_ids",
        )
        arguments = checked_arguments(call, *allowed)
        issue_ref = _issue_ref(arguments.get("issue"), "issue")
        issue_input: dict[str, Any] = {}
        if "title" in arguments:
            issue_input["title"] = _required_text(arguments["title"], "title", _MAX_TITLE_CHARS)
        if "description" in arguments:
            issue_input["description"] = _optional_text(
                arguments["description"], "description", _MAX_DESCRIPTION_CHARS
            )
        if "assignee_id" in arguments:
            assignee = arguments["assignee_id"]
            issue_input["assigneeId"] = None if assignee is None else _uuid(assignee, "assignee_id")
        for field, key in (("state_id", "stateId"), ("project_id", "projectId")):
            if (value := _optional_uuid(arguments, field)) is not None:
                issue_input[key] = value
        if (priority := _optional_priority(arguments)) is not None:
            issue_input["priority"] = priority
        if (labels := _label_ids(arguments)) is not None:
            issue_input["labelIds"] = labels
        if not issue_input:
            raise ToolArgumentError("linear_update_issue requires at least one changed field")
        data = await self._query(
            self.operation, _UPDATE_ISSUE_MUTATION, {"id": issue_ref, "input": issue_input}
        )
        issue = self._mutation_issue(data, "issueUpdate")
        return self._result(call, {"issue": issue})

    def _mutation_issue(self, data: Mapping[str, Any], field: str) -> dict[str, Any]:
        mutation = data.get(field)
        if not isinstance(mutation, dict):
            raise self._invalid_response()
        if mutation.get("success") is not True:
            raise self._failure("Linear rejected the issue change.", kind="rejected")
        return self._issue_summary(mutation.get("issue"))


class LinearAddCommentTool(LinearTool):
    operation = "add_comment"
    spec = ToolSpec(
        name="linear_add_comment",
        description="Add a Markdown comment to a Linear issue.",
        parameters={
            "type": "object",
            "properties": {
                "issue": {"type": "string", "maxLength": _MAX_ID_CHARS},
                "body": {"type": "string", "minLength": 1, "maxLength": _MAX_COMMENT_BODY_CHARS},
                "parent_comment_id": {"type": "string", "maxLength": _MAX_ID_CHARS},
            },
            "required": ["issue", "body"],
            "additionalProperties": False,
        },
    )

    async def invoke(self, call: ToolCall) -> ToolResult:
        arguments = checked_arguments(call, "issue", "body", "parent_comment_id")
        comment_input: dict[str, Any] = {
            "issueId": _issue_ref(arguments.get("issue"), "issue"),
            "body": _required_text(arguments.get("body"), "body", _MAX_COMMENT_BODY_CHARS),
        }
        if "parent_comment_id" in arguments:
            comment_input["parentId"] = _uuid(arguments["parent_comment_id"], "parent_comment_id")
        data = await self._query(self.operation, _ADD_COMMENT_MUTATION, {"input": comment_input})
        mutation = data.get("commentCreate")
        if not isinstance(mutation, dict):
            raise self._invalid_response()
        if mutation.get("success") is not True:
            raise self._failure("Linear rejected the comment.", kind="rejected")
        comment_value = mutation.get("comment")
        if not isinstance(comment_value, dict):
            raise self._invalid_response()
        identifier = self._text(comment_value.get("id"), _MAX_ID_CHARS)
        if identifier is None:
            raise self._invalid_response()
        comment: dict[str, Any] = {"id": identifier}
        if (url := self._url(comment_value.get("url"))) is not None:
            comment["url"] = url
        if (created := self._text(comment_value.get("createdAt"), _MAX_NAME_CHARS)) is not None:
            comment["created_at"] = created
        return self._result(call, {"comment": comment})
