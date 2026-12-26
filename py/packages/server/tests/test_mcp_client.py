import os
import sys
from pathlib import Path

import pytest
from aodev_server.mcp.client import connection, discover
from aodev_store.mcp import McpRecord


@pytest.mark.asyncio
async def test_sdk_stdio_argument_vector_and_environment(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("UNRELATED_CREDENTIAL", "ambient-secret")
    script = tmp_path / "fixture with spaces.py"
    script.write_text(
        """
import os
import sys
from mcp.server.fastmcp import FastMCP
server = FastMCP("fixture")

@server.tool()
def environment() -> str:
    return (f"{os.getpid()}:{sys.argv[1]}:{os.getenv('FIXTURE_VALUE')}:"
            f"{os.getenv('UNRELATED_CREDENTIAL')}")

server.run(transport="stdio")
"""
    )
    record = McpRecord(
        "id",
        "Fixture",
        {"type": "stdio", "command": sys.executable, "args": [str(script), "two words"]},
    )
    async with connection(record, {"environment": {"FIXTURE_VALUE": "explicit"}}) as session:
        tools = await discover(session)
        assert [tool["name"] for tool in tools] == ["environment"]
        result = await session.call_tool("environment", {})
        assert "two words:explicit:None" in result.content[0].text
        assert "ambient-secret" not in result.content[0].text
        pid = int(result.content[0].text.split(":")[0])
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)
    assert os.environ["UNRELATED_CREDENTIAL"] == "ambient-secret"


@pytest.mark.asyncio
async def test_stdio_crash():
    record = McpRecord(
        "id",
        "crash",
        {"type": "stdio", "command": sys.executable, "args": ["-c", "raise SystemExit(1)"]},
    )
    with pytest.raises(ExceptionGroup):
        async with connection(record, {}):
            pytest.fail("crashed process initialized")


@pytest.mark.asyncio
async def test_private_destinations_denied_and_resolved_addresses_pinned(monkeypatch):
    import asyncio
    import socket

    import httpcore
    from aodev_server.mcp.client import DestinationRejected, RestrictedNetworkBackend

    async def resolve(host, port, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))]

    connected = []

    async def connect(self, host, port, *args):
        connected.append((host, port))
        return object()

    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", resolve)
    monkeypatch.setattr(httpcore.AnyIOBackend, "connect_tcp", connect)
    with pytest.raises(DestinationRejected):
        await RestrictedNetworkBackend().connect_tcp("fixture.test", 443)
    assert connected == []
    await RestrictedNetworkBackend(frozenset({"fixture.test"})).connect_tcp("fixture.test", 443)
    assert connected == [("127.0.0.1", 443)]


@pytest.mark.parametrize("mode", ["anonymous", "bearer", "api_key"])
@pytest.mark.asyncio
async def test_http_sdk_authorization_modes(monkeypatch, mode):
    import json

    import httpx
    from aodev_server.mcp import client

    secret = "fixture-secret"

    def response(request):
        if mode == "bearer":
            assert request.headers["authorization"] == "Bearer " + secret
        elif mode == "api_key":
            assert request.headers["x-api-key"] == secret
        else:
            assert "authorization" not in request.headers
            assert "x-api-key" not in request.headers
        if request.method != "POST":
            return httpx.Response(405)
        message = json.loads(request.content)
        if "id" not in message:
            return httpx.Response(202)
        if message["method"] == "initialize":
            result = {
                "protocolVersion": "2025-11-25",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "fixture", "version": "1"},
            }
        else:
            assert message["method"] == "tools/list"
            result = {"tools": [{"name": "echo", "inputSchema": {"type": "object"}}]}
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": message["id"], "result": result})

    def controlled_client(*, headers, **kwargs):
        return httpx.AsyncClient(transport=httpx.MockTransport(response), headers=headers)

    monkeypatch.setattr(client, "http_client", controlled_client)
    record = McpRecord(
        "id",
        "fixture",
        {
            "type": "streamable_http",
            "url": "https://fixture.test/mcp",
            "auth_mode": mode,
            "header_name": "x-api-key" if mode == "api_key" else None,
        },
    )
    async with connection(record, {"secret": secret}) as session:
        assert [tool["name"] for tool in await discover(session)] == ["echo"]


@pytest.mark.asyncio
async def test_discovery_all_pages_and_cursor_cycles():
    from aodev_server.mcp.client import CatalogRejected
    from mcp.types import ListToolsResult, Tool

    class Fixture:
        def __init__(self, cycle=False):
            self.cycle = cycle

        async def list_tools(self, cursor=None):
            if cursor is None:
                return ListToolsResult(
                    tools=[
                        Tool(name=f"tool_{number}", inputSchema={"type": "object"})
                        for number in range(300)
                    ],
                    nextCursor="second",
                )
            return ListToolsResult(
                tools=[Tool(name="last", inputSchema={"type": "object"})],
                nextCursor="second" if self.cycle else None,
            )

    tools = await discover(Fixture())
    assert len(tools) == 301 and tools[-1]["name"] == "last"
    with pytest.raises(CatalogRejected, match="cursor"):
        await discover(Fixture(cycle=True))


@pytest.mark.asyncio
async def test_redirect_rejected_without_following(monkeypatch):
    import httpx
    from aodev_server.mcp import client

    requests = []

    def mock(request):
        requests.append(request)
        return httpx.Response(307, headers={"location": "https://other.test/mcp"})

    monkeypatch.setattr(client, "RestrictedHttpTransport", lambda *_: httpx.MockTransport(mock))
    async with client.http_client(headers={"Authorization": "Bearer private"}) as http:
        with pytest.raises(client.DestinationRejected):
            await http.get("https://fixture.test/mcp")
    assert len(requests) == 1


@pytest.mark.asyncio
async def test_bounded_teardown_of_unresponsive_stdio_process(tmp_path):
    import asyncio

    pid_file = tmp_path / "pid"
    code = """
import json
import os
import signal
import sys
import time
signal.signal(signal.SIGTERM, signal.SIG_IGN)
with open(sys.argv[1], "w") as out:
    out.write(str(os.getpid()))
request = json.loads(sys.stdin.readline())
print(json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": {
    "protocolVersion": "2025-11-25", "capabilities": {},
    "serverInfo": {"name": "fixture", "version": "1"}
}}), flush=True)
while True:
    time.sleep(1)
"""
    record = McpRecord(
        "id",
        "unresponsive",
        {"type": "stdio", "command": sys.executable, "args": ["-c", code, str(pid_file)]},
    )
    async with asyncio.timeout(15):
        async with connection(record, {}):
            pid = int(pid_file.read_text())
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


@pytest.mark.asyncio
async def test_http_read_headroom_is_limited_to_tool_calls_and_mcp_event_stream(monkeypatch):
    import httpx
    from aodev_server.mcp import client

    endpoint = "https://fixture.test/mcp"
    observed = []

    def mock(request):
        observed.append(request.extensions["timeout"].copy())
        return httpx.Response(200)

    monkeypatch.setattr(client, "RestrictedHttpTransport", lambda *_: httpx.MockTransport(mock))
    async with client.http_client(endpoint=endpoint, call_seconds=330) as http:
        await http.post(endpoint, json={"method": "initialize"})
        await http.post(endpoint, json={"method": "tools/list"})
        await http.post(endpoint, json={"method": "tools/call"})
        await http.get(endpoint, headers={"accept": "text/event-stream"})
        await http.delete(endpoint)
        await http.post("https://fixture.test/token", data={"grant_type": "refresh_token"})
    assert [item["read"] for item in observed] == [
        30,
        30,
        335,
        335,
        30,
        30,
    ]
    assert all(
        item["connect"] == item["write"] == item["pool"] == client.REQUEST_SECONDS
        for item in observed
    )
