from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

from aodev_core.domain import (
    BackendStatus,
    Capabilities,
    CompletionRequest,
    Done,
    TextDelta,
    ToolMode,
)
from aodev_core.memory import MemoryService, MemoryWriteContext
from aodev_store import DocumentationSource, SqliteMemoryStore
from starlette.testclient import TestClient
from test_api import _build_app

TIMESTAMP = "2026-01-01T00:00:00+00:00"


def _chunk(
    chunk_id: str,
    *,
    document: str,
    heading: str,
    order: int,
    audiences: list[str],
    text: str,
) -> dict:
    return {
        "id": chunk_id,
        "document": document,
        "title": document,
        "heading": heading,
        "order": order,
        "audiences": audiences,
        "text": text,
        "content_hash": hashlib.sha256(text.encode()).hexdigest(),
    }


def documentation(tmp_path: Path) -> DocumentationSource:
    directory = tmp_path / "artifact"
    directory.mkdir()
    chunks = [
        _chunk(
            "doc_user_one",
            document="README.md",
            heading="README > Try the project",
            order=0,
            audiences=["user"],
            text="install and run the project",
        ),
        _chunk(
            "doc_user_two",
            document="README.md",
            heading="README > Connect",
            order=1,
            audiences=["user"],
            text="connect the project to your environment",
        ),
        _chunk(
            "doc_developer",
            document="AGENTS.md",
            heading="AGENTS > Layout",
            order=2,
            audiences=["developer"],
            text="repository layout for contributors",
        ),
    ]
    entries = "".join(
        json.dumps(chunk, sort_keys=True, separators=(",", ":")) + "\n" for chunk in chunks
    )
    (directory / "entries.jsonl").write_text(entries, encoding="utf-8")
    manifest = {
        "format_version": 1,
        "source_revision": "rev",
        "source_timestamp": TIMESTAMP,
        "content_hash": hashlib.sha256(entries.encode()).hexdigest(),
        "chunk_count": len(chunks),
        "chunk_counts": {"user": 2, "developer": 1},
        "document_count": 2,
    }
    (directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return DocumentationSource.from_artifact(directory)


def _client(tmp_path: Path, *, with_docs: bool = True) -> TestClient:
    source = documentation(tmp_path) if with_docs else None
    return TestClient(
        _build_app(memory_obj=SqliteMemoryStore(tmp_path / "memory.db"), documentation_obj=source)
    )


class PromptBackend:
    """Records the model requests of one normal turn."""

    capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)
    id = "stub"
    kind = "stub"
    params: dict = {}

    def __init__(self) -> None:
        self.requests: list[CompletionRequest] = []

    async def stream(self, request: CompletionRequest):
        self.requests.append(request)
        yield TextDelta("reply")
        yield Done()

    async def check(self, load: bool = False) -> BackendStatus:
        return BackendStatus(ok=True, detail="ready")


def _wait_for_turn(client: TestClient, session_id: str, turn_id: str) -> None:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        turn = client.get(f"/v1/sessions/{session_id}/turns/{turn_id}").json()
        if turn["status"] == "finished":
            return
        time.sleep(0.01)
    raise AssertionError("turn did not finish")


def test_prompt_catalog_and_stored_only_digest(tmp_path: Path) -> None:
    backend = PromptBackend()
    memory = SqliteMemoryStore(tmp_path / "memory.db")
    stored = MemoryService(memory)
    import asyncio

    asyncio.run(stored.add("stored digest fact", context=MemoryWriteContext()))
    source = documentation(tmp_path)
    with TestClient(
        _build_app(backends={"stub": backend}, memory_obj=memory, documentation_obj=source)
    ) as client:
        session = client.post(
            "/v1/sessions", json={"backend_id": "stub", "system_prompt": "Be helpful."}
        ).json()
        turn = client.post(f"/v1/sessions/{session['id']}/turns", json={"text": "hello"})
        assert turn.status_code == 202, turn.text
        _wait_for_turn(client, session["id"], turn.json()["id"])

    messages = backend.requests[0].messages
    system = messages[0].text
    assert "Built-in documentation is available" in system
    assert "- user: 2 chunks" in system
    assert "install and run the project" not in system
    digest = next(message.text for message in messages if "stored digest fact" in message.text)
    assert "install and run the project" not in digest
    assert "stored digest fact" in digest

    plain = PromptBackend()
    with TestClient(
        _build_app(backends={"stub": plain}, memory_obj=SqliteMemoryStore(tmp_path / "plain.db"))
    ) as plain_client:
        plain_session = plain_client.post("/v1/sessions", json={"backend_id": "stub"}).json()
        plain_turn = plain_client.post(
            f"/v1/sessions/{plain_session['id']}/turns", json={"text": "hello"}
        )
        _wait_for_turn(plain_client, plain_session["id"], plain_turn.json()["id"])
    assert "Built-in documentation" not in plain.requests[0].messages[0].text


def test_capability_and_stored_defaults(tmp_path: Path) -> None:
    client = _client(tmp_path)
    assert "built-in-documentation" in client.get("/v1/info").json()["capabilities"]
    assert (
        "built-in-documentation"
        not in _client(tmp_path / "other", with_docs=False).get("/v1/info").json()["capabilities"]
    )

    created = client.post("/v2/memory/entries", json={"text": "stored fact"})
    assert created.status_code == 201, created.text
    entry = created.json()
    assert entry["origin"] == "stored"
    assert entry["audiences"] == []
    assert entry["document"] is None and entry["heading"] is None

    listed = client.get("/v1/memory/entries").json()["items"]
    assert [item["id"] for item in listed] == [entry["id"]]
    searched = client.get("/v1/memory/search", params={"q": "stored"}).json()["items"]
    assert [item["id"] for item in searched] == [entry["id"]]


def test_audience_and_origin_select_documentation(tmp_path: Path) -> None:
    client = _client(tmp_path)
    users = client.get("/v1/memory/entries", params={"audience": "user"}).json()["items"]
    assert {item["id"] for item in users} == {"doc_user_one", "doc_user_two"}
    assert all(item["origin"] == "built-in" for item in users)
    assert all(item["audiences"] == ["user"] for item in users)
    assert all(item["document"] and item["heading"] for item in users)
    assert all(item["scope"] == {"kind": "system", "binding_id": None} for item in users)
    assert all(all(value is None for value in item["source"].values()) for item in users)

    developers = client.get(
        "/v1/memory/search", params={"q": "layout", "audience": "developer"}
    ).json()["items"]
    assert [item["id"] for item in developers] == ["doc_developer"]

    every = client.get("/v1/memory/entries", params={"origin": "built-in"}).json()["items"]
    assert {item["id"] for item in every} == {
        "doc_user_one",
        "doc_user_two",
        "doc_developer",
    }
    assert client.get("/v1/memory/entries", params={"audience": "all"}).json()["items"] == every


def test_documentation_direct_read_pagination_and_read_only(tmp_path: Path) -> None:
    client = _client(tmp_path)
    record = client.get("/v1/memory/entries/doc_developer")
    assert record.status_code == 200, record.text
    assert record.json()["text"] == "repository layout for contributors"

    first = client.get("/v1/memory/entries", params={"origin": "built-in", "limit": 2}).json()
    assert len(first["items"]) == 2 and first.get("cursor")
    second = client.get(
        "/v1/memory/entries",
        params={"origin": "built-in", "limit": 2, "cursor": first["cursor"]},
    ).json()
    assert len(second["items"]) == 1
    assert not {item["id"] for item in first["items"]} & {item["id"] for item in second["items"]}

    patched = client.patch("/v2/memory/entries/doc_developer", json={"text": "changed"})
    assert patched.status_code == 409
    assert patched.json()["code"] == "memory_read_only"
    deleted = client.delete("/v1/memory/entries/doc_developer")
    assert deleted.status_code == 409
    assert deleted.json()["code"] == "memory_read_only"
    assert client.get("/v1/memory/entries/doc_developer").json()["text"] == (
        "repository layout for contributors"
    )
    for path in ("/v2/memory/entries/doc_missing", "/v1/memory/entries/doc_missing"):
        response = (
            client.patch(path, json={"text": "x"})
            if path.startswith("/v2")
            else client.delete(path)
        )
        assert response.status_code == 404
        assert response.json()["code"] == "memory_not_found"


def test_invalid_documentation_selectors(tmp_path: Path) -> None:
    client = _client(tmp_path)
    for params in (
        {"origin": "unknown"},
        {"audience": "unknown"},
        {"origin": "stored", "audience": "user"},
        {"origin": "stored", "audience": "all"},
    ):
        for path in ("/v1/memory/entries", "/v1/memory/search"):
            query = {"q": "doc", **params} if path.endswith("search") else params
            response = client.get(path, params=query)
            assert response.status_code == 400, response.text
            assert response.json()["code"] == "validation_error"


def test_statistics_expose_documentation_separately(tmp_path: Path) -> None:
    client = _client(tmp_path)
    created = client.post("/v2/memory/entries", json={"text": "stored fact"})
    assert created.status_code == 201
    stats = client.get("/v1/memory/stats").json()
    assert stats["total_entries"] == 1
    assert stats["documentation"] == {
        "available": True,
        "total_chunks": 3,
        "by_audience": {"user": 2, "developer": 1},
    }
    unavailable = _client(tmp_path / "none", with_docs=False).get("/v1/memory/stats").json()
    assert unavailable["documentation"] == {
        "available": False,
        "total_chunks": 0,
        "by_audience": {"user": 0, "developer": 0},
    }
