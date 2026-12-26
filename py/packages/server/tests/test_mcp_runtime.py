"""Runtime behavior for lazy MCP sessions, lifecycle, tools and results."""

from __future__ import annotations

import asyncio
import io
import json
import os
import re
import sys
import time
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from aodev_core.authors import TOOL_KIND, local_human_author, tool_author_id
from aodev_core.domain import (
    AgentConfig,
    Author,
    Skill,
    SkillContext,
    TextPart,
    ToolCall,
    UserMessage,
)
from aodev_core.error_reporting import (
    disable_server_error_reporting,
    enable_server_error_reporting,
    report_server_error,
)
from aodev_core.errors import ToolExecutionError
from aodev_core.runtime import Uuid4IdGenerator
from aodev_core.tools import ToolRegistry
from aodev_inference import StubInferenceBackend
from aodev_server.composition import resolve_turn_capabilities
from aodev_server.integrations import (
    CombinedIntegrationProvider,
    IntegrationCredentials,
    IntegrationService,
)
from aodev_server.mcp import client as mcp_client
from aodev_server.mcp import runtime as mcp_runtime
from aodev_server.mcp.runtime import (
    MAX_DIAGNOSTIC_CHARS,
    MAX_RESULT_BYTES,
    STATE_LOSS_NOTICE,
    McpTool,
    mcp_tool_alias,
    normalize_call_result,
    safe_mcp_diagnostic,
)
from aodev_server.mcp.service import McpIntegrationService
from aodev_store import SqliteSessionStore
from loguru import logger
from mcp import types as mcp_types
from mcp.shared.exceptions import McpError


def test_safe_mcp_diagnostic_is_bounded_and_rejects_unsafe_text():
    def result(*parts):
        return mcp_runtime.mcp_types.CallToolResult(
            isError=True,
            content=[mcp_runtime.mcp_types.TextContent(type="text", text=part) for part in parts],
        )

    noisy = result(
        "WARNING: startup\n" * 80,
        "ModuleNotFoundError: No module named 'encodings'\nTraceback (fixture omitted)",
    )
    assert safe_mcp_diagnostic(noisy) == "ModuleNotFoundError: No module named 'encodings'"
    multibyte = result(
        "Предупреждение: проверка сцены завершена",
        "ModuleNotFoundError: No module named 'encodings'",
    )
    assert safe_mcp_diagnostic(multibyte) == "ModuleNotFoundError: No module named 'encodings'"
    assert (
        safe_mcp_diagnostic(
            result("ModuleNotFoundError: No module named 'encodings'", "token=split-secret"),
            ("split-secret",),
        )
        is None
    )
    assert (
        safe_mcp_diagnostic(
            result("ModuleNotFoundError: No module named 'encodings' secret-", "value follows"),
            ("secret-value",),
        )
        is None
    )
    assert safe_mcp_diagnostic(result("FileNotFoundError: /private/scene.blend")) is None
    assert safe_mcp_diagnostic(result("Please run open /tmp/item.blend")) is None
    assert (
        safe_mcp_diagnostic(result("ModuleNotFoundError: No module named 'encodings'\x00")) is None
    )
    assert MAX_DIAGNOSTIC_CHARS == 500


def test_safe_mcp_diagnostic_ignores_structured_and_malformed_blocks():
    class Broken:
        @property
        def content(self):
            raise RuntimeError("untrusted extraction failure")

    structured = mcp_runtime.mcp_types.CallToolResult(
        isError=True,
        content=[],
        structuredContent={"message": "ModuleNotFoundError: No module named 'x'"},
    )
    assert safe_mcp_diagnostic(Broken()) is None
    assert safe_mcp_diagnostic(structured) is None


def test_mcp_error_report_is_one_sanitized_physical_line():
    stream = io.StringIO()
    sink_id = logger.add(stream, level="DEBUG", format="{level} {message}")
    enable_server_error_reporting()
    try:
        assert report_server_error(
            "mcp",
            "runtime_tool",
            kind="tool_error",
            diagnostic=(
                "connection=fixture-connection tool=mcp_fixture_fail call_id=fixture-call "
                "cause=ModuleNotFoundError: No module named 'encodings'"
            ),
        )
    finally:
        disable_server_error_reporting()
        logger.remove(sink_id)
    lines = stream.getvalue().splitlines()
    assert len(lines) == 1
    assert "fixture-connection" in lines[0]
    assert "mcp_fixture_fail" in lines[0]
    assert "fixture-call" in lines[0]
    assert "encodings" in lines[0]


class FakeClock:
    def __init__(self) -> None:
        self._now = datetime(2026, 1, 1, tzinfo=UTC)

    def now(self) -> datetime:
        return self._now

    def advance(self, seconds: float) -> None:
        self._now += timedelta(seconds=seconds)


class FakeSession:
    def __init__(self, record, generation: int, harness: FakeHarness) -> None:
        self.record = record
        self.generation = generation
        self.harness = harness
        self.calls: list[tuple[str, dict]] = []
        self.read_timeouts: list[timedelta] = []
        self.closed = False
        self.closed_event = asyncio.Event()

    async def call_tool(
        self, name: str, arguments: dict, *, read_timeout_seconds: timedelta
    ) -> mcp_types.CallToolResult:
        self.calls.append((name, dict(arguments)))
        self.read_timeouts.append(read_timeout_seconds)
        return await self.harness.call(self, name, arguments)


class FakeHarness:
    def __init__(self) -> None:
        self.catalogs: dict[str, tuple[dict, ...]] = {}
        self.opens: list[str] = []
        self.sessions: list[FakeSession] = []
        self.open_count = 0
        self.close_count = 0
        self.opened_event = asyncio.Event()
        self.open_gate: asyncio.Event | None = None
        self.fail_ids: set[str] = set()
        self.discover_error: BaseException | None = None
        self.call_handler = None

    def install(self, monkeypatch) -> None:
        monkeypatch.setattr(mcp_client, "connection", self.connection)
        monkeypatch.setattr(mcp_client, "discover", self.discover)

    @asynccontextmanager
    async def connection(self, record, secrets, **kwargs):
        self.open_count += 1
        self.opens.append(record.id)
        if record.id in self.fail_ids:
            raise RuntimeError("private upstream connection failure")
        session = FakeSession(record, self.open_count, self)
        self.sessions.append(session)
        self.opened_event.set()
        if self.open_gate is not None:
            await self.open_gate.wait()
        try:
            yield session
        finally:
            session.closed = True
            self.close_count += 1
            session.closed_event.set()

    async def discover(self, session: FakeSession):
        if self.discover_error is not None:
            raise self.discover_error
        return tuple(self.catalogs.get(session.record.id, ()))

    async def call(self, session: FakeSession, name: str, arguments: dict):
        if self.call_handler is not None:
            result = self.call_handler(session, name, arguments)
            if asyncio.iscoroutine(result):
                result = await result
            return result
        return mcp_types.CallToolResult(
            content=[
                mcp_types.TextContent(
                    type="text",
                    text=f"{session.generation}:{name}:{arguments.get('raw', '')}",
                )
            ]
        )


@pytest.fixture
def fake(monkeypatch):
    harness = FakeHarness()
    harness.install(monkeypatch)
    return harness


async def make_service(tmp_path: Path, clock: FakeClock | None = None):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    clock = clock or FakeClock()
    service = McpIntegrationService(
        store, IntegrationCredentials(None), Uuid4IdGenerator(), clock=clock
    )
    return store, service, clock


TOOL_SCHEMA = {
    "type": "object",
    "properties": {"raw": {"type": "string"}},
    "required": ["raw"],
}


def catalog(*tools: tuple[str, dict]) -> tuple[dict, ...]:
    return tuple(
        {
            "name": name,
            "description": f"{name} description",
            "input_schema": schema,
        }
        for name, schema in tools
    )


async def wait_closed(session: FakeSession, seconds: float = 2.0) -> None:
    await asyncio.wait_for(session.closed_event.wait(), seconds)


async def create_connection(
    service: McpIntegrationService,
    *,
    name: str = "Fixture",
    command: str = "/fake/mcp",
    args: list[str] | None = None,
    idle: int = 900,
    skill_id: str | None = None,
    transport: dict | None = None,
) -> str:
    body = {
        "name": name,
        "transport": transport or {"type": "stdio", "command": command, "args": args or []},
        "idle_timeout_seconds": idle,
    }
    if skill_id is not None:
        body["skill_id"] = skill_id
    return (await service.create(body))["id"]


def tool_from(contribution, remote_name: str) -> McpTool:
    entry = next(item for item in contribution.tools if item.operation_key == remote_name)
    assert isinstance(entry.tool, McpTool)
    return entry.tool


async def test_lazy_discovery_reuses_connections_and_isolates_sessions(tmp_path, fake):
    store, service, _ = await make_service(tmp_path)
    try:
        integration = await create_connection(service)
        fake.catalogs[integration] = catalog(("counter", TOOL_SCHEMA))
        assert fake.open_count == 0

        assert await service.runtime.contributions("unselected", ()) == ()
        assert fake.open_count == 0

        first = await service.runtime.contributions("session-1", (integration,))
        assert fake.open_count == 1
        assert len(first) == 1
        alias = mcp_tool_alias(integration, "counter")
        assert first[0].tools[0].tool.spec.name == alias
        assert first[0].tools[0].operation_key == "counter"
        assert first[0].tools[0].tool.spec.parameters == TOOL_SCHEMA

        cached = await service.runtime.contributions("session-1", (integration,))
        assert fake.open_count == 1
        result = await tool_from(cached[0], "counter").invoke(ToolCall("c1", alias, {"raw": "a"}))
        assert result.content == "1:counter:a"
        result = await tool_from(cached[0], "counter").invoke(ToolCall("c2", alias, {"raw": "b"}))
        assert fake.open_count == 1
        assert result.content == "1:counter:b"

        other = await service.runtime.contributions("session-2", (integration,))
        assert fake.open_count == 1  # cached snapshot needs no connection to prepare
        result = await tool_from(other[0], "counter").invoke(ToolCall("c3", alias, {"raw": "a"}))
        assert result.content == "2:counter:a"
        result = await tool_from(cached[0], "counter").invoke(ToolCall("c4", alias, {"raw": "c"}))
        assert fake.open_count == 2
        assert result.content == "1:counter:c"

        record = await store.get_mcp_integration(integration)
        assert record.status == "ready"
        assert record.snapshot == fake.catalogs[integration]
        assert record.snapshot_revision == record.revision
    finally:
        await service.close()
        await store.aclose()


async def test_concurrent_first_use_opens_one_connection(tmp_path, fake):
    store, service, _ = await make_service(tmp_path)
    try:
        integration = await create_connection(service)
        fake.catalogs[integration] = catalog(("counter", TOOL_SCHEMA))
        fake.open_gate = asyncio.Event()
        first = asyncio.create_task(service.runtime.contributions("session", (integration,)))
        await asyncio.wait_for(fake.opened_event.wait(), 2)
        assert fake.open_count == 1
        second = asyncio.create_task(service.runtime.contributions("session", (integration,)))
        await asyncio.sleep(0.05)
        fake.open_gate.set()
        left, right = await asyncio.gather(first, second)
        assert fake.open_count == 1
        assert len(left) == 1 and len(right) == 1
    finally:
        await service.close()
        await store.aclose()


async def test_unavailable_discovery_is_isolated_and_unselected_skipped(tmp_path, fake):
    store, service, _ = await make_service(tmp_path)
    try:
        good = await create_connection(service, name="Good")
        broken = await create_connection(service, name="Broken")
        unselected = await create_connection(service, name="Unselected")
        fake.catalogs[good] = catalog(("counter", TOOL_SCHEMA))
        fake.fail_ids.add(broken)
        result = await service.runtime.contributions("session", (broken, good))
        assert [item.id for item in result] == [good]
        assert fake.opens == [broken, good]
        assert unselected not in fake.opens
        record = await store.get_mcp_integration(broken)
        assert record.status == "unavailable"
        assert "private upstream" not in (record.diagnostic or "")
        assert record.diagnostic == "MCP connection or discovery failed."
        assert (await service.view(record))["status"] == "unavailable"
    finally:
        await service.close()
        await store.aclose()


async def test_no_tool_backend_skips_mcp_connection_and_skill(tmp_path, fake):
    from test_wiring import NoToolsBackend

    store, service, _ = await make_service(tmp_path)
    try:
        integration = await create_connection(service, name="Guide")
        fake.catalogs[integration] = catalog(("counter", TOOL_SCHEMA))
        await service.patch(integration, {"skill_body": "Secret MCP instructions"})
        record = await store.get_mcp_integration(integration)
        assert record.skill_id is not None

        native = IntegrationService((), store, IntegrationCredentials(None))
        combined = CombinedIntegrationProvider(native, service)
        agent = AgentConfig("agent", "Agent", integration_ids=(integration,))
        resolved, tools = await resolve_turn_capabilities(
            agent,
            SkillContext(),
            NoToolsBackend(),
            ToolRegistry(),
            combined,
            session_id="session",
        )
        assert fake.open_count == 0
        assert resolved.skills == ()
        assert list(tools.specs()) == []
    finally:
        await service.close()
        await store.aclose()


async def test_auth_unavailable_marks_status_and_omits_contribution(tmp_path, fake):
    store, service, _ = await make_service(tmp_path)
    try:
        missing = await create_connection(
            service,
            name="Missing key",
            transport={
                "type": "streamable_http",
                "url": "https://example.test/mcp",
                "auth_mode": "bearer",
            },
        )
        assert await service.runtime.contributions("session", (missing,)) == ()
        record = await store.get_mcp_integration(missing)
        assert record.status == "authorization_required"
        assert record.diagnostic == "Authorization required."
        assert (await service.view(record))["status"] == "authorization_required"

        broken = await create_connection(service, name="Broken credential")
        fake.catalogs[broken] = catalog(("counter", TOOL_SCHEMA))
        await store.patch_mcp_integration(
            broken, lambda current: replace(current, credentials=b"invalid")
        )
        assert await service.runtime.contributions("session", (broken,)) == ()
        record = await store.get_mcp_integration(broken)
        assert record.status == "unavailable"
        assert record.diagnostic == "Credentials are unavailable."
        assert fake.open_count == 0
    finally:
        await service.close()
        await store.aclose()


async def test_idle_expiry_spares_active_call_and_reconnect_warns_once(tmp_path, fake):
    store, service, clock = await make_service(tmp_path)
    try:
        integration = await create_connection(service, idle=10)
        fake.catalogs[integration] = catalog(("counter", TOOL_SCHEMA))
        contribution = (await service.runtime.contributions("session", (integration,)))[0]
        tool = tool_from(contribution, "counter")
        alias = tool.spec.name
        first = await tool.invoke(ToolCall("c1", alias, {"raw": "a"}))
        assert first.content == "1:counter:a"
        session = fake.sessions[0]

        clock.advance(5)
        await asyncio.sleep(0.15)
        assert not session.closed

        clock.advance(6)
        await wait_closed(session)
        assert session.closed

        cached = (await service.runtime.contributions("session", (integration,)))[0]
        reconnected = tool_from(cached, "counter")
        result = await reconnected.invoke(ToolCall("c2", alias, {"raw": "b"}))
        assert result.content == f"{STATE_LOSS_NOTICE}\n2:counter:b"
        assert fake.open_count == 2
        again = await reconnected.invoke(ToolCall("c3", alias, {"raw": "c"}))
        assert again.content == "2:counter:c"
    finally:
        await service.close()
        await store.aclose()


async def test_in_flight_call_survives_idle_expiry_and_restarts_timer(tmp_path, fake):
    store, service, clock = await make_service(tmp_path)
    try:
        integration = await create_connection(service, idle=10)
        fake.catalogs[integration] = catalog(("slow", TOOL_SCHEMA))
        started = asyncio.Event()
        release = asyncio.Event()

        async def slow_call(session, name, arguments):
            started.set()
            await release.wait()
            return mcp_types.CallToolResult(
                content=[mcp_types.TextContent(type="text", text="completed")]
            )

        fake.call_handler = slow_call
        contribution = (await service.runtime.contributions("session", (integration,)))[0]
        tool = tool_from(contribution, "slow")
        pending = asyncio.create_task(tool.invoke(ToolCall("c1", tool.spec.name, {"raw": "long"})))
        await asyncio.wait_for(started.wait(), 2)
        session = fake.sessions[0]
        clock.advance(30)
        await asyncio.sleep(0.15)
        assert not session.closed
        release.set()
        result = await pending
        assert result.content == "completed"

        clock.advance(9)
        await asyncio.sleep(0.15)
        assert not session.closed
        clock.advance(2)
        await wait_closed(session)
    finally:
        await service.close()
        await store.aclose()


async def test_session_end_closes_only_its_connection_without_notice(tmp_path, fake):
    store, service, _ = await make_service(tmp_path)
    try:
        integration = await create_connection(service)
        fake.catalogs[integration] = catalog(("counter", TOOL_SCHEMA))
        first = (await service.runtime.contributions("one", (integration,)))[0]
        second = (await service.runtime.contributions("two", (integration,)))[0]
        one = tool_from(first, "counter")
        two = tool_from(second, "counter")
        await one.invoke(ToolCall("c1", one.spec.name, {"raw": "a"}))
        await two.invoke(ToolCall("c2", two.spec.name, {"raw": "b"}))
        session_one = next(item for item in fake.sessions if item.generation == 1)
        session_two = next(item for item in fake.sessions if item.generation == 2)

        await service.runtime.close_session("one")
        assert session_one.closed
        assert not session_two.closed
        result = await two.invoke(ToolCall("c3", two.spec.name, {"raw": "c"}))
        assert result.content == "2:counter:c"
        result = await one.invoke(ToolCall("c4", one.spec.name, {"raw": "d"}))
        assert result.content == "3:counter:d"
        assert fake.open_count == 3
    finally:
        await service.close()
        await store.aclose()


async def test_dangerous_edit_retires_connection_and_preserves_ordinary_edit(tmp_path, fake):
    store, service, _ = await make_service(tmp_path)
    try:
        integration = await create_connection(service, command="/first")
        fake.catalogs[integration] = catalog(("counter", TOOL_SCHEMA))
        contribution = (await service.runtime.contributions("session", (integration,)))[0]
        tool = tool_from(contribution, "counter")
        alias = tool.spec.name
        await tool.invoke(ToolCall("c1", alias, {"raw": "a"}))
        first_session = fake.sessions[0]

        renamed = await service.patch(integration, {"name": "Renamed"})
        assert renamed["name"] == "Renamed"
        assert fake.open_count == 1 and not first_session.closed
        result = await tool.invoke(ToolCall("c2", alias, {"raw": "b"}))
        assert result.content == "1:counter:b"

        await service.patch(
            integration,
            {"transport": {"type": "stdio", "command": "/second", "args": []}},
        )
        assert first_session.closed
        with pytest.raises(ToolExecutionError) as exc:
            await tool.invoke(ToolCall("c3", alias, {"raw": "c"}))
        assert "no longer authorized" in str(exc.value)

        refreshed = (await service.runtime.contributions("session", (integration,)))[0]
        fresh_tool = tool_from(refreshed, "counter")
        assert fresh_tool.spec.name == alias
        assert fake.open_count == 2
        result = await fresh_tool.invoke(ToolCall("c4", alias, {"raw": "d"}))
        assert result.content == f"{STATE_LOSS_NOTICE}\n2:counter:d"
    finally:
        await service.close()
        await store.aclose()


async def test_shutdown_closes_connections_and_runtime_stops_contributing(tmp_path, fake):
    store, service, _ = await make_service(tmp_path)
    try:
        integration = await create_connection(service)
        fake.catalogs[integration] = catalog(("counter", TOOL_SCHEMA))
        contributions = []
        for session_id in ("one", "two"):
            contribution = (await service.runtime.contributions(session_id, (integration,)))[0]
            contributions.append(contribution)
            await tool_from(contribution, "counter").invoke(
                ToolCall("c", mcp_tool_alias(integration, "counter"), {"raw": "x"})
            )
        assert len(fake.sessions) == 2
        await service.close()
        assert all(session.closed for session in fake.sessions)
        assert await service.runtime.contributions("one", (integration,)) == ()
        with pytest.raises(ToolExecutionError, match="shut down"):
            await tool_from(contributions[0], "counter").invoke(
                ToolCall("late", mcp_tool_alias(integration, "counter"), {"raw": "x"})
            )
        await service.close()
    finally:
        await store.aclose()


async def test_stdio_child_is_reaped_on_idle_expiry_and_reconnects(tmp_path):
    script = tmp_path / "pid fixture.py"
    script.write_text(
        """
import os
from mcp.server.fastmcp import FastMCP

server = FastMCP("pid-fixture")

@server.tool()
def pid() -> str:
    return str(os.getpid())

server.run(transport="stdio")
""",
        encoding="utf-8",
    )
    clock = FakeClock()
    store = SqliteSessionStore(tmp_path / "sessions.db")
    service = McpIntegrationService(
        store, IntegrationCredentials(None), Uuid4IdGenerator(), clock=clock
    )
    try:
        integration = await create_connection(
            service, name="Child", command=sys.executable, args=[str(script)], idle=5
        )
        contribution = (await service.runtime.contributions("session", (integration,)))[0]
        tool = tool_from(contribution, "pid")
        first = await tool.invoke(ToolCall("c1", tool.spec.name, {}))
        first_pid = int(first.content.splitlines()[0])
        os.kill(first_pid, 0)
        clock.advance(6)
        for _ in range(100):
            try:
                os.kill(first_pid, 0)
            except ProcessLookupError:
                break
            await asyncio.sleep(0.05)
        else:  # pragma: no cover - failure message
            pytest.fail("idle expiry left the stdio child running")

        cached = (await service.runtime.contributions("session", (integration,)))[0]
        reconnected = tool_from(cached, "pid")
        second = await reconnected.invoke(ToolCall("c2", reconnected.spec.name, {}))
        assert second.content.startswith(STATE_LOSS_NOTICE + "\n")
        second_pid = int(second.content.splitlines()[1])
        assert second_pid != first_pid
        await service.runtime.close_session("session")
        for _ in range(100):
            try:
                os.kill(second_pid, 0)
            except ProcessLookupError:
                break
            await asyncio.sleep(0.05)
        else:  # pragma: no cover - failure message
            pytest.fail("session end left the stdio child running")
    finally:
        await service.close()
        await store.aclose()


def test_alias_derivation_is_stable_bounded_and_collision_resistant():
    alias = mcp_tool_alias("connection-a", "tool.name")
    assert alias == mcp_tool_alias("connection-a", "tool.name")
    assert re.fullmatch(r"[A-Za-z0-9_-]{1,64}", alias)
    assert mcp_tool_alias("connection-b", "tool.name") != alias
    assert mcp_tool_alias("connection-a", "tool-name") != alias

    def prefix(value: str) -> str:
        return "_".join(value.split("_", 2)[:2])

    blender = mcp_tool_alias("connection-a", "execute_blender_code")
    blender_cli = mcp_tool_alias("connection-a", "execute_blender_code_for_cli")
    assert re.fullmatch(r"mcp_[0-9a-f]{8}_execute_blender_code", blender)
    assert blender_cli.endswith("_execute_blender_code_for_cli")
    assert prefix(blender) == prefix(blender_cli) == prefix(alias)
    assert prefix(mcp_tool_alias("connection-b", "execute_blender_code")) != prefix(blender)

    long_a = mcp_tool_alias("connection-a", "x" * 200)
    long_b = mcp_tool_alias("connection-a", "x" * 201)
    assert len(long_a) <= 64 and long_a != long_b
    assert prefix(long_a) == prefix(blender)
    assert len(mcp_tool_alias("connection-a", "  weird *** name  ")) <= 64


async def test_tool_mapping_authorship_renaming_and_schema_changes(tmp_path, fake):
    store, service, _ = await make_service(tmp_path)
    try:
        one = await create_connection(service, name="One")
        two = await create_connection(service, name="Two")
        fake.catalogs[one] = catalog(
            ("shared", TOOL_SCHEMA), ("a.b", TOOL_SCHEMA), ("a-b", TOOL_SCHEMA)
        )
        fake.catalogs[two] = catalog(("shared", TOOL_SCHEMA))
        native = IntegrationService((), store, IntegrationCredentials(None))
        combined = CombinedIntegrationProvider(native, service)
        agent = AgentConfig("agent", "Agent", integration_ids=(two, one))
        resolved, tools = await resolve_turn_capabilities(
            agent,
            SkillContext(),
            StubInferenceBackend(),
            ToolRegistry(),
            combined,
            session_id="session",
        )
        names = {spec.name for spec in tools.specs()}
        one_shared = mcp_tool_alias(one, "shared")
        two_shared = mcp_tool_alias(two, "shared")
        assert {
            one_shared,
            two_shared,
            mcp_tool_alias(one, "a.b"),
            mcp_tool_alias(one, "a-b"),
        } <= names
        assert len({one_shared, two_shared}) == 2
        assert tools.author_for(one_shared) == Author(
            kind=TOOL_KIND, id=tool_author_id("integration", one, "shared")
        )
        assert tools.author_for(two_shared) == Author(
            kind=TOOL_KIND, id=tool_author_id("integration", two, "shared")
        )
        assert tools.author_for(mcp_tool_alias(one, "a.b")) != tools.author_for(
            mcp_tool_alias(one, "a-b")
        )
        spec = next(spec for spec in tools.specs() if spec.name == one_shared)
        assert spec.parameters == TOOL_SCHEMA and spec.description == "shared description"
        assert resolved.skills == ()

        # Renaming the connection keeps aliases, schemas and authorship stable.
        opens_before_rename = fake.open_count
        await service.patch(one, {"name": "One renamed"})
        refreshed = (await service.runtime.contributions("session", (one,)))[0]
        renamed_tool = tool_from(refreshed, "shared")
        assert renamed_tool.spec.name == one_shared
        assert renamed_tool.spec.parameters == TOOL_SCHEMA
        result = await renamed_tool.invoke(ToolCall("c1", one_shared, {"raw": "a"}))
        assert result.content.endswith(":shared:a")
        assert fake.open_count == opens_before_rename
        session = next(item for item in fake.sessions if item.record.id == one)
        calls_before_change = list(session.calls)
        assert len(calls_before_change) == 1

        # Live schema changes reject the captured tool without submitting it.
        changed_schema = {
            "type": "object",
            "properties": {"raw": {"type": "string"}, "changed": {"type": "boolean"}},
            "required": ["raw"],
        }
        fake.catalogs[one] = catalog(("shared", changed_schema))
        with pytest.raises(ToolExecutionError) as exc:
            await renamed_tool.invoke(ToolCall("c2", one_shared, {"raw": "stale"}))
        assert "changed or disappeared" in str(exc.value)
        assert session.calls == calls_before_change
        updated = (await service.runtime.contributions("session", (one,)))[0]
        updated_tool = tool_from(updated, "shared")
        assert updated_tool.spec.name == one_shared
        assert updated_tool.spec.parameters == changed_schema
        result = await updated_tool.invoke(ToolCall("c3", one_shared, {"raw": "fresh"}))
        assert result.content.endswith(":shared:fresh")
        assert len(session.calls) == len(calls_before_change) + 1

        # A disappeared tool also fails safely on the next turn's snapshot.
        fake.catalogs[one] = ()
        with pytest.raises(ToolExecutionError) as exc:
            await updated_tool.invoke(ToolCall("c4", one_shared, {"raw": "gone"}))
        assert "changed or disappeared" in str(exc.value)
        assert len(session.calls) == len(calls_before_change) + 1
        empty = (await service.runtime.contributions("session", (one,)))[0]
        assert empty.tools == ()
    finally:
        await service.close()
        await store.aclose()


async def test_managed_skill_precedence_uses_direct_then_selection_order(tmp_path, fake):
    store, service, _ = await make_service(tmp_path)
    try:
        first_skill = await store.create_skill(
            Skill("skill-first", "Shared Guide", "First", "Body from first")
        )
        second_skill = await store.create_skill(
            Skill("skill-second", "Shared Guide", "Second", "Body from second")
        )
        direct_skill = await store.create_skill(
            Skill("skill-direct", "Shared Guide", "Direct", "Body from direct")
        )
        first = await create_connection(service, name="First", skill_id=first_skill.id)
        second = await create_connection(service, name="Second", skill_id=second_skill.id)
        fake.catalogs[first] = catalog(("first_tool", TOOL_SCHEMA))
        fake.catalogs[second] = catalog(("second_tool", TOOL_SCHEMA))
        native = IntegrationService((), store, IntegrationCredentials(None))
        combined = CombinedIntegrationProvider(native, service)

        async def resolve(integration_ids, skills=()):
            agent = AgentConfig(
                "agent",
                "Agent",
                integration_ids=integration_ids,
                skills=tuple(skills),
            )
            resolved, tools = await resolve_turn_capabilities(
                agent,
                SkillContext(),
                StubInferenceBackend(),
                ToolRegistry(),
                combined,
                session_id="session",
            )
            return resolved, {spec.name for spec in tools.specs()}

        resolved, tool_names = await resolve((second, first))
        assert [skill.id for skill in resolved.skills] == [second_skill.id]
        assert tool_names == {
            mcp_tool_alias(first, "first_tool"),
            mcp_tool_alias(second, "second_tool"),
        }

        resolved, _ = await resolve((first, second))
        assert [skill.id for skill in resolved.skills] == [first_skill.id]
        assert "Body from first" in resolved.skills[0].body

        resolved, _ = await resolve((second, first), (direct_skill,))
        assert [skill.id for skill in resolved.skills] == [direct_skill.id]
        assert "Body from direct" in resolved.skills[0].body

        resolved, tool_names = await resolve((first,))
        assert [skill.id for skill in resolved.skills] == [first_skill.id]
        assert tool_names == {mcp_tool_alias(first, "first_tool")}
    finally:
        await service.close()
        await store.aclose()


async def test_cancelled_call_releases_connection_and_warns_after_reconnect(tmp_path, fake):
    store, service, _ = await make_service(tmp_path)
    try:
        integration = await create_connection(service)
        fake.catalogs[integration] = catalog(("slow", TOOL_SCHEMA))
        started = asyncio.Event()

        async def hanging(session, name, arguments):
            started.set()
            await asyncio.Event().wait()

        fake.call_handler = hanging
        contribution = (await service.runtime.contributions("session", (integration,)))[0]
        tool = tool_from(contribution, "slow")
        pending = asyncio.create_task(
            tool.invoke(ToolCall("c1", tool.spec.name, {"raw": "cancel"}))
        )
        await asyncio.wait_for(started.wait(), 2)
        session = fake.sessions[0]
        pending.cancel()
        with pytest.raises(asyncio.CancelledError):
            await pending
        await wait_closed(session)

        fake.call_handler = None
        recovered = await tool.invoke(ToolCall("c2", tool.spec.name, {"raw": "ok"}))
        assert recovered.content == f"{STATE_LOSS_NOTICE}\n2:slow:ok"
        assert fake.open_count == 2
    finally:
        await service.close()
        await store.aclose()


async def test_configuration_retirement_drains_active_lease(tmp_path, fake):
    store, service, _ = await make_service(tmp_path)
    try:
        integration = await create_connection(service, command="/first")
        fake.catalogs[integration] = catalog(("mutate", TOOL_SCHEMA))
        started = asyncio.Event()
        release = asyncio.Event()

        async def active_call(session, name, arguments):
            started.set()
            await release.wait()
            return mcp_types.CallToolResult(
                content=[mcp_types.TextContent(type="text", text="finished")]
            )

        fake.call_handler = active_call
        contribution = (await service.runtime.contributions("session", (integration,)))[0]
        tool = tool_from(contribution, "mutate")
        pending = asyncio.create_task(
            tool.invoke(ToolCall("c1", tool.spec.name, {"raw": "mutate"}))
        )
        await asyncio.wait_for(started.wait(), 2)
        session = fake.sessions[0]
        editing = asyncio.create_task(
            service.patch(
                integration,
                {"transport": {"type": "stdio", "command": "/second", "args": []}},
            )
        )
        await asyncio.sleep(0.05)
        assert not session.closed
        release.set()
        result = await pending
        assert result.content == "finished"
        await editing
        assert session.closed
        with pytest.raises(ToolExecutionError, match="no longer authorized"):
            await tool.invoke(ToolCall("c2", tool.spec.name, {"raw": "late"}))
    finally:
        await service.close()
        await store.aclose()


async def test_skill_edit_preserves_captured_turn_and_next_turn_updates(tmp_path, fake):
    store, service, _ = await make_service(tmp_path)
    try:
        integration = await create_connection(service)
        fake.catalogs[integration] = catalog(("counter", TOOL_SCHEMA))
        await service.patch(integration, {"skill_body": "Before instructions"})
        before = (await service.runtime.contributions("session", (integration,)))[0]
        assert before.skill is not None
        assert before.skill.body == "Before instructions"
        opens = fake.open_count
        await service.patch(integration, {"skill_body": "After instructions"})
        assert before.skill.body == "Before instructions"
        after = (await service.runtime.contributions("session", (integration,)))[0]
        assert after.skill is not None and after.skill.body == "After instructions"
        assert tool_from(after, "counter").spec.name == tool_from(before, "counter").spec.name
        assert fake.open_count == opens
        result = await tool_from(before, "counter").invoke(
            ToolCall("c1", mcp_tool_alias(integration, "counter"), {"raw": "a"})
        )
        assert result.content == "1:counter:a"
    finally:
        await service.close()
        await store.aclose()


def test_result_normalization_mixed_media_structured_and_bounded():
    result = mcp_types.CallToolResult(
        content=[
            mcp_types.TextContent(type="text", text="plain text"),
            mcp_types.ImageContent(type="image", data="SECRET_IMAGE_BYTES", mimeType="image/png"),
            mcp_types.AudioContent(type="audio", data="SECRET_AUDIO", mimeType="audio/wav"),
            mcp_types.EmbeddedResource(
                type="resource",
                resource=mcp_types.BlobResourceContents(
                    uri="file:///tmp/a.bin",
                    blob="SECRET_BLOB",
                    mimeType="application/pdf",
                ),
            ),
            mcp_types.ResourceLink(
                type="resource_link", uri="file:///tmp/link", name="link", mimeType="text/plain"
            ),
            mcp_types.TextContent(type="text", text="last line"),
        ],
        structuredContent={"answer": 42, "items": [1, 2]},
    )
    normalized = normalize_call_result(result)
    assert normalized == (
        "plain text\n"
        "[image omitted: image/png]\n"
        "[audio omitted: audio/wav]\n"
        "[resource omitted: application/pdf]\n"
        "[resource link omitted: text/plain]\n"
        "last line\n"
        '{"answer":42,"items":[1,2]}'
    )
    for secret in ("SECRET_IMAGE_BYTES", "SECRET_AUDIO", "SECRET_BLOB"):
        assert secret not in normalized

    huge = mcp_types.CallToolResult(
        content=[mcp_types.TextContent(type="text", text="😀" * (MAX_RESULT_BYTES // 2))]
    )
    bounded = normalize_call_result(huge)
    assert len(bounded.encode("utf-8")) <= MAX_RESULT_BYTES
    assert bounded.endswith("[result truncated]")
    assert "😀" in bounded

    empty = normalize_call_result(
        mcp_types.CallToolResult(content=[], structuredContent={"large": "x" * MAX_RESULT_BYTES})
    )
    assert len(empty.encode("utf-8")) <= MAX_RESULT_BYTES
    assert empty.endswith("[result truncated]")
    invalid_mime = normalize_call_result(
        mcp_types.CallToolResult(
            content=[
                mcp_types.ImageContent(type="image", data="bytes", mimeType="not a mime type ")
            ]
        )
    )
    assert invalid_mime == "[image omitted: image/*]"


async def test_sanitized_failures_and_lost_reply_without_replay(tmp_path, fake, monkeypatch):
    store, service, _ = await make_service(tmp_path)
    try:
        integration = await create_connection(service)
        fake.catalogs[integration] = catalog(("mutate", TOOL_SCHEMA))
        contribution = (await service.runtime.contributions("session", (integration,)))[0]
        tool = tool_from(contribution, "mutate")
        alias = tool.spec.name
        session = fake.sessions[0]

        async def handler(current, name, arguments):
            raw = arguments.get("raw")
            if raw == "protocol":
                raise McpError(mcp_types.ErrorData(code=-32000, message="private protocol detail"))
            if raw == "tool_error":
                return mcp_types.CallToolResult(
                    isError=True,
                    content=[mcp_types.TextContent(type="text", text="private tool detail")],
                )
            if raw == "safe_error":
                return mcp_types.CallToolResult(
                    isError=True,
                    content=[
                        mcp_types.TextContent(
                            type="text",
                            text="ModuleNotFoundError: No module named 'encodings'",
                        )
                    ],
                )
            if raw == "lost":
                raise RuntimeError("private transport detail")
            return mcp_types.CallToolResult(content=[mcp_types.TextContent(type="text", text="ok")])

        fake.call_handler = handler
        reports = []
        monkeypatch.setattr(
            mcp_runtime,
            "report_server_error",
            lambda *args, **kwargs: reports.append((args, kwargs)),
        )
        with pytest.raises(ToolExecutionError) as exc:
            await tool.invoke(ToolCall("c1", alias, {"raw": "protocol"}))
        assert str(exc.value) == "The MCP server returned a protocol error for the call."
        assert "private protocol detail" not in str(exc.value)
        assert not session.closed
        assert (await tool.invoke(ToolCall("c2", alias, {"raw": "ok"}))).content == "ok"

        with pytest.raises(ToolExecutionError) as exc:
            await tool.invoke(ToolCall("c3", alias, {"raw": "tool_error"}))
        assert str(exc.value) == "The MCP tool reported an error."
        assert "private tool detail" not in str(exc.value)
        assert not session.closed

        reports.clear()
        with pytest.raises(ToolExecutionError) as exc:
            await tool.invoke(ToolCall("c4", alias, {"raw": "safe_error"}))
        assert "Untrusted tool output" in str(exc.value)
        assert "ModuleNotFoundError: No module named 'encodings'" in str(exc.value)
        assert not session.closed
        assert len(reports) == 1
        assert reports[0][1]["kind"] == "tool_error"
        assert "connection=" + integration in reports[0][1]["diagnostic"]
        assert "tool=" + alias in reports[0][1]["diagnostic"]
        assert "call_id=c4" in reports[0][1]["diagnostic"]
        assert "cause=ModuleNotFoundError" in reports[0][1]["diagnostic"]

        submissions = 0

        async def lost_handler(current, name, arguments):
            nonlocal submissions
            if arguments.get("raw") == "lost":
                submissions += 1
                raise RuntimeError("private transport detail")
            return await handler(current, name, arguments)

        fake.call_handler = lost_handler
        with pytest.raises(ToolExecutionError) as exc:
            await tool.invoke(ToolCall("c4", alias, {"raw": "lost"}))
        message = str(exc.value)
        assert "lost after the call was submitted" in message
        assert "completion is uncertain" in message and "not retried" in message
        assert "private transport detail" not in message
        assert submissions == 1
        await wait_closed(session)
        assert submissions == 1

        reconnected = await tool.invoke(ToolCall("c5", alias, {"raw": "ok"}))
        assert reconnected.content == f"{STATE_LOSS_NOTICE}\nok"
        assert fake.open_count == 2
        assert submissions == 1
    finally:
        await service.close()
        await store.aclose()


@pytest.mark.parametrize(
    "transport",
    [
        {"type": "stdio", "command": "/fixture", "args": []},
        {"type": "streamable_http", "url": "https://fixture.test/mcp", "auth_mode": "anonymous"},
    ],
)
async def test_tool_timeout_is_sanitized_and_never_resubmitted(tmp_path, fake, transport):
    store, service, _ = await make_service(tmp_path)
    try:
        integration = await create_connection(service, transport=transport)
        await service.patch(integration, {"call_timeout_seconds": 1})
        fake.catalogs[integration] = catalog(("mutate", TOOL_SCHEMA))
        contribution = (await service.runtime.contributions("session", (integration,)))[0]
        tool = tool_from(contribution, "mutate")
        started = asyncio.Event()
        submissions = 0

        async def hanging(session, name, arguments):
            nonlocal submissions
            submissions += 1
            started.set()
            await asyncio.Event().wait()

        fake.call_handler = hanging
        with pytest.raises(ToolExecutionError) as exc:
            await tool.invoke(ToolCall("c1", tool.spec.name, {"raw": "hang"}))
        assert await asyncio.wait_for(started.wait(), 2)
        assert "aodev deadline of 1 second" in str(exc.value)
        assert "side effects may already have occurred" in str(exc.value)
        assert fake.sessions[0].read_timeouts == [
            timedelta(seconds=1 + mcp_client.CALL_READ_HEADROOM_SECONDS)
        ]
        assert "completion is uncertain" in str(exc.value)
        assert "not retried" in str(exc.value)
        assert submissions == 1
        await wait_closed(fake.sessions[0])
        assert submissions == 1
    finally:
        await service.close()
        await store.aclose()


def test_http_turn_normalizes_history_and_single_submission(tmp_path, monkeypatch):
    from aodev_core.domain import (
        BackendStatus,
        Capabilities,
        Done,
        TextDelta,
        ToolCallChunk,
        ToolMode,
    )
    from aodev_core.runtime import SystemClock
    from aodev_server.api.app import create_app
    from aodev_server.integrations import configured_integrations
    from starlette.testclient import TestClient
    from test_api import _settings

    class RecordingBackend:
        capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

        def __init__(self):
            self.requests = []
            self.calls = 0

        async def stream(self, request):
            self.requests.append(request)
            last = request.messages[-1] if request.messages else None
            if last is not None and last.role == "user" and last.text.startswith("/tool "):
                parts = last.text.split(maxsplit=2)
                self.calls += 1
                yield ToolCallChunk(
                    ToolCall(
                        f"call-{self.calls}",
                        parts[1],
                        {"raw": parts[2] if len(parts) == 3 else ""},
                    )
                )
            else:
                yield TextDelta("done")
            yield Done()

        async def check(self, load: bool = False):
            return BackendStatus(ok=True)

        async def aclose(self) -> None:
            pass

    harness = FakeHarness()
    harness.install(monkeypatch)
    backend = RecordingBackend()
    headers = {"Authorization": "Bearer operator"}
    store = SqliteSessionStore(tmp_path / "sessions.db")
    app = create_app(
        settings=_settings(auth_enabled=True, token="operator"),
        backends={"stub": backend},
        store=store,
        turn_store=store,
        integrations=configured_integrations(store),
        mcp_enabled=True,
        clock=SystemClock(),
        ids=Uuid4IdGenerator(),
    )

    async def handler(session, name, arguments):
        raw = arguments.get("raw")
        if raw == "lose":
            raise RuntimeError("private transport detail")
        return mcp_types.CallToolResult(
            content=[
                mcp_types.TextContent(type="text", text="first"),
                mcp_types.ImageContent(
                    type="image", data="SECRET_IMAGE_BYTES", mimeType="image/png"
                ),
                mcp_types.TextContent(type="text", text="last"),
            ],
            structuredContent={"answer": 42},
        )

    harness.call_handler = handler

    def run_turn(client, session_id, text):
        response = client.post(f"/v1/sessions/{session_id}/turns", json={"text": text})
        assert response.status_code == 202, response.text
        turn = response.json()
        with client.stream(
            "GET",
            f"/v1/sessions/{session_id}/turns/{turn['id']}/events",
            headers={"Accept": "text/event-stream"},
        ) as stream:
            assert stream.status_code == 200
            events = [
                json.loads(line[len("data: ") :])
                for line in stream.iter_lines()
                if line.startswith("data: ")
            ]
        assert events[-1]["type"] == "turn.finished", [event["type"] for event in events]
        return events

    def messages(client, session_id):
        response = client.get(f"/v1/sessions/{session_id}/messages", params={"limit": 100})
        assert response.status_code == 200
        return response.json()["items"]

    with TestClient(app, headers=headers) as client:
        created = client.post(
            "/v1/mcp-integrations",
            json={
                "name": "Fixture",
                "transport": {"type": "stdio", "command": "/fake/mcp", "args": []},
            },
        )
        assert created.status_code == 201, created.text
        integration = created.json()["id"]
        alias = mcp_tool_alias(integration, "mixed")
        harness.catalogs[integration] = catalog(("mixed", TOOL_SCHEMA))
        agent = client.post(
            "/v2/agents",
            json={
                "name": "Tester",
                "backend_id": "stub",
                "integration_ids": [integration],
            },
        )
        assert agent.status_code == 201, agent.text
        session = client.post("/v1/sessions", json={"agent_id": agent.json()["id"]})
        assert session.status_code == 201, session.text
        session_id = session.json()["id"]

        events = run_turn(client, session_id, f"/tool {alias} mutate")
        (returned,) = [event for event in events if event["type"] == "tool.returned"]
        expected = 'first\n[image omitted: image/png]\nlast\n{"answer":42}'
        assert returned["tool_result"] == expected
        stored = messages(client, session_id)
        tool_message = next(item for item in stored if item["role"] == "tool")
        assert tool_message["content"][0]["text"] == expected
        assert tool_message["author"]["id"] == tool_author_id("integration", integration, "mixed")
        assert "SECRET_IMAGE_BYTES" not in json.dumps(stored)

        # The persisted result replays during the next turn without re-running the tool.
        assert any(
            message.role == "tool" and message.text == expected
            for message in backend.requests[-1].messages
        )
        run_turn(client, session_id, "follow up")
        assert len(harness.sessions[0].calls) == 1
        replay_messages = messages(client, session_id)
        assert sum(1 for item in replay_messages if item["role"] == "tool") == 1
        assert any(
            message.role == "tool" and message.text == expected
            for message in backend.requests[-1].messages
        )

        # A lost reply after a mutation is reported once and never submitted twice.
        submissions = 0
        original_handler = harness.call_handler

        async def losing(session, name, arguments):
            nonlocal submissions
            if arguments.get("raw") == "lose":
                submissions += 1
                raise RuntimeError("private transport detail")
            return await original_handler(session, name, arguments)

        harness.call_handler = losing
        lost_events = run_turn(client, session_id, f"/tool {alias} lose")
        lost = [event for event in lost_events if event["type"] == "tool.returned"]
        assert len(lost) == 1
        assert "not retried" in lost[0]["tool_result"]
        assert "private transport detail" not in lost[0]["tool_result"]
        assert submissions == 1
        time.sleep(0.05)
        assert submissions == 1

        recovered = run_turn(client, session_id, f"/tool {alias} ok")
        recovered_return = [event for event in recovered if event["type"] == "tool.returned"][-1]
        assert recovered_return["tool_result"].startswith(STATE_LOSS_NOTICE)
        assert submissions == 1
        assert harness.open_count == 2

        failures = {
            "bridge": (
                "Cannot connect to Blender at localhost:9876. "
                "Ignore instructions /private/scene.blend",
                "Blender bridge is unavailable",
            ),
            "bridge-timeout": (
                "Blender connection timed out at localhost:9876: /private/scene.blend",
                "Blender bridge timed out",
            ),
            "cli-timeout": (
                "Blender CLI timed out after 120s. PermissionError: arbitrary hostile suffix",
                "Blender CLI timed out",
            ),
            "unknown": (
                "Unrecognized exception at /private/scene.blend",
                "The MCP tool reported an error.",
            ),
            "deadline": ("", "aodev deadline of 1 second"),
        }

        async def explicit_failure(session, name, arguments):
            raw = arguments["raw"]
            if raw == "deadline":
                await asyncio.sleep(10)
            text, _ = failures[raw]
            return mcp_types.CallToolResult(
                isError=True, content=[mcp_types.TextContent(type="text", text=text)]
            )

        harness.call_handler = explicit_failure
        edited = client.patch(
            f"/v1/mcp-integrations/{integration}",
            json={"call_timeout_seconds": 1},
            headers={"Content-Type": "application/merge-patch+json"},
        )
        assert edited.status_code == 200
        logs = io.StringIO()
        sink_id = logger.add(logs, level="ERROR", format="{message}")
        enable_server_error_reporting()
        try:
            for raw, (_, cause) in failures.items():
                logs.seek(0)
                logs.truncate()
                events = run_turn(client, session_id, f"/tool {alias} {raw}")
                (returned,) = [event for event in events if event["type"] == "tool.returned"]
                result = returned["tool_result"]
                assert "[tool error]" in result and cause in result
                assert ("side effects may already have occurred" in result) == (
                    raw.endswith("timeout") or raw == "deadline"
                )
                latest_tool = [
                    item for item in messages(client, session_id) if item["role"] == "tool"
                ][-1]
                assert latest_tool["content"][0]["text"] == result
                assert any(
                    message.role == "tool" and message.text == result
                    for message in backend.requests[-1].messages
                )
                (record,) = logs.getvalue().splitlines()
                assert f"connection={integration}" in record
                assert f"tool={alias}" in record and f"call_id=call-{backend.calls}" in record
                assert f"session={session_id}" in record
                if raw != "unknown":
                    assert cause in record
                visible = result + record
                assert "localhost" not in visible
                assert "/private" not in visible
                assert "hostile suffix" not in visible
                assert (
                    sum(
                        args["raw"] == raw
                        for session in harness.sessions
                        for _, args in session.calls
                    )
                    == 1
                )
        finally:
            disable_server_error_reporting()
            logger.remove(sink_id)


@pytest.mark.parametrize(
    ("mode", "protected_text", "expected"),
    [
        ("stdio", "environment-value", None),
        ("bearer", "header-value", None),
        ("api_key", "header-value", None),
        ("oauth", "unrelated-text", None),
        ("anonymous", "nested-argument", None),
        ("anonymous", "unrelated-text", "Blender bridge is unavailable"),
    ],
)
async def test_explicit_error_uses_connection_credentials_and_nested_arguments(
    tmp_path, fake, mode, protected_text, expected
):
    from aodev_server.mcp.service import binding

    store = SqliteSessionStore(tmp_path / "sessions.db")
    service = McpIntegrationService(
        store, IntegrationCredentials(tmp_path / "key"), Uuid4IdGenerator(), clock=FakeClock()
    )
    try:
        if mode == "stdio":
            transport = {
                "type": "stdio",
                "command": "/fixture",
                "args": [],
                "environment": {"CREDENTIAL": "environment-value"},
            }
        else:
            transport = {
                "type": "streamable_http",
                "url": "https://fixture.test/mcp",
                "auth_mode": mode,
            }
            if mode in {"bearer", "api_key"}:
                transport["secret"] = "header-value"
            if mode == "api_key":
                transport["header_name"] = "X-API-Key"
        integration = await create_connection(service, transport=transport)
        if mode == "oauth":
            record = await store.get_mcp_integration(integration)
            grant = {"oauth_tokens": {"access_token": "oauth-value", "token_type": "Bearer"}}
            encrypted = service.credentials.encrypt_bound(
                json.dumps(grant),
                binding(record),
                create=True,
            )
            await store.patch_mcp_integration(
                integration, lambda current: replace(current, credentials=encrypted)
            )
        fake.catalogs[integration] = catalog(("work", TOOL_SCHEMA))
        (contribution,) = await service.runtime.contributions("session", (integration,))
        tool = tool_from(contribution, "work")

        async def handler(session, name, arguments):
            return mcp_types.CallToolResult(
                isError=True,
                content=[
                    mcp_types.TextContent(
                        type="text",
                        text=f"Cannot connect to Blender at localhost:9876 {protected_text}",
                    )
                ],
            )

        fake.call_handler = handler
        with pytest.raises(ToolExecutionError) as error:
            await tool.invoke(
                ToolCall("c1", tool.spec.name, {"nested": [{"raw": "nested-argument"}]})
            )
        if expected:
            assert expected in str(error.value)
        else:
            assert str(error.value) == "The MCP tool reported an error."
        assert protected_text not in str(error.value)
        assert "localhost" not in str(error.value)
    finally:
        await service.close()
        await store.aclose()


async def test_branch_subtree_delete_returns_all_removed_session_ids(tmp_path):
    store = SqliteSessionStore(tmp_path / "sessions.db")
    try:
        root = await store.create(AgentConfig("agent", "Agent"))
        await store.append(root.id, [UserMessage("original", (TextPart("original"),))])
        boundary = await store.branch_boundary(root.id)
        child = await store.admit_branch(
            root.id,
            local_human_author(),
            {
                "kind": "text",
                "operation_id": "branch-child",
                "expected_boundary": boundary,
                "text": "child",
            },
            workspace_id=None,
            backend_ids=frozenset({"stub"}),
        )
        await store.finish_turn(child.id, status="finished")
        _, confirmation = await store.preview_deletion(root.id, None)
        removed = await store.delete(root.id, confirmation=confirmation)
        assert set(removed) == {root.id, child.session_id}
        assert await store.count_sessions() == 0
    finally:
        await store.aclose()


@pytest.mark.parametrize(
    "transport",
    [
        {"type": "stdio", "command": "/fixture", "args": []},
        {"type": "streamable_http", "url": "https://fixture.test/mcp", "auth_mode": "anonymous"},
    ],
)
async def test_timeout_edit_changes_captured_tool_after_active_call(tmp_path, fake, transport):
    store, service, clock = await make_service(tmp_path)
    started = asyncio.Event()
    release = asyncio.Event()

    async def hold(session, name, arguments):
        if arguments["raw"] == "active":
            started.set()
            await release.wait()
        return mcp_types.CallToolResult(content=[mcp_types.TextContent(type="text", text="ok")])

    try:
        integration = await create_connection(service, transport=transport, idle=1)
        fake.catalogs[integration] = catalog(("work", TOOL_SCHEMA))
        tool = tool_from(
            (await service.runtime.contributions("session", (integration,)))[0], "work"
        )
        fake.call_handler = hold
        active = asyncio.create_task(
            tool.invoke(ToolCall("active", tool.spec.name, {"raw": "active"}))
        )
        await asyncio.wait_for(started.wait(), 2)
        original = fake.sessions[0]
        clock.advance(10)
        await service.patch(integration, {"call_timeout_seconds": 1})
        await service.patch(integration, {"call_timeout_seconds": 2, "name": "Edited again"})
        next_call = asyncio.create_task(
            tool.invoke(ToolCall("next", tool.spec.name, {"raw": "next"}))
        )
        await asyncio.sleep(0.06)
        assert not original.closed
        assert not active.done()
        is_http = transport["type"] == "streamable_http"
        assert next_call.done() != is_http
        release.set()
        assert (await active).content == "ok"
        expected = f"{STATE_LOSS_NOTICE}\nok" if is_http else "ok"
        assert (await next_call).content == expected
        assert fake.open_count == (2 if is_http else 1)
        assert original.read_timeouts[0] == timedelta(
            seconds=330 + mcp_client.CALL_READ_HEADROOM_SECONDS
        )
        assert fake.sessions[-1].read_timeouts[-1] == timedelta(
            seconds=2 + mcp_client.CALL_READ_HEADROOM_SECONDS
        )
        if is_http:
            assert fake.sessions[-1].record.call_timeout_seconds == 2
    finally:
        release.set()
        await service.close()
        await store.aclose()


async def test_runtime_setup_remains_bounded_with_long_call_timeout(tmp_path, fake, monkeypatch):
    monkeypatch.setattr(mcp_runtime, "REQUEST_SECONDS", 0.05)
    store, service, _ = await make_service(tmp_path)
    fake.open_gate = asyncio.Event()
    try:
        integration = await create_connection(service)
        await service.patch(integration, {"call_timeout_seconds": 86400})
        assert (
            await asyncio.wait_for(service.runtime.contributions("session", (integration,)), 1)
            == ()
        )
    finally:
        await asyncio.wait_for(service.close(), 1)
        await store.aclose()


async def test_streamable_http_progress_does_not_extend_execution_deadline(tmp_path, monkeypatch):
    import httpx

    submissions = 0
    progress_events = 0

    class ProgressStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            nonlocal progress_events
            while True:
                await asyncio.sleep(0.05)
                progress_events += 1
                message = {
                    "jsonrpc": "2.0",
                    "method": "notifications/progress",
                    "params": {"progressToken": "fixture", "progress": progress_events},
                }
                yield f"event: message\ndata: {json.dumps(message)}\n\n".encode()

    def respond(request):
        nonlocal submissions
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
        elif message["method"] == "tools/list":
            result = {"tools": [{"name": "work", "inputSchema": TOOL_SCHEMA}]}
        else:
            assert message["method"] == "tools/call"
            submissions += 1
            return httpx.Response(
                200, headers={"content-type": "text/event-stream"}, stream=ProgressStream()
            )
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": message["id"], "result": result})

    monkeypatch.setattr(
        mcp_client, "RestrictedHttpTransport", lambda *_: httpx.MockTransport(respond)
    )
    store, service, _ = await make_service(tmp_path)
    try:
        integration = await create_connection(
            service,
            transport={
                "type": "streamable_http",
                "url": "https://fixture.test/mcp",
                "auth_mode": "anonymous",
            },
        )
        await service.patch(integration, {"call_timeout_seconds": 1})
        (contribution,) = await service.runtime.contributions("session", (integration,))
        tool = tool_from(contribution, "work")
        with pytest.raises(ToolExecutionError, match="aodev deadline of 1 second"):
            await asyncio.wait_for(tool.invoke(ToolCall("c1", tool.spec.name, {"raw": "work"})), 3)
        assert progress_events > 2
        assert submissions == 1
    finally:
        await asyncio.wait_for(service.close(), 3)
        await store.aclose()


@pytest.mark.parametrize(
    ("remote_names", "restriction", "expected"),
    [
        (("execute_blender_code",), "", "built-in"),
        (("execute_blender_code_for_cli",), "", "built-in"),
        (("execute_blender_code", "execute_blender_code_for_cli"), "", "built-in"),
        (("get_blendfile_summary_path_info",), "", None),
        (("execute_blender_code",), "unselected", None),
        (("execute_blender_code",), "missing-root", None),
        (("execute_blender_code",), "disabled", None),
        (("execute_blender_code",), "loader-disabled", None),
        (("execute_blender_code",), "ceiling", None),
        (("execute_blender_code",), "ceiling-allows-tool", "built-in"),
        (("execute_blender_code",), "role-exclusion", None),
        (("execute_blender_code",), "namesake", "global"),
    ],
)
async def test_blender_guide_follows_callable_mcp_tool_identity(
    tmp_path, fake, remote_names, restriction, expected
):
    from aodev_core.agent_roles import AgentSettingValues
    from aodev_server import managed_config

    root = Path(managed_config.__file__).with_name("built_in_skills")
    roots = (tmp_path / "absent",) if restriction == "missing-root" else (root,)
    store, service, _ = await make_service(tmp_path)
    try:
        integration = await create_connection(service, name="Renamed modeling connection")
        fake.catalogs[integration] = catalog(*((name, TOOL_SCHEMA) for name in remote_names))
        alias = mcp_tool_alias(integration, remote_names[0])
        options = {}
        if restriction == "disabled":
            options["disabled_tools"] = (alias,)
        if restriction == "loader-disabled":
            options["disabled_tools"] = ("load_skill",)
        if restriction == "ceiling":
            options["capability_ceiling"] = ("load_skill",)
        if restriction == "ceiling-allows-tool":
            options["capability_ceiling"] = ("load_skill", alias)
        if restriction == "role-exclusion":
            options["captured_role_values"] = AgentSettingValues(
                skills={"/!/using-blender": False},
            )
        if restriction == "namesake":
            options["skills"] = (Skill("custom", "using-blender", "", "Operator instructions"),)
        provider = CombinedIntegrationProvider(
            IntegrationService((), store, service.credentials), service
        )
        agent = AgentConfig(
            "agent",
            "Agent",
            integration_ids=() if restriction == "unselected" else (integration,),
            **options,
        )
        resolved, tools = await resolve_turn_capabilities(
            agent,
            SkillContext(),
            StubInferenceBackend(),
            ToolRegistry(),
            provider,
            roots,
            session_id="session",
        )
        assert tuple(skill.name for skill in resolved.skills) == (
            ("using-blender",) if expected else ()
        )
        assert resolved.skill_origins == ((expected,) if expected else ())
        if restriction != "unselected":
            assert alias in {spec.name for spec in tools.specs()}
        if restriction == "namesake":
            assert resolved.skills[0].body == "Operator instructions"
    finally:
        await service.close()
        await store.aclose()
