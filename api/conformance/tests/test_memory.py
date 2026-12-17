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
SOURCE_FIELDS = {
    "agent_id",
    "session_id",
    "workspace_id",
    "project_id",
    "user_id",
    "turn_id",
    "backend_id",
    "model",
    "method",
}
HISTORICAL_MEMORY_TEXT = "conformance historical memory provenance marker"
HISTORICAL_SOURCE = {
    "agent_id": "legacy-agent",
    "session_id": "legacy-session",
    "workspace_id": "legacy-workspace",
    "project_id": "legacy-project",
    "user_id": "legacy-user",
}


def assert_source(source: dict, **expected: str | None) -> None:
    assert set(source) == SOURCE_FIELDS
    assert source == {field: expected.get(field) for field in SOURCE_FIELDS}


def listed_entry(client: httpx.Client, entry_id: str, **params: str | int) -> dict:
    for entry in list_entries(client, limit=100, **params):
        if entry["id"] == entry_id:
            return entry
    raise AssertionError(f"memory entry {entry_id} was not listed")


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
        if "memory-write-v2" in info["capabilities"]:
            assert "memory" in info["capabilities"]
        if "memory" not in info["capabilities"]:
            pytest.skip("implementation does not advertise memory")
        yield client


@pytest.fixture
def legacy_memory_api(memory_api: httpx.Client) -> httpx.Client:
    info = assert_json(memory_api.get("/info"), 200, "info")
    if "memory-write-v2" in info["capabilities"]:
        pytest.skip("legacy Memory writes are retired")
    return memory_api


@pytest.fixture
def create_memory(legacy_memory_api: httpx.Client) -> Iterator[Callable[..., dict]]:
    memory_api = legacy_memory_api
    created_ids: list[str] = []

    def create(text: str, **fields: object) -> dict:
        entry = assert_json(
            memory_api.post(ENTRIES, json={"text": text, **fields}), 201, "memory_entry"
        )
        created_ids.append(entry["id"])
        assert entry["text"] == text
        assert all(value is None for value in entry["source"].values())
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


@pytest.fixture
def exact_scope_api(memory_api: httpx.Client) -> httpx.Client:
    info = assert_json(memory_api.get("/info"), 200, "info")
    if "memory-scope-filter" not in info["capabilities"]:
        pytest.skip("implementation does not advertise memory-scope-filter")
    return memory_api


@pytest.mark.parametrize("kind", ["workspace", "project", "agent", "user"])
def test_exact_scope_list_and_search(
    exact_scope_api: httpx.Client, create_memory: Callable[..., dict], kind: str
) -> None:
    term = uuid4().hex
    other_kind = "agent" if kind == "project" else "project"
    entries_by_binding = {}
    for _ in range(3):
        binding = uuid4().hex
        scope = {"kind": kind, "binding_id": binding}
        entries_by_binding[binding] = [create_memory(term, scope=scope) for _ in range(2)]
        create_memory(term, scope={"kind": other_kind, "binding_id": binding})
    create_memory(term)

    # Select a binding outside the first unfiltered page and search result
    # without assuming any particular full-text rank or timestamp precision.
    unfiltered = (
        next(list_entries(exact_scope_api, mode="all", limit=1)),
        search(exact_scope_api, term, mode="all", limit=1)[0],
    )
    first_bindings = {entry["scope"]["binding_id"] for entry in unfiltered}
    binding = next(binding for binding in entries_by_binding if binding not in first_bindings)
    matches = entries_by_binding[binding]
    params = {"mode": "all", "scope_kind": kind, "scope_id": binding}
    expected = sorted(matches, key=lambda item: item["id"])
    expected.sort(key=lambda item: datetime.fromisoformat(item["updated_at"]), reverse=True)
    assert list(list_entries(exact_scope_api, limit=1, **params)) == expected
    match_ids = {entry["id"] for entry in matches}
    first = search(exact_scope_api, term, limit=1, **params)
    assert len(first) == 1 and first[0]["id"] in match_ids
    assert {entry["id"] for entry in search(exact_scope_api, term, **params)} == match_ids

    deleted = first[0]
    live = next(entry for entry in matches if entry["id"] != deleted["id"])
    assert_deleted(exact_scope_api.delete(f"{ENTRIES}/{deleted['id']}"))
    assert list(list_entries(exact_scope_api, limit=1, **params)) == [live]
    assert search(exact_scope_api, term, limit=1, **params) == [live]
    for items in (
        list_entries(exact_scope_api, limit=1, include_deleted="true", **params),
        search(exact_scope_api, term, include_deleted="true", **params),
    ):
        assert {item["id"]: bool(item["deleted_at"]) for item in items} == {
            live["id"]: False,
            deleted["id"]: True,
        }


@pytest.mark.parametrize("path", [ENTRIES, SEARCH])
def test_exact_scope_rejects_invalid_combinations(exact_scope_api: httpx.Client, path: str) -> None:
    pair = {"scope_kind": "project", "scope_id": "binding"}
    for params in (
        {"mode": "all", "scope_kind": "project"},
        {"mode": "all", "scope_id": "binding"},
        {"mode": "all", **pair, "scope_kind": "system"},
        {"mode": "all", **pair, "scope_id": "bad id"},
        pair,
        {**pair, "mode": "relevant"},
        *(
            {"mode": "all", **pair, f"{kind}_id": "binding"}
            for kind in ("workspace", "project", "agent", "user")
        ),
    ):
        query = {"q": "entry", **params} if path == SEARCH else params
        assert_problem(exact_scope_api.get(path, params=query), 400, "validation_error")


@pytest.mark.parametrize("path", [ENTRIES, SEARCH])
def test_exact_scope_requires_bearer_when_configured(
    exact_scope_api: httpx.Client, base_url: str, path: str
) -> None:
    if not auth_headers():
        pytest.skip("set CONFORMANCE_TOKEN to exercise bearer protection")
    params = {"mode": "all", "scope_kind": "project", "scope_id": "binding"}
    if path == SEARCH:
        params["q"] = "entry"
    with httpx.Client(base_url=base_url, timeout=10) as client:
        response = client.get(path, params=params)
        assert_problem(response, 401, "unauthorized")
        assert response.headers["www-authenticate"].lower().startswith("bearer")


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


@pytest.fixture
def memory_v2(memory_api: httpx.Client) -> Iterator[httpx.Client]:
    info = assert_json(memory_api.get("/info"), 200, "info")
    if "memory-write-v2" not in info["capabilities"]:
        pytest.skip("implementation does not advertise memory-write-v2")
    base = memory_api.base_url
    assert base.path.rstrip("/").endswith("/v1")
    url = base.copy_with(path=base.path.rstrip("/")[:-1] + "2")
    with httpx.Client(base_url=url, headers=auth_headers(), timeout=10) as client:
        yield client


def test_memory_v2_lifecycle(memory_api: httpx.Client, memory_v2: httpx.Client) -> None:
    original, edited = uuid4().hex, uuid4().hex
    entry = assert_json(memory_v2.post(ENTRIES, json={"text": original}), 201, "memory_entry")
    path = f"{ENTRIES}/{entry['id']}"
    try:
        assert entry["scope"]["kind"] == "system"
        assert all(
            entry["source"].get(key) is None for key in ("agent_id", "session_id", "project_id")
        )
        assert entry["source"]["method"] == "api"
        assert all(entry["source"][key] is None for key in ("turn_id", "backend_id", "model"))
        assert entry["metadata"] == {}
        assert entry["created_at"] == entry["updated_at"]
        before = stats(memory_api)
        duplicate = memory_v2.post(ENTRIES, json={"text": original, "metadata": {"ignored": True}})
        assert assert_json(duplicate, 200, "memory_entry") == entry
        assert stats(memory_api) == before
        for field, value in (
            ("scope", {"kind": "system"}),
            ("source", {"user_id": "spoofed"}),
            ("session_id", "spoofed"),
            ("created_at", entry["created_at"]),
        ):
            assert_problem(
                memory_v2.post(ENTRIES, json={"text": edited, field: value}),
                400,
                "validation_error",
            )
            assert_problem(memory_v2.patch(path, json={field: value}), 400, "validation_error")
        assert_problem(
            memory_api.post(ENTRIES, json={"text": edited}), 410, "memory_write_version_retired"
        )
        assert_problem(
            memory_api.patch(path, json={"text": edited}), 410, "memory_write_version_retired"
        )
        assert search(memory_api, edited, mode="all", include_deleted="true") == []
        assert assert_json(memory_api.get(path), 200, "memory_entry") == entry
        updated = assert_json(
            memory_v2.patch(path, json={"text": edited, "metadata": {"checked": True}}),
            200,
            "memory_entry",
        )
        for key in ("id", "scope", "source", "created_at"):
            assert updated[key] == entry[key]
        assert updated["metadata"] == {"checked": True}
        assert search(memory_api, original) == []
        assert search(memory_api, edited) == [updated]
        assert_deleted(memory_api.delete(path))
        assert_problem(memory_api.get(path), 404, "memory_not_found")
        assert_problem(memory_v2.patch(path, json={"text": edited}), 404, "memory_not_found")
        retained = assert_json(
            memory_api.get(path, params={"include_deleted": "true"}), 200, "memory_entry"
        )
        assert retained["deleted_at"]
        replacement = assert_json(
            memory_v2.post(ENTRIES, json={"text": edited}), 201, "memory_entry"
        )
        try:
            assert replacement["id"] != entry["id"]
        finally:
            assert_deleted(memory_api.delete(f"{ENTRIES}/{replacement['id']}"))
    finally:
        assert_deleted(memory_api.delete(path))


def test_memory_v2_rejects_unknown_session(
    memory_api: httpx.Client, memory_v2: httpx.Client
) -> None:
    text = uuid4().hex
    assert_problem(
        memory_v2.post(f"/sessions/{uuid4().hex}{ENTRIES}", json={"text": text}),
        404,
        "session_not_found",
    )
    assert search(memory_api, text, mode="all", include_deleted="true") == []


def test_memory_v2_stored_source_is_projected_through_reads(
    memory_api: httpx.Client, memory_v2: httpx.Client
) -> None:
    info = assert_json(memory_api.get("/info"), 200, "info")
    viewer_response = memory_api.get("/me")
    assert viewer_response.status_code == 200, viewer_response.text
    viewer = viewer_response.json()
    term = uuid4().hex
    entry = assert_json(memory_v2.post(ENTRIES, json={"text": term}), 201, "memory_entry")
    path = f"{ENTRIES}/{entry['id']}"
    try:
        expected = {
            "workspace_id": info.get("active_workspace_id"),
            "user_id": viewer["id"],
            "method": "api",
        }
        assert_source(entry["source"], **expected)
        listed = listed_entry(memory_api, entry["id"], mode="all")
        assert_source(listed["source"], **expected)
        assert listed == entry
        matches = search(memory_api, term, mode="all")
        match = next(item for item in matches if item["id"] == entry["id"])
        assert_source(match["source"], **expected)
        assert match == entry
        fetched = assert_json(memory_api.get(path, params={"mode": "all"}), 200, "memory_entry")
        assert_source(fetched["source"], **expected)
        assert fetched == entry
    finally:
        assert_deleted(memory_api.delete(path))


def test_memory_historical_source_is_projected_through_reads(memory_api: httpx.Client) -> None:
    # The Memory conformance profile seeds an entry in the older store shape.
    matches = [
        entry
        for entry in search(memory_api, HISTORICAL_MEMORY_TEXT, mode="all", limit=200)
        if entry["text"] == HISTORICAL_MEMORY_TEXT
    ]
    if not matches:
        pytest.skip("requires a historical memory fixture")
    entry = matches[0]
    assert_source(entry["source"], **HISTORICAL_SOURCE)
    listed = listed_entry(memory_api, entry["id"], mode="all")
    assert_source(listed["source"], **HISTORICAL_SOURCE)
    assert listed == entry
    fetched = assert_json(
        memory_api.get(f"{ENTRIES}/{entry['id']}", params={"mode": "all"}),
        200,
        "memory_entry",
    )
    assert_source(fetched["source"], **HISTORICAL_SOURCE)
    assert fetched == entry


@pytest.mark.parametrize("in_session", [False, True], ids=["system", "session"])
def test_memory_v2_redacts_text(
    memory_api: httpx.Client, memory_v2: httpx.Client, in_session: bool
) -> None:
    header = "Memory-Redacted-Kinds"
    term, secret, duplicate_secret, updated_secret, url_secret = (uuid4().hex for _ in range(5))
    session_path = ""
    if in_session:
        backends = memory_api.get("/backends")
        assert backends.status_code == 200
        session = assert_json(
            memory_api.post("/sessions", json={"backend_id": backends.json()["backends"][0]["id"]}),
            201,
            "session",
        )
        session_path = f"/sessions/{session['id']}"
    entry_path = None
    try:
        collection = f"{session_path}{ENTRIES}"
        created = memory_v2.post(collection, json={"text": f"{term} password={secret}"})
        entry = assert_json(created, 201, "memory_entry")
        entry_path = f"{ENTRIES}/{entry['id']}"
        assert entry["text"] == f"{term} password=[REDACTED:password]"
        assert secret not in created.text and secret not in str(created.headers)
        assert created.headers[header] == "password"

        duplicate = memory_v2.post(collection, json={"text": f"{term} password={duplicate_secret}"})
        assert assert_json(duplicate, 200, "memory_entry") == entry
        assert duplicate.headers[header] == "password"
        assert duplicate_secret not in duplicate.text and duplicate_secret not in str(
            duplicate.headers
        )

        replay = memory_v2.post(collection, json={"text": entry["text"]})
        assert assert_json(replay, 200, "memory_entry") == entry
        assert header not in replay.headers

        patch = memory_v2.patch(
            entry_path,
            json={
                "text": f"{term} https://demo:{url_secret}@example.invalid "
                f"password={updated_secret}"
            },
        )
        updated = assert_json(patch, 200, "memory_entry")
        assert [kind.strip() for kind in patch.headers[header].split(",")] == [
            "password",
            "url-credential",
        ]
        assert updated["text"] == (
            f"{term} https://demo:[REDACTED:url-credential]@example.invalid "
            "password=[REDACTED:password]"
        )
        for value in (updated_secret, url_secret):
            assert value not in patch.text and value not in str(patch.headers)

        metadata_patch = memory_v2.patch(entry_path, json={"metadata": {"checked": True}})
        final = assert_json(metadata_patch, 200, "memory_entry")
        assert final["text"] == updated["text"]
        assert final["metadata"] == {"checked": True}
        assert header not in metadata_patch.headers
        read = memory_api.get(entry_path)
        assert assert_json(read, 200, "memory_entry") == final
        assert header not in read.headers
        assert search(memory_api, term) == [final]
        for value in (secret, duplicate_secret, updated_secret, url_secret):
            assert search(memory_api, value, mode="all") == []
    finally:
        if entry_path:
            assert_deleted(memory_api.delete(entry_path))
        if session_path:
            assert_deleted(memory_api.delete(session_path))


def test_memory_v2_session_entries_are_scoped(
    memory_api: httpx.Client, memory_v2: httpx.Client
) -> None:
    info = assert_json(memory_api.get("/info"), 200, "info")
    if "projects" not in info["capabilities"]:
        pytest.skip("implementation does not advertise projects")
    workspace = info["active_workspace_id"]
    projects = f"/workspaces/{workspace}/projects"
    backend = memory_api.get("/backends")
    assert backend.status_code == 200
    backend_id = backend.json()["backends"][0]["id"]
    viewer_response = memory_api.get("/me")
    assert viewer_response.status_code == 200, viewer_response.text
    viewer = viewer_response.json()
    project_paths, session_paths, entry_paths = [], [], []
    try:
        shared_term = uuid4().hex
        entries = []
        for _ in range(2):
            project = assert_json(
                memory_api.post(projects, json={"name": uuid4().hex}), 201, "project"
            )
            project_paths.append(f"{projects}/{project['id']}")
            session = assert_json(
                memory_api.post(
                    "/sessions", json={"backend_id": backend_id, "project_id": project["id"]}
                ),
                201,
                "session",
            )
            session_path = f"/sessions/{session['id']}"
            session_paths.append(session_path)
            metadata = {
                "project_id": "spoofed",
                "turn_id": "spoofed-turn",
                "backend_id": "spoofed-backend",
                "model": "spoofed-model",
                "method": "automatic",
            }
            entry = assert_json(
                memory_v2.post(
                    f"{session_path}{ENTRIES}", json={"text": shared_term, "metadata": metadata}
                ),
                201,
                "memory_entry",
            )
            entries.append(entry)
            entry_paths.append(f"{ENTRIES}/{entry['id']}")
            assert entry["scope"] == {"kind": "project", "binding_id": project["id"]}
            assert_source(
                entry["source"],
                workspace_id=workspace,
                project_id=project["id"],
                agent_id=session.get("agent_id"),
                user_id=viewer["id"],
                session_id=session["id"],
                turn_id=None,
                backend_id=None,
                model=None,
                method="api",
            )
            assert entry["metadata"] == metadata
            duplicate = memory_v2.post(
                f"{session_path}{ENTRIES}",
                json={"text": shared_term, "metadata": {"method": "tool"}},
            )
            assert assert_json(duplicate, 200, "memory_entry") == entry
            assert_problem(memory_api.get(entry_paths[-1]), 404, "memory_not_found")
            assert (
                assert_json(
                    memory_api.get(entry_paths[-1], params={"project_id": project["id"]}),
                    200,
                    "memory_entry",
                )
                == entry
            )
            assert search(memory_api, shared_term, project_id=project["id"], limit=1) == [entry]
            assert entry in list_entries(memory_api, project_id=project["id"], limit=200)
            if "memory-scope-filter" in info["capabilities"]:
                exact = dict(mode="all", scope_kind="project", scope_id=project["id"])
                assert list(list_entries(memory_api, limit=1, **exact)) == [entry]
                assert search(memory_api, shared_term, **exact) == [entry]
        assert entries[0]["id"] != entries[1]["id"]
        assert (
            search(
                memory_api, shared_term, mode="all", project_id=entries[1]["source"]["project_id"]
            )
            == entries[::-1]
        )
    finally:
        for path in entry_paths + session_paths + project_paths:
            assert_deleted(memory_api.delete(path))


@pytest.mark.parametrize(
    ("method", "path"),
    [
        pytest.param("POST", ENTRIES, id="createMemoryEntryV2"),
        pytest.param("POST", f"/sessions/unknown{ENTRIES}", id="createSessionMemoryEntryV2"),
        pytest.param("PATCH", f"{ENTRIES}/unknown", id="updateMemoryEntryV2"),
    ],
)
def test_memory_v2_requires_bearer(memory_v2: httpx.Client, method: str, path: str) -> None:
    if not auth_headers():
        pytest.skip("set CONFORMANCE_TOKEN to exercise bearer protection")
    with httpx.Client(base_url=memory_v2.base_url, timeout=10) as client:
        response = client.request(method, path)
        assert_problem(response, 401, "unauthorized")
        assert response.headers["www-authenticate"].lower().startswith("bearer")


@pytest.fixture
def documentation_api(memory_api: httpx.Client) -> httpx.Client:
    info = assert_json(memory_api.get("/info"), 200, "info")
    if "built-in-documentation" not in info["capabilities"]:
        pytest.skip("implementation does not advertise built-in-documentation")
    return memory_api


def documentation_entry(client: httpx.Client) -> dict:
    page = assert_json(
        client.get(ENTRIES, params={"origin": "built-in", "limit": 1}), 200, "memory_entry_page"
    )
    assert page["items"], "documentation source is empty"
    entry = page["items"][0]
    assert entry["origin"] == "built-in"
    assert entry["audiences"]
    assert entry["document"] and entry["heading"]
    assert entry["scope"] == {"kind": "system", "binding_id": None}
    assert_source(entry["source"])
    return entry


def test_memory_documentation_source_is_projected_through_reads(
    documentation_api: httpx.Client,
) -> None:
    entry = documentation_entry(documentation_api)
    listed = listed_entry(documentation_api, entry["id"], origin="built-in")
    assert listed == entry
    term = next(part for part in entry["text"].split() if len(part) > 3)
    match = next(
        item
        for item in search(documentation_api, term, audience=entry["audiences"][0], limit=200)
        if item["id"] == entry["id"]
    )
    assert match == entry
    fetched = assert_json(documentation_api.get(f"{ENTRIES}/{entry['id']}"), 200, "memory_entry")
    assert fetched == entry
    for record in (listed, match, fetched):
        assert_source(record["source"])


def test_documentation_default_reads_stay_stored(documentation_api: httpx.Client) -> None:
    default = list(list_entries(documentation_api, limit=200))
    assert all(item["origin"] == "stored" for item in default)
    for query in ("documentation", "memory"):
        assert all(item["origin"] == "stored" for item in search(documentation_api, query))
    assert_problem(
        documentation_api.get(ENTRIES, params={"origin": "stored", "audience": "user"}),
        400,
        "validation_error",
    )


def test_documentation_audience_and_origin_selection(documentation_api: httpx.Client) -> None:
    all_docs = list(list_entries(documentation_api, limit=200, origin="built-in"))
    assert all_docs
    by_audience = {
        audience: list(list_entries(documentation_api, limit=200, audience=audience))
        for audience in ("user", "developer")
    }
    assert all(item["origin"] == "built-in" for item in all_docs)
    for audience, items in by_audience.items():
        assert all(audience in item["audiences"] for item in items)
    assert {item["id"] for item in all_docs} == {
        item["id"] for items in by_audience.values() for item in items
    }
    assert list(list_entries(documentation_api, limit=200, audience="all")) == all_docs

    entry = documentation_entry(documentation_api)
    term = next(part for part in entry["text"].split() if len(part) > 3)
    matches = search(documentation_api, term, audience=entry["audiences"][0], limit=200)
    assert entry["id"] in {item["id"] for item in matches}
    rewritten = assert_json(documentation_api.get(f"{ENTRIES}/{entry['id']}"), 200, "memory_entry")
    assert rewritten == entry


def test_documentation_pagination_and_validation(documentation_api: httpx.Client) -> None:
    seen: list[str] = []
    cursor = None
    while True:
        params = {"origin": "built-in", "limit": 1}
        if cursor is not None:
            params["cursor"] = cursor
        page = assert_json(documentation_api.get(ENTRIES, params=params), 200, "memory_entry_page")
        seen.extend(item["id"] for item in page["items"])
        cursor = page.get("cursor")
        if cursor is None or len(seen) >= 20:
            break
    assert len(seen) == len(set(seen)) > 1

    for params in (
        {"origin": "unknown"},
        {"audience": "unknown"},
        {"origin": "stored", "audience": "developer"},
    ):
        for path in (ENTRIES, SEARCH):
            query = {"q": "doc", **params} if path == SEARCH else params
            assert_problem(documentation_api.get(path, params=query), 400, "validation_error")


def test_documentation_mutations_are_read_only(
    documentation_api: httpx.Client, memory_v2: httpx.Client
) -> None:
    entry = documentation_entry(documentation_api)
    path = f"{ENTRIES}/{entry['id']}"
    patch = memory_v2.patch(path, json={"text": "changed documentation"})
    assert patch.status_code == 409
    assert patch.json()["code"] == "memory_read_only"
    delete = documentation_api.delete(path)
    assert delete.status_code == 409
    assert delete.json()["code"] == "memory_read_only"
    assert assert_json(documentation_api.get(path), 200, "memory_entry") == entry


def test_documentation_statistics(documentation_api: httpx.Client) -> None:
    before = stats(documentation_api)
    documentation_stats = before["documentation"]
    assert documentation_stats["available"] is True
    assert documentation_stats["total_chunks"] >= 1
    assert set(documentation_stats["by_audience"]) == {"user", "developer"}
    assert all(count >= 0 for count in documentation_stats["by_audience"].values())
    documentation_entry(documentation_api)
    after = stats(documentation_api)
    for key in ("total_entries", "deleted_entries", "by_scope", "by_project", "last_write_at"):
        assert after[key] == before[key]
