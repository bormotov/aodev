"""HTTP-only conformance for project-scoped OpenSpec support."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from time import monotonic
from uuid import uuid4

import httpx
import jsonschema
import pytest
from conftest import auth_headers
from referencing import Registry, Resource

SCHEMAS = Path(__file__).resolve().parents[2] / "schemas"
SCHEMA_REGISTRY = Registry().with_resources(
    (schema["$id"], Resource.from_contents(schema))
    for schema in (json.loads(path.read_text()) for path in SCHEMAS.glob("*.json"))
)
MERGE_PATCH = {"Content-Type": "application/merge-patch+json"}
FIXTURE = "openspec-fixture"
UNSUPPORTED_FIXTURE = "openspec-fixture-unsupported"
NO_CLI_FIXTURE = "openspec-fixture-no-cli"
DEFAULT_SSE_TIMEOUT = httpx.Timeout(10, read=10)


def assert_json(response: httpx.Response, status: int, schema: str) -> dict:
    assert response.status_code == status, response.text
    body = response.json()
    validator = jsonschema.Draft202012Validator
    jsonschema.validate(
        body,
        json.loads((SCHEMAS / f"{schema}.json").read_text()),
        cls=validator,
        format_checker=validator.FORMAT_CHECKER,
        registry=SCHEMA_REGISTRY,
    )
    return body


def assert_problem(response: httpx.Response, status: int, code: str) -> dict:
    assert response.headers["content-type"].split(";")[0] == "application/problem+json"
    body = assert_json(response, status, "problem")
    assert (body["status"], body["code"]) == (status, code)
    return body


@pytest.fixture
def openspec_api(base_url: str) -> Iterator[tuple[httpx.Client, str, str]]:
    with httpx.Client(base_url=base_url, headers=auth_headers(), timeout=10) as client:
        info = assert_json(client.get("/info"), 200, "info")
        if "openspec" not in info["capabilities"]:
            pytest.skip("implementation does not advertise openspec")
        workspace = info["active_workspace_id"]
        assert workspace
        yield client, workspace, f"/workspaces/{workspace}/projects"


def create_project(client: httpx.Client, collection: str, directory: str) -> dict:
    return assert_json(
        client.post(
            collection,
            json={"name": f"OpenSpec {uuid4().hex}", "directory": directory},
        ),
        201,
        "project",
    )


def set_enabled(client: httpx.Client, path: str, enabled: bool) -> httpx.Response:
    return client.patch(path, json={"openspec_enabled": enabled}, headers=MERGE_PATCH)


def create_session(client: httpx.Client, project_id: str) -> dict:
    return assert_json(
        client.post("/sessions", json={"backend_id": "stub", "project_id": project_id}),
        201,
        "session",
    )


def frames(response: httpx.Response) -> Iterator[tuple[str, str, dict]]:
    fields: dict[str, str] = {}
    data: list[str] = []
    for line in response.iter_lines():
        if not line:
            if data:
                yield fields["event"], fields.get("id", ""), json.loads("\n".join(data))
            fields.clear()
            data.clear()
            continue
        name, _, value = line.partition(":")
        value = value.removeprefix(" ")
        if name == "data":
            data.append(value)
        elif name in {"event", "id"}:
            fields[name] = value


@contextmanager
def open_events(client: httpx.Client, path: str) -> Iterator[httpx.Response]:
    headers = {"Accept": "text/event-stream"}
    with client.stream("GET", path, headers=headers, timeout=DEFAULT_SSE_TIMEOUT) as response:
        assert response.status_code == 200, response.read()
        yield response


def next_event(response: httpx.Response, event_name: str) -> tuple[str, str, dict]:
    return next_in(frames(response), event_name)


def next_in(stream: Iterator[tuple[str, str, dict]], event_name: str) -> tuple[str, str, dict]:
    deadline = monotonic() + 20
    for event, event_id, data in stream:
        assert monotonic() < deadline, f"timed out waiting for {event_name}"
        if event == event_name:
            return event, event_id, data
    pytest.fail(f"stream closed before {event_name}")


def test_openspec_reads_and_refusals(openspec_api: tuple[httpx.Client, str, str]) -> None:
    client, _, collection = openspec_api
    project = create_project(client, collection, FIXTURE)
    path = f"{collection}/{project['id']}"
    try:
        assert project["openspec_enabled"] is False
        assert_problem(client.get(f"{path}/openspec"), 404, "openspec_unavailable")

        assert (
            assert_json(set_enabled(client, path, True), 200, "project")["openspec_enabled"] is True
        )

        state = assert_json(client.get(f"{path}/openspec"), 200, "openspec_state")
        assert state["compatibility"]["supported"] is True
        assert state["compatibility"]["version"] == "2.5.0"
        assert state["compatibility"]["supported_range"] == ">=2.5.0 <2.6.0"
        change = next(item for item in state["changes"] if item["name"] == "add-greeting")
        assert (change["completed_tasks"], change["total_tasks"]) == (2, 3)
        assert {item["id"] for item in change["artifacts"]} == {
            "proposal",
            "specs",
            "design",
            "tasks",
        }
        assert state["actions"]
        assert all("reason" in action or action["available"] for action in state["actions"])

        detail = assert_json(
            client.get(f"{path}/openspec/changes/add-greeting"), 200, "openspec_change_detail"
        )
        assert detail["name"] == "add-greeting"
        assert detail["delta_capabilities"] == ["greeting"]
        assert [(task["text"], task["completed"]) for task in detail["tasks"]][:3] == [
            ("First step", True),
            ("Second step", True),
            ("Third step", False),
        ]

        artifact = assert_json(
            client.get(f"{path}/openspec/changes/add-greeting/artifacts/proposal"),
            200,
            "openspec_artifact_text",
        )
        assert artifact["path"] == "proposal.md"
        assert "greeting" in artifact["text"].lower()

        delta = assert_json(
            client.get(f"{path}/openspec/changes/add-greeting/specs/greeting"),
            200,
            "openspec_artifact_text",
        )
        assert delta["path"] == "specs/greeting/spec.md"

        archive = assert_json(client.get(f"{path}/openspec/archive"), 200, "openspec_archive")
        assert "2026-12-20-old-change" in {item["name"] for item in archive["changes"]}
        archived = assert_json(
            client.get(f"{path}/openspec/archive/2026-12-20-old-change"),
            200,
            "openspec_change_detail",
        )
        assert archived["name"] == "2026-12-20-old-change"
        assert_problem(
            client.get(f"{path}/openspec/archive/2026-12-20-old-change/artifacts/design"),
            404,
            "openspec_file_not_found",
        )

        assert_problem(
            client.get(f"{path}/openspec/changes/unknown-change"),
            404,
            "openspec_change_not_found",
        )

        assert (
            assert_json(set_enabled(client, path, False), 200, "project")["openspec_enabled"]
            is False
        )
        assert_problem(client.get(f"{path}/openspec"), 404, "openspec_unavailable")
    finally:
        client.delete(path)


def test_openspec_creation_dates(openspec_api: tuple[httpx.Client, str, str]) -> None:
    client, _, collection = openspec_api
    project = create_project(client, collection, FIXTURE)
    path = f"{collection}/{project['id']}"
    openspec = f"{path}/openspec"
    try:
        assert_json(set_enabled(client, path, True), 200, "project")
        state = assert_json(client.get(openspec), 200, "openspec_state")
        archive = assert_json(client.get(f"{openspec}/archive"), 200, "openspec_archive")
        for summary, detail_path, expected in (
            (state, "changes/add-greeting", "2026-12-09"),
            (state, "changes/native-date", "2026-12-09"),
            (state, "changes/invalid-date", None),
            (state, "changes/missing-date", None),
            (archive, "archive/2026-12-20-old-change", "2026-12-09"),
        ):
            name = detail_path.rsplit("/", 1)[-1]
            item = next(item for item in summary["changes"] if item["name"] == name)
            detail = assert_json(
                client.get(f"{openspec}/{detail_path}"), 200, "openspec_change_detail"
            )
            assert item.get("created") == detail.get("created") == expected
    finally:
        client.delete(path)


def test_openspec_enabling_outcomes(openspec_api: tuple[httpx.Client, str, str]) -> None:
    client, _, collection = openspec_api
    unsupported = create_project(client, collection, UNSUPPORTED_FIXTURE)
    missing = create_project(client, collection, NO_CLI_FIXTURE)
    unsupported_path = f"{collection}/{unsupported['id']}"
    missing_path = f"{collection}/{missing['id']}"
    try:
        problem = assert_problem(
            set_enabled(client, unsupported_path, True),
            409,
            "openspec_version_unsupported",
        )
        assert "1.16.1" in problem["detail"]
        assert ">=2.5.0 <2.6.0" in problem["detail"]
        assert unsupported["openspec_enabled"] is False
        assert (
            assert_json(client.get(unsupported_path), 200, "project")["openspec_enabled"] is False
        )

        assert_problem(
            set_enabled(client, missing_path, True),
            409,
            "openspec_cli_unavailable",
        )
        assert assert_json(client.get(missing_path), 200, "project")["openspec_enabled"] is False
        assert_problem(client.get(f"{missing_path}/openspec"), 404, "openspec_unavailable")
    finally:
        client.delete(unsupported_path)
        client.delete(missing_path)


def test_openspec_change_events_over_http(
    openspec_api: tuple[httpx.Client, str, str],
) -> None:
    client, _, collection = openspec_api
    project = create_project(client, collection, FIXTURE)
    path = f"{collection}/{project['id']}"
    try:
        session = create_session(client, project["id"])
        with open_events(client, f"/sessions/{session['id']}/events") as live:
            stream = frames(live)
            assert assert_json(set_enabled(client, path, True), 200, "project")
            event, event_id, data = next_in(stream, "openspec.updated")
            assert data == {
                "type": "openspec.updated",
                "session_id": session["id"],
                "project_id": project["id"],
            }
            assert event_id

            assert assert_json(set_enabled(client, path, False), 200, "project")
            _, second_id, second = next_in(stream, "openspec.updated")
            assert second["project_id"] == project["id"]
            assert second_id != event_id
    finally:
        client.delete(path)


@pytest.fixture
def reference_api(
    openspec_api: tuple[httpx.Client, str, str],
) -> Iterator[tuple[httpx.Client, str, str]]:
    client, _, collection = openspec_api
    info = assert_json(client.get("/info"), 200, "info")
    if "openspec-artifact-references" not in info["capabilities"]:
        pytest.skip("implementation does not advertise openspec-artifact-references")
    project = create_project(client, collection, FIXTURE)
    path = f"{collection}/{project['id']}"
    try:
        yield client, path, project["id"]
    finally:
        client.delete(path)


# operationId: resolveProjectOpenSpecReference
def resolve_reference(
    client: httpx.Client, project_path: str, **selectors: str | bool
) -> httpx.Response:
    return client.get(f"{project_path}/openspec/resolve", params=selectors)


def test_reference_exact_names_and_artifacts(reference_api) -> None:
    client, path, project_id = reference_api
    assert_json(set_enabled(client, path, True), 200, "project")
    for name, archived, created in (
        ("add-greeting", False, "2026-12-09"),
        ("2026-12-20-add-greeting", True, "2026-12-05"),
        ("2026-12-22-add-greeting", True, "2026-12-07"),
        ("2026-12-24-missing-date", True, None),
    ):
        result = assert_json(
            resolve_reference(client, path, change=name, archived=archived),
            200,
            "openspec_reference_resolution",
        )
        assert result["project_id"] == project_id
        assert result["reference"] == {"change": name, "archived": archived}
        assert result.get("created") == created

    archived = "2026-12-20-add-greeting"
    for selectors in ({"artifact": "specs"}, {"artifact": "specs", "capability": "welcome"}):
        result = assert_json(
            resolve_reference(client, path, change=archived, archived=True, **selectors),
            200,
            "openspec_reference_resolution",
        )
        assert result["reference"] == {"change": archived, "archived": True, **selectors}
    for selectors, code in (
        ({"change": "add-greeting", "archived": True}, "openspec_change_not_found"),
        ({"change": archived}, "openspec_change_not_found"),
        ({"change": archived, "archived": True, "artifact": "design"}, "openspec_file_not_found"),
        (
            {"change": archived, "archived": True, "artifact": "specs", "capability": "missing"},
            "openspec_file_not_found",
        ),
    ):
        assert_problem(resolve_reference(client, path, **selectors), 404, code)


def test_reference_archive_lookup_and_date_hints(reference_api) -> None:
    client, path, _ = reference_api
    assert_json(set_enabled(client, path, True), 200, "project")
    first, later = "2026-12-20-add-greeting", "2026-12-22-add-greeting"
    problem = assert_problem(
        resolve_reference(
            client, path, change="add-greeting", lookup_archive=True, artifact="design"
        ),
        409,
        "openspec_reference_ambiguous",
    )
    assert [(c["name"], c.get("created")) for c in problem["archive_candidates"]] == [
        (first, "2026-12-05"),
        (later, "2026-12-07"),
    ]
    for query_name, hint, canonical_name, created in (
        ("add-greeting", "2026-12-05", first, "2026-12-05"),
        ("add-greeting", "2026-12-07", later, "2026-12-07"),
        (first, None, first, "2026-12-05"),
        ("missing-date", "2026-12-07", "2026-12-24-missing-date", None),
    ):
        selectors = {"created": hint} if hint is not None else {}
        result = assert_json(
            resolve_reference(client, path, change=query_name, lookup_archive=True, **selectors),
            200,
            "openspec_reference_resolution",
        )
        assert result["reference"] == {"change": canonical_name, "archived": True}
        assert result.get("created") == created
    assert_problem(
        resolve_reference(
            client, path, change="add-greeting", lookup_archive=True, created="2026-12-20"
        ),
        404,
        "openspec_change_not_found",
    )


def test_reference_validation_and_project_access(reference_api) -> None:
    client, path, project_id = reference_api
    selectors = {"change": "add-greeting", "lookup_archive": True}
    assert_problem(resolve_reference(client, path, **selectors), 404, "openspec_unavailable")
    assert_json(set_enabled(client, path, True), 200, "project")
    for params in (
        {},
        {"change": "../add-greeting"},
        {"change": "."},
        {"change": "archive\\old-change"},
        {"change": "add-greeting", "artifact": "unknown"},
        {"change": "add-greeting", "artifact": "design", "section": "2"},
        {"change": "add-greeting", "artifact": "tasks", "section": " \t"},
        {"change": "add-greeting", "capability": "greeting"},
        {"change": "add-greeting", "artifact": "specs", "capability": ".."},
        {"change": "add-greeting", "archived": "maybe"},
        {"change": "add-greeting", "archived": True, "lookup_archive": True},
        {"change": "add-greeting", "created": "2026-12-05"},
        {"change": "add-greeting", "lookup_archive": True, "created": "2026-02-30"},
        {"change": "add-greeting", "unknown": "true"},
    ):
        assert_problem(resolve_reference(client, path, **params), 400, "validation_error")
    assert_problem(
        client.get(
            f"{path}/openspec/resolve",
            params=[("change", "add-greeting"), ("change", "old-change")],
        ),
        400,
        "validation_error",
    )
    assert_problem(
        resolve_reference(client, path.removesuffix(project_id) + uuid4().hex, **selectors),
        404,
        "project_not_found",
    )
    assert_problem(
        resolve_reference(client, f"/workspaces/{uuid4().hex}/projects/{project_id}", **selectors),
        404,
        "workspace_not_found",
    )
    if auth_headers():
        with httpx.Client(base_url=client.base_url, timeout=10) as anonymous:
            assert_problem(resolve_reference(anonymous, path, **selectors), 401, "unauthorized")


def test_reference_uses_existing_cli_compatibility(reference_api) -> None:
    client, path, _ = reference_api
    assert_json(set_enabled(client, path, True), 200, "project")
    for directory, code in (
        (UNSUPPORTED_FIXTURE, "openspec_version_unsupported"),
        (NO_CLI_FIXTURE, "openspec_cli_unavailable"),
    ):
        project = assert_json(
            client.patch(path, json={"directory": directory}, headers=MERGE_PATCH), 200, "project"
        )
        assert project["openspec_enabled"] is True
        existing_problem = assert_problem(client.get(f"{path}/openspec"), 409, code)
        resolution_problem = assert_problem(
            resolve_reference(client, path, change="add-greeting", lookup_archive=True), 409, code
        )
        assert resolution_problem.get("detail") == existing_problem.get("detail")


def test_reference_tasks_sections(reference_api) -> None:
    client, path, _ = reference_api
    assert_json(set_enabled(client, path, True), 200, "project")
    archived = "2026-12-20-add-greeting"
    active_sections = [
        {"key": "1", "heading": "1. Implement", "line": 1},
        {"key": "Проверка", "heading": "Проверка", "line": 4},
    ]
    archived_sections = [
        {"key": "2", "heading": "2. Verify greeting", "line": 1},
        {"key": "3", "heading": "3. Review", "line": 8},
        {"key": "3", "heading": "3. Repeat review", "line": 9},
    ]
    for namespace, name, sections, target in (
        ("changes", "add-greeting", active_sections, active_sections[1]),
        ("archive", archived, archived_sections, archived_sections[0]),
    ):
        tasks = assert_json(
            client.get(f"{path}/openspec/{namespace}/{name}/artifacts/tasks"),
            200,
            "openspec_artifact_text",
        )
        assert tasks["sections"] == sections
        result = assert_json(
            resolve_reference(
                client,
                path,
                change=name,
                archived=namespace == "archive",
                artifact="tasks",
                section=target["key"],
            ),
            200,
            "openspec_reference_resolution",
        )
        assert result["section"] == target
        assert result["reference"]["section"] == target["key"]
    problem = assert_problem(
        resolve_reference(
            client, path, change=archived, archived=True, artifact="tasks", section="3"
        ),
        409,
        "openspec_reference_ambiguous",
    )
    assert problem["section_candidates"] == archived_sections[1:]
    assert_problem(
        resolve_reference(
            client, path, change=archived, archived=True, artifact="tasks", section="Example"
        ),
        404,
        "openspec_section_not_found",
    )
