"""Black-box checks for the optional memory capability.

Run against an isolated server. Test writes are soft-deleted during cleanup.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from datetime import datetime
from functools import cache
from itertools import islice
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from conftest import auth_headers
from jsonschema import Draft202012Validator

SCHEMAS = Path(__file__).resolve().parents[2] / "schemas"
ENTRIES = "/memory/entries"
SEARCH = "/memory/search"
STATS = "/memory/stats"


@cache
def validator(schema: str) -> Draft202012Validator:
    return Draft202012Validator(
        json.loads((SCHEMAS / f"{schema}.json").read_text()),
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )


def assert_json(response: httpx.Response, status: int, schema: str) -> dict:
    assert response.status_code == status, response.text
    expected_type = "application/problem+json" if schema == "problem" else "application/json"
    assert response.headers["content-type"].split(";")[0] == expected_type
    body = response.json()
    validator(schema).validate(body)
    return body


def assert_problem(response: httpx.Response, status: int, code: str) -> None:
    body = assert_json(response, status, "problem")
    assert (body["status"], body["code"]) == (status, code)


def assert_deleted(response: httpx.Response) -> None:
    assert response.status_code == 204, response.text
    assert not response.content


@pytest.fixture
def memory_api(base_url: str) -> Iterator[httpx.Client]:
    with httpx.Client(base_url=base_url, headers=auth_headers(), timeout=10) as client:
        info = assert_json(client.get("/info"), 200, "info")
        if "memory" not in info["capabilities"]:
            pytest.skip("implementation does not advertise memory")
        yield client


@pytest.fixture
def create_memory(memory_api: httpx.Client) -> Iterator[Callable[..., dict]]:
    created_ids: list[str] = []

    def create(text: str, **fields: object) -> dict:
        entry = assert_json(
            memory_api.post(ENTRIES, json={"text": text, **fields}), 201, "memory_entry"
        )
        created_ids.append(entry["id"])
        assert entry["text"] == text
        assert entry["source"] == {"agent_id": None, "session_id": None}
        assert entry["deleted_at"] is None
        return entry

    yield create
    for entry_id in created_ids:
        assert_deleted(memory_api.delete(f"{ENTRIES}/{entry_id}"))


def list_entries(client: httpx.Client, **params: str | int) -> Iterator[dict]:
    seen_cursors: set[str] = set()
    seen_ids: set[str] = set()
    while True:
        page = assert_json(client.get(ENTRIES, params=params), 200, "memory_entry_page")
        items = page["items"]
        limit = int(params["limit"])
        assert len(items) <= limit
        for entry in items:
            assert entry["id"] not in seen_ids
            seen_ids.add(entry["id"])
            yield entry
        cursor = page.get("cursor")
        if cursor is None:
            return
        assert len(items) == limit and cursor not in seen_cursors
        seen_cursors.add(cursor)
        params["cursor"] = cursor


def search(client: httpx.Client, query: str, **params: str | int) -> list[dict]:
    return assert_json(
        client.get(SEARCH, params={"q": query, **params}), 200, "memory_search_results"
    )["items"]


def test_memory_entry_lifecycle(
    memory_api: httpx.Client, create_memory: Callable[..., dict]
) -> None:
    original_text, updated_text = uuid4().hex, uuid4().hex
    entry = create_memory(original_text)
    assert entry["scope"]["kind"] == "system"
    assert entry["scope"].get("binding_id") is None
    assert entry["metadata"] == {}
    assert entry["created_at"] == entry["updated_at"]
    entry_id = entry["id"]
    path = f"{ENTRIES}/{entry_id}"
    assert assert_json(memory_api.get(path), 200, "memory_entry") == entry

    project_id = uuid4().hex
    context = {"project_id": project_id}
    scope = {"kind": "project", "binding_id": project_id}
    moved = assert_json(
        memory_api.patch(
            path, json={"text": updated_text, "scope": scope, "metadata": {"old": [1, 2]}}
        ),
        200,
        "memory_entry",
    )
    assert moved["text"] == updated_text
    assert moved["metadata"] == {"old": [1, 2]}
    assert moved["scope"] == scope
    assert search(memory_api, original_text, mode="all") == []
    assert search(memory_api, updated_text, **context) == [moved]
    assert_problem(memory_api.get(path), 404, "memory_not_found")
    assert assert_json(memory_api.get(path, params=context), 200, "memory_entry") == moved
    assert assert_json(memory_api.get(path, params={"mode": "all"}), 200, "memory_entry") == moved

    updated = assert_json(
        memory_api.patch(path, json={"metadata": {"new": True}}), 200, "memory_entry"
    )
    assert updated["metadata"] == {"new": True}
    for field in ("id", "created_at", "source"):
        assert updated[field] == moved[field] == entry[field]
    assert updated["scope"] == scope
    assert updated["text"] == updated_text
    assert (
        datetime.fromisoformat(updated["updated_at"])
        >= datetime.fromisoformat(moved["updated_at"])
        >= datetime.fromisoformat(entry["updated_at"])
    )

    assert_deleted(memory_api.delete(path))
    assert_problem(memory_api.get(path, params=context), 404, "memory_not_found")
    assert search(memory_api, updated_text, **context) == []
    assert entry_id not in {item["id"] for item in list_entries(memory_api, limit=200, **context)}
    include_deleted = {"include_deleted": "true", **context}
    deleted = assert_json(memory_api.get(path, params=include_deleted), 200, "memory_entry")
    assert deleted == {**updated, "deleted_at": deleted["deleted_at"]}
    assert datetime.fromisoformat(deleted["deleted_at"]) >= datetime.fromisoformat(
        updated["updated_at"]
    )
    assert search(memory_api, updated_text, **include_deleted) == [deleted]
    assert deleted in list_entries(memory_api, limit=200, **include_deleted)
    assert_problem(
        memory_api.get(path, params={"include_deleted": "true"}), 404, "memory_not_found"
    )
    assert_problem(memory_api.patch(path, json={"text": updated_text}), 404, "memory_not_found")
    assert_deleted(memory_api.delete(path))
    assert assert_json(memory_api.get(path, params=include_deleted), 200, "memory_entry") == deleted


def test_contextual_list_and_search(
    memory_api: httpx.Client, create_memory: Callable[..., dict]
) -> None:
    term = uuid4().hex
    kinds = ("project", "workspace", "agent", "user")
    bindings = {kind: uuid4().hex for kind in kinds}
    context = {f"{kind}_id": binding_id for kind, binding_id in bindings.items()}
    system = create_memory(term)
    entries = {
        kind: create_memory(term, scope={"kind": kind, "binding_id": binding_id})
        for kind, binding_id in bindings.items()
    }
    unrelated = create_memory(term, scope={"kind": "project", "binding_id": uuid4().hex})
    relevant_ids = {system["id"], *(entry["id"] for entry in entries.values())}
    assert search(memory_api, term) == [system]
    assert {item["id"] for item in search(memory_api, term, limit=5, **context)} == relevant_ids
    independent_context = {"agent_id": bindings["agent"], "user_id": bindings["user"]}
    assert {item["id"] for item in search(memory_api, term, **independent_context)} == {
        system["id"],
        entries["agent"]["id"],
        entries["user"]["id"],
    }

    relevant = list(list_entries(memory_api, limit=2, **context))
    assert relevant_ids <= {item["id"] for item in relevant}
    assert all(
        item["scope"]["kind"] == "system"
        or item["scope"]["binding_id"] == bindings[item["scope"]["kind"]]
        for item in relevant
    )
    times = [datetime.fromisoformat(item["updated_at"]) for item in relevant]
    assert times == sorted(times, reverse=True)

    widened = {"mode": "all", **context}
    priority_ids = {entries[kind]["id"] for kind in kinds[1:]}
    ranked_page = list(islice(list_entries(memory_api, limit=2, **widened), 5))
    assert ranked_page[0] == entries["project"]
    assert {item["id"] for item in ranked_page[1:4]} == priority_ids
    last_scope = ranked_page[4]["scope"]
    last_kind = last_scope["kind"]
    assert last_kind == "system" or last_scope["binding_id"] != bindings[last_kind]
    ranked_search = search(memory_api, term, limit=6, **widened)
    assert ranked_search[0] == entries["project"]
    assert {item["id"] for item in ranked_search[1:4]} == priority_ids
    assert {item["id"] for item in ranked_search[4:]} == {system["id"], unrelated["id"]}
    assert search(memory_api, term, limit=1, **widened) == [entries["project"]]
    assert search(memory_api, f'("{term}")', limit=1, **widened) == [entries["project"]]
    for query in ("", '"?!"', uuid4().hex):
        assert search(memory_api, query, mode="all") == []


def test_search_filters_before_limit(
    memory_api: httpx.Client, create_memory: Callable[..., dict]
) -> None:
    term = uuid4().hex
    entries = [
        create_memory(term, scope={"kind": "project", "binding_id": uuid4().hex}) for _ in range(2)
    ]
    ranked = search(memory_api, term, mode="all", limit=2)
    assert {entry["id"] for entry in ranked} == {entry["id"] for entry in entries}
    first, second = ranked
    project_id = second["scope"]["binding_id"]
    assert search(memory_api, term, project_id=project_id, limit=1) == [second]
    assert_deleted(memory_api.delete(f"{ENTRIES}/{first['id']}"))
    assert search(memory_api, term, mode="all", limit=1) == [second]
    assert (
        search(memory_api, term, mode="all", limit=1, include_deleted="true")[0]["id"]
        == (first["id"])
    )


def test_memory_validation_and_unknown_ids(
    memory_api: httpx.Client, create_memory: Callable[..., dict]
) -> None:
    text = uuid4().hex
    for payload in (
        {},
        {"text": 123},
        {"text": text, "scope": None},
        {"text": text, "scope": {"kind": "unknown"}},
        {"text": text, "scope": {"kind": "project"}},
        {"text": text, "scope": {"kind": "user", "binding_id": ""}},
        {"text": text, "scope": {"kind": "system", "binding_id": "unexpected"}},
        {"text": text, "scope": {"kind": "system", "extra": True}},
        {"text": text, "metadata": []},
        {"text": text, "source": {"agent_id": "client-agent", "session_id": None}},
        {"text": text, "extra": True},
    ):
        assert_problem(memory_api.post(ENTRIES, json=payload), 400, "validation_error")
    assert search(memory_api, text, mode="all", include_deleted="true") == []

    entry = create_memory(text)
    path = f"{ENTRIES}/{entry['id']}"
    for payload in ({}, {"metadata": None}, {"scope": None}, {"text": None}, {"id": "other"}):
        assert_problem(memory_api.patch(path, json=payload), 400, "validation_error")
    for target, params in (
        (path, {"agent_id": "invalid/selector"}),
        (ENTRIES, {"cursor": ""}),
        (ENTRIES, {"cursor": "!"}),
        (ENTRIES, {"mode": "unknown"}),
        (ENTRIES, {"include_deleted": "maybe"}),
        (ENTRIES, {"limit": 0}),
        (SEARCH, {"q": text, "limit": 201}),
        (SEARCH, {}),
    ):
        assert_problem(memory_api.get(target, params=params), 400, "validation_error")
    assert assert_json(memory_api.get(path), 200, "memory_entry") == entry

    missing = f"{ENTRIES}/{uuid4().hex}"
    assert_problem(memory_api.get(missing), 404, "memory_not_found")
    assert_problem(memory_api.patch(missing, json={"text": text}), 404, "memory_not_found")
    assert_problem(memory_api.delete(missing), 404, "memory_not_found")


def stats(client: httpx.Client) -> dict:
    result = assert_json(client.get(STATS), 200, "memory_stats")
    assert result["total_entries"] == sum(result["by_scope"].values())
    assert result["deleted_entries"] <= result["total_entries"]
    assert result["by_scope"]["project"] == sum(result["by_project"].values())
    assert (result["last_write_at"] is None) == (result["total_entries"] == 0)
    return result


def test_memory_statistics(memory_api: httpx.Client, create_memory: Callable[..., dict]) -> None:
    before = stats(memory_api)
    project_id = uuid4().hex
    entry = create_memory(uuid4().hex, scope={"kind": "project", "binding_id": project_id})
    path = f"{ENTRIES}/{entry['id']}"
    live = stats(memory_api)
    assert live["total_entries"] == before["total_entries"] + 1
    assert live["deleted_entries"] == before["deleted_entries"]
    assert live["by_scope"] == {**before["by_scope"], "project": before["by_scope"]["project"] + 1}
    assert live["by_project"] == {**before["by_project"], project_id: 1}
    assert datetime.fromisoformat(live["last_write_at"]) == datetime.fromisoformat(
        entry["created_at"]
    )

    updated = assert_json(
        memory_api.patch(path, json={"metadata": {"checked": True}}), 200, "memory_entry"
    )
    assert datetime.fromisoformat(stats(memory_api)["last_write_at"]) == datetime.fromisoformat(
        updated["updated_at"]
    )

    assert_deleted(memory_api.delete(path))
    deleted = assert_json(
        memory_api.get(path, params={"project_id": project_id, "include_deleted": "true"}),
        200,
        "memory_entry",
    )
    after = stats(memory_api)
    for key in ("total_entries", "by_scope", "by_project"):
        assert after[key] == live[key]
    assert after["deleted_entries"] == live["deleted_entries"] + 1
    assert datetime.fromisoformat(after["last_write_at"]) == datetime.fromisoformat(
        deleted["deleted_at"]
    )
    assert_deleted(memory_api.delete(path))
    assert stats(memory_api)["last_write_at"] == after["last_write_at"]


@pytest.mark.parametrize(
    ("method", "path"),
    [
        pytest.param("POST", ENTRIES, id="createMemoryEntry"),
        pytest.param("GET", ENTRIES, id="listMemoryEntries"),
        pytest.param("GET", f"{ENTRIES}/unknown", id="getMemoryEntry"),
        pytest.param("PATCH", f"{ENTRIES}/unknown", id="updateMemoryEntry"),
        pytest.param("DELETE", f"{ENTRIES}/unknown", id="deleteMemoryEntry"),
        pytest.param("GET", SEARCH, id="searchMemoryEntries"),
        pytest.param("GET", STATS, id="getMemoryStats"),
    ],
)
def test_memory_routes_require_bearer_when_configured(
    memory_api: httpx.Client, base_url: str, method: str, path: str
) -> None:
    if not auth_headers():
        pytest.skip("set CONFORMANCE_TOKEN to exercise bearer protection")
    with httpx.Client(base_url=base_url, timeout=10) as client:
        response = client.request(method, path)
        assert_problem(response, 401, "unauthorized")
        assert response.headers["www-authenticate"].lower().startswith("bearer")
