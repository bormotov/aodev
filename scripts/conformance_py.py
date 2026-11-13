"""Run the conformance suite against a locally-started Python server.

Starts ``aodev serve`` on loopback, waits for it to become ready, then runs
the black-box conformance tests from ``api/conformance`` against
``CONFORMANCE_BASE_URL`` (default ``http://127.0.0.1:8000/v1``). The server
is shut down when the suite finishes (or on failure).

Usage::

    uv run python scripts/conformance_py.py
    CONFORMANCE_TOKEN=test-token uv run python scripts/conformance_py.py
    CONFORMANCE_BASE_URL=http://127.0.0.1:9000/v1 uv run python scripts/conformance_py.py

Exits with the conformance suite's exit code.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import urlopen

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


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
    from aodev_core.domain import BackendConfig
    from aodev_core.runtime import SystemClock, Uuid4IdGenerator
    from aodev_server.api.app import create_app
    from aodev_server.config import load_server_settings
    from aodev_server.conformance_backend import ConformanceBackend, PermissiveToolRegistry
    from aodev_store import InMemorySessionStore

    port = int(sys.argv[2])
    settings = load_server_settings(
        None, host="127.0.0.1", port=port, token_env="CONFORMANCE_TOKEN"
    )
    store = InMemorySessionStore()
    app = create_app(
        settings=settings,
        backends={"conformance": ConformanceBackend()},
        backend_configs={"conformance": BackendConfig(id="conformance", kind="stub")},
        store=store,
        turn_store=store,
        tools=PermissiveToolRegistry(),
        clock=SystemClock(),
        ids=Uuid4IdGenerator(),
    )
    uvicorn.run(app, host=settings.host, port=port, log_level="warning")


def main() -> int:
    base_url = os.environ.get("CONFORMANCE_BASE_URL", "http://127.0.0.1:8000/v1")
    address = urlsplit(base_url)
    if address.scheme != "http" or address.hostname != "127.0.0.1" or address.port is None:
        raise ValueError("CONFORMANCE_BASE_URL must use http://127.0.0.1 with an explicit port")
    port = str(address.port)

    env = dict(os.environ)
    env["AODEV_LOG_FILE"] = env.get("AODEV_LOG_FILE", "logs/aodev-conformance.log")
    env["AODEV_LOG_LEVEL"] = env.get("AODEV_LOG_LEVEL", "INFO")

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
    server = subprocess.Popen(
        ["uv", "run", *command],
        cwd=ROOT,
        env=env,
    )

    try:
        _wait_for_server(base_url)
        print(f"conformance-py: server ready at {base_url}", flush=True)

        result = subprocess.run(
            [
                "uv",
                "run",
                "--package",
                "aodev-conformance",
                "pytest",
                "api/conformance",
            ],
            cwd=ROOT,
            env={**env, "CONFORMANCE_BASE_URL": base_url},
        )
        return result.returncode
    finally:
        print("conformance-py: shutting down server", flush=True)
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
