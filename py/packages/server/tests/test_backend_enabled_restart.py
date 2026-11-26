"""Process-level acceptance for state shared across runtime restarts."""

from __future__ import annotations

import asyncio
import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
from aodev_core.domain import MemoryInput, MemoryScope, MemoryScopeKind
from aodev_store import SqliteMemoryStore
from memory_prompt_helpers import recalled_texts

REPO_ROOT = Path(__file__).resolve().parents[4]


def _free_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


def _start_server(
    data_dir: Path, port: int, *, digest_budget: int | None = None
) -> subprocess.Popen:
    executable = Path(sys.executable).with_name("aodev")
    log_file = data_dir / "server.log"
    env = {key: value for key, value in os.environ.items() if not key.startswith("AODEV_")}
    if digest_budget is not None:
        env["AODEV_MEMORY_DIGEST_BUDGET_BYTES"] = str(digest_budget)
    return subprocess.Popen(
        [
            str(executable),
            "serve",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--no-auth",
            "--data-dir",
            str(data_dir),
            "--db",
            str(data_dir / "aodev.db"),
            "--log-file",
            str(log_file),
            "--log-level",
            "ERROR",
        ],
        cwd=REPO_ROOT,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def _wait_for_server(client: httpx.Client, process: subprocess.Popen) -> None:
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise AssertionError(f"aodev serve exited early with status {process.returncode}")
        try:
            response = client.get("/info")
            if response.status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.1)
    raise AssertionError("aodev serve did not become ready")


def _stop_server(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    process.send_signal(signal.SIGTERM)
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def _enabled_option(client: httpx.Client) -> dict:
    response = client.get("/system/config")
    assert response.status_code == 200, response.text
    return next(
        option
        for option in response.json()["options"]
        if option.get("backend_id") == "stub" and option["key"] == ["enabled"]
    )


def _turn_events(client: httpx.Client, session_id: str, text: str) -> list[dict]:
    turn = client.post(f"/sessions/{session_id}/turns", json={"text": text})
    assert turn.status_code == 202, turn.text
    response = client.get(f"/sessions/{session_id}/turns/{turn.json()['id']}/events")
    assert response.status_code == 200, response.text
    return [json.loads(line[5:]) for line in response.text.splitlines() if line.startswith("data:")]


def test_backend_enabled_takes_effect_on_restart(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    port = _free_port()
    base_url = f"http://127.0.0.1:{port}/v1"
    process = _start_server(data_dir, port)

    with httpx.Client(base_url=base_url, timeout=30) as client:
        try:
            _wait_for_server(client, process)
            original = _enabled_option(client)
            assert original["value"] is True
            session = client.post("/sessions", json={"backend_id": "stub"})
            assert session.status_code == 201, session.text
            session_id = session.json()["id"]

            disabled = client.patch(
                "/system/config",
                headers={"If-Match": client.get("/system/config").headers["ETag"]},
                json={"backends": [{"id": "stub", "enabled": False}]},
            )
            assert disabled.status_code == 200, disabled.text
            pending = _enabled_option(client)
            assert pending["value"] is True
            assert pending["pending_value"] is False
            assert client.post("/backends/stub/check").json()["ok"] is True

            _stop_server(process)
            process = _start_server(data_dir, port)
            _wait_for_server(client, process)
            assert _enabled_option(client)["value"] is False
            readiness = client.post("/backends/stub/check").json()
            assert readiness == {
                "ok": False,
                "detail": "backend disabled by configuration",
            }
            failed = _turn_events(client, session_id, "disabled after restart")[-1]
            assert failed["type"] == "turn.failed"
            assert failed["turn"]["error_kind"] == "unavailable"

            enabled = client.patch(
                "/system/config",
                headers={"If-Match": client.get("/system/config").headers["ETag"]},
                json={"backends": [{"id": "stub", "enabled": True}]},
            )
            assert enabled.status_code == 200, enabled.text
            assert _enabled_option(client)["value"] is False
            assert _enabled_option(client)["pending_value"] is True
            assert client.post("/backends/stub/check").json()["ok"] is False

            _stop_server(process)
            process = _start_server(data_dir, port)
            _wait_for_server(client, process)
            assert _enabled_option(client)["value"] is True
            assert client.post("/backends/stub/check").json()["ok"] is True
            finished = _turn_events(client, session_id, "enabled after restart")[-1]
            assert finished["type"] == "turn.finished"
        finally:
            _stop_server(process)


def test_cli_and_restarted_server_recall_the_same_memory(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    store = SqliteMemoryStore(data_dir / "memory.db")
    fact = "The azurite specimen is on shelf six."
    asyncio.run(store.add(MemoryInput(fact, MemoryScope(MemoryScopeKind.user, "local-human"))))
    asyncio.run(
        store.add(
            MemoryInput(
                "The azurite entry for the other user.",
                MemoryScope(MemoryScopeKind.user, "other-user"),
            )
        )
    )
    executable = Path(sys.executable).with_name("aodev")
    cli = subprocess.run(
        [
            str(executable),
            "run",
            "What is on the specimen shelf?",
            "--data-dir",
            str(data_dir),
            "--log-file",
            str(tmp_path / "cli.log"),
        ],
        cwd=REPO_ROOT,
        env={key: value for key, value in os.environ.items() if not key.startswith("AODEV_")},
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert cli.returncode == 0, cli.stderr
    assert recalled_texts(cli.stdout) == [fact]

    port = _free_port()
    with httpx.Client(base_url=f"http://127.0.0.1:{port}/v1", timeout=10) as client:
        for _ in range(2):
            process = _start_server(data_dir, port)
            try:
                _wait_for_server(client, process)
                session = client.post("/sessions", json={"backend_id": "stub"})
                assert session.status_code == 201, session.text
                events = _turn_events(
                    client, session.json()["id"], "What is on the specimen shelf?"
                )
                assert events[-1]["type"] == "turn.finished"
                recall = next(event for event in events if event["type"] == "memory.recalled")
                assert recall["author"] == {"kind": "memory", "id": "sqlite-memory"}
                response = next(event for event in events if event["type"] == "model.responded")
                parts = response["message"]["content"]
                text = "".join(part["text"] for part in parts if part["type"] == "text")
                assert recalled_texts(text) == [fact]
            finally:
                _stop_server(process)

    zero_env = {key: value for key, value in os.environ.items() if not key.startswith("AODEV_")}
    zero_env["AODEV_MEMORY_DIGEST_BUDGET_BYTES"] = "0"
    zero_cli = subprocess.run(
        [
            str(executable),
            "run",
            "What is on the specimen shelf?",
            "--data-dir",
            str(data_dir),
            "--log-file",
            str(tmp_path / "cli-zero.log"),
        ],
        cwd=REPO_ROOT,
        env=zero_env,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert zero_cli.returncode == 0, zero_cli.stderr
    assert recalled_texts(zero_cli.stdout) == []

    port = _free_port()
    with httpx.Client(base_url=f"http://127.0.0.1:{port}/v1", timeout=10) as client:
        process = _start_server(data_dir, port, digest_budget=0)
        try:
            _wait_for_server(client, process)
            session = client.post("/sessions", json={"backend_id": "stub"})
            assert session.status_code == 201, session.text
            events = _turn_events(client, session.json()["id"], "What is on the specimen shelf?")
            assert events[-1]["type"] == "turn.finished"
            assert all(event["type"] != "memory.recalled" for event in events)
            response = next(event for event in events if event["type"] == "model.responded")
            text = "".join(
                part["text"] for part in response["message"]["content"] if part["type"] == "text"
            )
            assert recalled_texts(text) == []
        finally:
            _stop_server(process)
