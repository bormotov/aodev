"""Short-lived MCP SDK connections and destination-restricted HTTP transport."""

from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import os
import socket
import ssl
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Any

import anyio
import httpcore
import httpx
from aodev_store.mcp import McpRecord
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client

from aodev_server.mcp.service import origin

REQUEST_SECONDS = 30
CALL_READ_HEADROOM_SECONDS = 5
MAX_CATALOG_BYTES = 8 * 1024 * 1024

# SDK diagnostic messages can contain remote data, OAuth responses and invalid
# JSON-RPC inputs. The service reports bounded generic failure descriptions.
for module in (
    "mcp.client.stdio",
    "mcp.client.streamable_http",
    "mcp.client.auth.oauth2",
    "mcp.shared.session",
):
    logging.getLogger(module).disabled = True


class DestinationRejected(RuntimeError):
    pass


class AuthorizationRequired(RuntimeError):
    pass


class CatalogRejected(RuntimeError):
    pass


async def resolved_addresses(
    host: str, port: int, trusted_hosts: frozenset[str]
) -> tuple[str, ...]:
    records = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    addresses = tuple(dict.fromkeys(record[4][0] for record in records))
    if not addresses or (
        host.lower() not in trusted_hosts
        and any(
            not ipaddress.ip_address(address).is_global
            or ipaddress.ip_address(address).is_multicast
            for address in addresses
        )
    ):
        raise DestinationRejected("MCP destination is not permitted")
    return addresses


async def validate_destination(url: str, trusted_hosts: frozenset[str]) -> None:
    host, port = origin(url)
    await resolved_addresses(host, port, trusted_hosts)


class RestrictedNetworkBackend(httpcore.AnyIOBackend):
    """Resolve and connect to a checked IP, retaining the HTTP origin for TLS."""

    def __init__(self, trusted_hosts: frozenset[str] = frozenset()):
        self.trusted_hosts = trusted_hosts

    async def connect_tcp(
        self,
        host,
        port,
        timeout=None,  # noqa: ASYNC109 - httpcore interface
        local_address=None,
        socket_options=None,
    ):
        addresses = await resolved_addresses(host, port, self.trusted_hosts)
        last_error = None
        for address in addresses:
            try:
                return await super().connect_tcp(
                    address, port, timeout, local_address, socket_options
                )
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as exc:
                last_error = exc
        assert last_error is not None
        raise last_error


class _PoolStream(httpx.AsyncByteStream):
    def __init__(self, stream):
        self.stream = stream

    async def __aiter__(self):
        async for data in self.stream:
            yield data

    async def aclose(self):
        await self.stream.aclose()


class RestrictedHttpTransport(httpx.AsyncBaseTransport):
    def __init__(self, trusted_hosts: frozenset[str] = frozenset()):
        self.pool = httpcore.AsyncConnectionPool(
            ssl_context=ssl.create_default_context(),
            network_backend=RestrictedNetworkBackend(trusted_hosts),
        )

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        origin(str(request.url))
        response = await self.pool.handle_async_request(
            httpcore.Request(
                request.method,
                httpcore.URL(
                    scheme=request.url.raw_scheme,
                    host=request.url.raw_host,
                    port=request.url.port,
                    target=request.url.raw_path,
                ),
                headers=request.headers.raw,
                content=request.stream,
                extensions=request.extensions,
            )
        )
        return httpx.Response(
            response.status,
            headers=response.headers,
            stream=_PoolStream(response.stream),
            extensions=response.extensions,
        )

    async def aclose(self):
        await self.pool.aclose()


def http_client(
    *,
    headers=None,
    auth=None,
    trusted_hosts=frozenset(),
    endpoint: str | None = None,
    call_seconds: float | None = None,
) -> httpx.AsyncClient:
    async def reject_redirect(response: httpx.Response):
        if 300 <= response.status_code < 400:
            raise DestinationRejected("MCP redirects are not permitted")

    event_hooks = {"response": [reject_redirect]}
    if endpoint is not None and call_seconds is not None:
        mcp_url = httpx.URL(endpoint)
        call_read = max(REQUEST_SECONDS, call_seconds + CALL_READ_HEADROOM_SECONDS)

        async def set_call_read_timeout(request: httpx.Request) -> None:
            if request.url != mcp_url:
                return
            if request.method == "POST":
                try:
                    body = json.loads(request.content)
                except (ValueError, httpx.RequestNotRead):
                    return
                if not isinstance(body, dict) or body.get("method") != "tools/call":
                    return
            elif request.method != "GET" or "text/event-stream" not in request.headers.get(
                "accept", ""
            ):
                return
            request.extensions["timeout"]["read"] = call_read

        event_hooks["request"] = [set_call_read_timeout]

    return httpx.AsyncClient(
        transport=RestrictedHttpTransport(trusted_hosts),
        headers=headers,
        auth=auth,
        follow_redirects=False,
        trust_env=False,
        timeout=httpx.Timeout(REQUEST_SECONDS),
        event_hooks=event_hooks,
    )


@asynccontextmanager
async def connection(
    record: McpRecord,
    secrets: dict[str, Any],
    *,
    auth=None,
    trusted_hosts=frozenset(),
    request_seconds=REQUEST_SECONDS,
    call_seconds: float | None = None,
) -> AsyncIterator[ClientSession]:
    transport = record.transport
    timeout = timedelta(seconds=request_seconds)
    if transport["type"] == "stdio":
        parameters = StdioServerParameters(
            command=transport["command"],
            args=transport["args"],
            env=secrets.get("environment", {}),
        )
        stderr = await asyncio.to_thread(open, os.devnull, "w")
        with stderr:
            async with stdio_client(parameters, errlog=stderr) as (read, write):
                async with ClientSession(read, write, read_timeout_seconds=timeout) as session:
                    await session.initialize()
                    yield session
        return
    mode = transport["auth_mode"]
    headers = {}
    if mode in {"bearer", "api_key"}:
        token = secrets.get("secret")
        if not token:
            raise AuthorizationRequired()
        if mode == "bearer":
            headers["Authorization"] = f"Bearer {token}"
        else:
            headers[transport["header_name"]] = token
    if mode == "oauth" and auth is None:
        raise AuthorizationRequired()
    async with http_client(
        headers=headers,
        auth=auth,
        trusted_hosts=trusted_hosts,
        endpoint=transport["url"],
        call_seconds=call_seconds,
    ) as client:
        async with streamable_http_client(transport["url"], http_client=client) as (read, write, _):
            async with ClientSession(read, write, read_timeout_seconds=timeout) as session:
                await session.initialize()
                yield session


async def discover(session: ClientSession) -> tuple[dict[str, Any], ...]:
    """Publish only complete, bounded snapshots and reject cursor cycles."""
    cursor = None
    cursors = set()
    names = set()
    tools = []
    size = 0
    with anyio.fail_after(REQUEST_SECONDS):
        while True:
            page = await session.list_tools(cursor=cursor)
            for tool in page.tools:
                if tool.name in names:
                    raise CatalogRejected("Duplicate tool name")
                names.add(tool.name)
                size += len(tool.model_dump_json().encode())
                if size > MAX_CATALOG_BYTES:
                    raise CatalogRejected("MCP catalog exceeds byte limit")
                tools.append(
                    {
                        "name": tool.name,
                        "description": tool.description,
                        "input_schema": tool.inputSchema,
                    }
                )
            cursor = page.nextCursor
            if cursor is None:
                return tuple(tools)
            if cursor in cursors:
                raise CatalogRejected("MCP catalog repeated a cursor")
            cursors.add(cursor)
