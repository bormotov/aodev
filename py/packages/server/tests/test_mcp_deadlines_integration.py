"""Run silent MCP calls through real SDK stdio and TLS Streamable HTTP clients."""

from __future__ import annotations

import asyncio
import os
import socket
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
import uvicorn
from aodev_core.domain import ToolCall
from aodev_core.errors import ToolExecutionError
from aodev_core.runtime import SystemClock, Uuid4IdGenerator
from aodev_server.integrations import IntegrationCredentials
from aodev_server.mcp.runtime import STATE_LOSS_NOTICE
from aodev_server.mcp.service import McpIntegrationService
from aodev_store import SqliteSessionStore
from mcp.server.fastmcp import FastMCP

FIXTURE_SCRIPT = Path(__file__).resolve()
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("AODEV_TEST_MCP_DEADLINES") != "1",
        reason="Set AODEV_TEST_MCP_DEADLINES=1 to run real MCP deadline checks",
    ),
]


def silent_server(submissions: Path) -> FastMCP:
    server = FastMCP("silent-deadline-fixture", stateless_http=True, json_response=True)

    @server.tool(structured_output=False)
    async def wait_for_result(seconds: int, marker: str) -> str:
        with submissions.open("a", encoding="utf-8") as output:
            output.write(marker + "\n")
        await asyncio.sleep(seconds)
        return marker

    return server


@asynccontextmanager
async def http_endpoint(tmp_path: Path, submissions: Path, monkeypatch) -> AsyncIterator[str]:
    key = tmp_path / "key.pem"
    cert = tmp_path / "cert.pem"
    openssl = await asyncio.create_subprocess_exec(
        "openssl",
        "req",
        "-x509",
        "-newkey",
        "rsa:2048",
        "-nodes",
        "-days",
        "1",
        "-subj",
        "/CN=localhost",
        "-addext",
        "subjectAltName=DNS:localhost",
        "-keyout",
        str(key),
        "-out",
        str(cert),
        stderr=asyncio.subprocess.DEVNULL,
    )
    assert await openssl.wait() == 0
    monkeypatch.setenv("SSL_CERT_FILE", str(cert))
    monkeypatch.setenv("AODEV_MCP_TRUSTED_HOSTS", "localhost")
    app = silent_server(submissions).streamable_http_app()
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            ssl_certfile=str(cert),
            ssl_keyfile=str(key),
            log_level="error",
            timeout_graceful_shutdown=3,
        )
    )
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        serving = asyncio.create_task(server.serve(sockets=[listener]))
        try:
            async with asyncio.timeout(5):
                while not server.started:
                    if serving.done():
                        serving.result()
                        raise RuntimeError("The HTTPS fixture exited during startup")
                    await asyncio.sleep(0.01)
            yield f"https://localhost:{port}/mcp"
        finally:
            server.should_exit = True
            await asyncio.wait_for(serving, timeout=6)


async def verify_silent_calls(tmp_path: Path, submissions: Path, transport: dict) -> None:
    store = SqliteSessionStore(tmp_path / "sessions.db")
    service = McpIntegrationService(
        store, IntegrationCredentials(None), Uuid4IdGenerator(), clock=SystemClock()
    )
    try:
        connection = await service.create(
            {"name": "Silent fixture", "transport": transport, "idle_timeout_seconds": 1}
        )
        assert connection["call_timeout_seconds"] == 330
        (contribution,) = await service.runtime.contributions("session", (connection["id"],))
        (entry,) = contribution.tools
        tool = entry.tool

        async def invoke(seconds: int, marker: str):
            return await tool.invoke(
                ToolCall(marker, tool.spec.name, {"seconds": seconds, "marker": marker})
            )

        result = await asyncio.wait_for(invoke(45, "quiet"), timeout=55)
        assert result.content == "quiet"
        await service.patch(connection["id"], {"call_timeout_seconds": 1})
        with pytest.raises(ToolExecutionError, match="aodev deadline of 1 second") as error:
            await asyncio.wait_for(invoke(2, "expires"), timeout=5)
        assert "side effects may already have occurred" in str(error.value)
        recovered = await asyncio.wait_for(invoke(0, "next"), timeout=5)
        assert recovered.content == f"{STATE_LOSS_NOTICE}\nnext"
        submitted = await asyncio.to_thread(submissions.read_text, encoding="utf-8")
        assert submitted.splitlines() == ["quiet", "expires", "next"]
    finally:
        await service.close()
        await store.aclose()


async def test_silent_mcp_stdio_calls(tmp_path):
    submissions = tmp_path / "submissions.log"
    await verify_silent_calls(
        tmp_path,
        submissions,
        {
            "type": "stdio",
            "command": sys.executable,
            "args": [str(FIXTURE_SCRIPT), str(submissions)],
        },
    )


async def test_silent_mcp_streamable_http_calls(tmp_path, monkeypatch):
    submissions = tmp_path / "submissions.log"
    async with http_endpoint(tmp_path, submissions, monkeypatch) as url:
        await verify_silent_calls(
            tmp_path, submissions, {"type": "streamable_http", "url": url, "auth_mode": "anonymous"}
        )


if __name__ == "__main__":
    silent_server(Path(sys.argv[1])).run(transport="stdio")
