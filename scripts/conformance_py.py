"""Run the conformance suite against a locally-started Python server.

Starts ``aodev serve`` on loopback, waits for it to become ready, then runs
the black-box conformance tests from ``api/conformance`` against
``CONFORMANCE_BASE_URL`` (default ``http://127.0.0.1:8000/v1``). The server
is shut down when the suite finishes (or on failure).

Usage::

    uv run python scripts/conformance_py.py
    CONFORMANCE_TOKEN=test-token uv run python scripts/conformance_py.py
    AODEV_CONFORMANCE_OLLAMA=1 uv run python scripts/conformance_py.py
    CONFORMANCE_BASE_URL=http://127.0.0.1:9000/v1 uv run python scripts/conformance_py.py

Exits with the conformance suite's exit code.
"""

from __future__ import annotations

import asyncio
import atexit
import json
import os
import secrets
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@contextmanager
def _ollama_fixture() -> Iterator[str]:
    """Serve in-memory Ollama tags and accept changes from the conformance tests."""
    models = ("fixture-default:latest", "fixture-alternate:8b")
    requested_models: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path == "/requests":
                payload = json.dumps({"models": requested_models}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return
            if self.path != "/api/tags":
                self.send_error(404)
                return
            payload = json.dumps({"models": [{"name": model} for model in models]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_POST(self) -> None:
            if self.path != "/api/chat":
                self.send_error(404)
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(size))
                model = body["model"]
                if not isinstance(model, str) or not model:
                    raise ValueError
            except (KeyError, TypeError, ValueError):
                self.send_error(400)
                return
            requested_models.append(model)
            payload = (
                json.dumps(
                    {
                        "model": model,
                        "message": {"role": "assistant", "content": "fixture reply"},
                        "done": True,
                        "done_reason": "stop",
                    }
                ).encode()
                + b"\n"
            )
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_PUT(self) -> None:
            nonlocal models
            if self.path != "/catalog":
                self.send_error(404)
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 4096:
                    raise ValueError
                values = json.loads(self.rfile.read(size))
                if not isinstance(values, list) or not all(
                    isinstance(model, str) and model for model in values
                ):
                    raise ValueError
            except ValueError:
                self.send_error(400)
                return
            models = tuple(values)
            self.send_response(204)
            self.end_headers()

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


def _wait_for_server(base_url: str, timeout: float = 30.0) -> None:
    """Poll ``/info`` until the server answers or ``timeout`` elapses."""
    info_url = base_url.rstrip("/") + "/info"
    deadline = time.monotonic() + timeout
    last_error: str | None = None
    while time.monotonic() < deadline:
        try:
            with urlopen(info_url, timeout=2.0) as response:
                if response.status == 200:
                    return
        except (URLError, HTTPError, OSError) as exc:
            last_error = str(exc)
        time.sleep(0.25)
    raise TimeoutError(f"server did not become ready at {info_url}: {last_error}")


def _serve_authenticated() -> None:
    """Compose the test backend with normal bearer authentication."""
    import uvicorn
    from aodev_core.domain import BackendConfig, MemoryInput
    from aodev_core.protocols import InferenceBackend
    from aodev_core.runtime import SystemClock, Uuid4IdGenerator
    from aodev_server.api.app import create_app
    from aodev_server.config import load_server_settings
    from aodev_server.conformance_backend import (
        ConformanceBackend,
        PermissiveToolRegistry,
        conformance_integrations,
    )
    from aodev_server.integrations import IntegrationCredentials
    from aodev_store import SqliteMemoryStore, SqliteSessionStore

    port = int(sys.argv[2])
    settings = load_server_settings(
        None, host="127.0.0.1", port=port, token_env="CONFORMANCE_TOKEN"
    )
    data_dir = os.environ.get("AODEV_CONFORMANCE_DATA_DIR")
    temporary_data = None
    if data_dir is None:
        temporary_data = tempfile.TemporaryDirectory(prefix="aodev-conformance-")
        atexit.register(temporary_data.cleanup)
        data_dir = temporary_data.name
    else:
        Path(data_dir).mkdir(parents=True, exist_ok=True)
    store = SqliteSessionStore(Path(data_dir) / "conformance.db")
    memory = (
        SqliteMemoryStore(Path(data_dir) / "memory.db")
        if os.environ.get("AODEV_CONFORMANCE_MEMORY") == "1"
        else None
    )
    if memory is not None and os.environ.get("AODEV_CONFORMANCE_MEMORY_SEED") == "1":
        seed_marker = Path(data_dir) / "memory-seed-id"
        if seed_marker.exists():
            seed_id = seed_marker.read_text().strip()
        else:
            seed = asyncio.run(memory.add(MemoryInput("memory restart persistence marker")))
            seed_id = seed.id
            seed_marker.write_text(seed_id)
    backends: dict[str, InferenceBackend] = {"conformance": ConformanceBackend()}
    backend_configs = {"conformance": BackendConfig(id="conformance", kind="stub")}
    if ollama_url := os.environ.get("CONFORMANCE_OLLAMA_FIXTURE_URL"):
        from aodev_server.backends import ollama_factory

        config = BackendConfig(
            id="conformance-ollama",
            kind="ollama",
            params={"base_url": ollama_url, "model": "fixture-default:latest"},
        )
        backend_configs[config.id] = config
        backends[config.id] = ollama_factory(config)
    app = create_app(
        settings=settings,
        backends=backends,
        backend_configs=backend_configs,
        store=store,
        turn_store=store,
        tools=PermissiveToolRegistry(),
        integrations=conformance_integrations(
            store, IntegrationCredentials(Path(data_dir) / "conformance.db.integration-key")
        ),
        memory_obj=memory,
        memory_tools_enabled=False,
        clock=SystemClock(),
        ids=Uuid4IdGenerator(),
    )
    uvicorn.run(app, host=settings.host, port=port, log_level="warning")
    temporary_data.cleanup()


def main() -> int:
    base_url = os.environ.get("CONFORMANCE_BASE_URL", "http://127.0.0.1:8000/v1")
    address = urlsplit(base_url)
    if address.scheme != "http" or address.hostname != "127.0.0.1" or address.port is None:
        raise ValueError("CONFORMANCE_BASE_URL must use http://127.0.0.1 with an explicit port")
    port = str(address.port)

    env = dict(os.environ)
    env["AODEV_LOG_FILE"] = env.get("AODEV_LOG_FILE", "logs/aodev-conformance.log")
    env["AODEV_LOG_LEVEL"] = env.get("AODEV_LOG_LEVEL", "INFO")

    restart_data = None
    if env.get("AODEV_CONFORMANCE_RESTART_CHECK") == "1":
        env["AODEV_CONFORMANCE_MEMORY"] = "1"
        env["AODEV_CONFORMANCE_MEMORY_SEED"] = "1"
        if "AODEV_CONFORMANCE_DATA_DIR" not in env:
            restart_data = tempfile.TemporaryDirectory(prefix="aodev-memory-restart-")
            env["AODEV_CONFORMANCE_DATA_DIR"] = restart_data.name

    with ExitStack() as stack:
        env.pop("CONFORMANCE_OLLAMA_FIXTURE_URL", None)
        if env.get("AODEV_CONFORMANCE_OLLAMA") == "1":
            env["CONFORMANCE_OLLAMA_FIXTURE_URL"] = stack.enter_context(_ollama_fixture())
            if not env.get("CONFORMANCE_TOKEN"):
                env["CONFORMANCE_TOKEN"] = secrets.token_urlsafe()
        try:
            return _run_suite(base_url, port, env)
        finally:
            if restart_data is not None:
                restart_data.cleanup()


def _run_suite(base_url: str, port: str, env: dict[str, str]) -> int:
    if env.get("CONFORMANCE_TOKEN"):
        command = ["python", __file__, "--serve-authenticated", port]
    else:
        command = [
            "aodev",
            "serve",
            "--conformance",
            "--host",
            "127.0.0.1",
            "--port",
            port,
            "--log-file",
            env["AODEV_LOG_FILE"],
            "--log-level",
            env["AODEV_LOG_LEVEL"],
        ]
    server_command = ["uv", "run", *command]
    server = subprocess.Popen(
        server_command,
        cwd=ROOT,
        env=env,
    )

    try:
        _wait_for_server(base_url)
        print(f"conformance-py: server ready at {base_url}", flush=True)

        tests = ["api/conformance"]
        if env.get("AODEV_CONFORMANCE_MEMORY") == "1":
            tests = ["api/conformance/tests/test_memory.py"]
        result = subprocess.run(
            ["uv", "run", "--package", "aodev-conformance", "pytest", *tests],
            cwd=ROOT,
            env={**env, "CONFORMANCE_BASE_URL": base_url},
        )
        if result.returncode != 0 or env.get("AODEV_CONFORMANCE_RESTART_CHECK") != "1":
            return result.returncode

        _stop_server(server)
        server = subprocess.Popen(server_command, cwd=ROOT, env=env)
        _wait_for_server(base_url)
        data_dir = env["AODEV_CONFORMANCE_DATA_DIR"]
        seed_id = (Path(data_dir) / "memory-seed-id").read_text().strip()
        token = env["CONFORMANCE_TOKEN"]
        entry_url = f"{base_url.rstrip('/')}/memory/entries/{seed_id}?mode=all"
        request = Request(entry_url, headers={"Authorization": f"Bearer {token}"})
        with urlopen(request, timeout=5) as response:
            entry = json.load(response)
        stats_request = Request(
            f"{base_url.rstrip('/')}/memory/stats",
            headers={"Authorization": f"Bearer {token}"},
        )
        with urlopen(stats_request, timeout=5) as response:
            stats = json.load(response)
        if entry["text"] != "memory restart persistence marker" or stats["total_entries"] < 1:
            raise AssertionError("Memory entry or statistics did not survive server restart")
        print("conformance-py: Memory entry and statistics survived restart", flush=True)
        return result.returncode
    finally:
        print("conformance-py: shutting down server", flush=True)
        _stop_server(server)


def _stop_server(server: subprocess.Popen) -> None:
    if server.poll() is not None:
        return
    server.send_signal(signal.SIGTERM)
    try:
        server.wait(timeout=15)
    except subprocess.TimeoutExpired:
        server.kill()
        server.wait(timeout=5)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--serve-authenticated"]:
        _serve_authenticated()
    else:
        sys.exit(main())
