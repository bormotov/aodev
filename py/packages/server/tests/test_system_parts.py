import pytest
from aodev_core.domain import Agent, AgentConfig, Session, ToolCall, ToolSpec
from aodev_server.system_info import (
    InspectionScope,
    SystemCatalogReader,
    SystemInspectionReader,
)
from aodev_server.system_parts import (
    PARTS,
    SYSTEM_TOOL_NAMES,
    TOOL_OPERATION,
    kinds_for,
    normalize_kind,
)
from aodev_server.system_tools import SystemToolSuite, TurnToolSelection
from aodev_server.tools import ToolArgumentError
from aodev_store.sessions import InMemorySessionStore


def _decode(content: str) -> dict:
    import json

    start = content.index("<system-information>\n") + len("<system-information>\n")
    end = content.index("\n</system-information>")
    return json.loads(content[start:end])


async def _suite(store, agent_id="agent", *, catalog=None):
    reader = SystemInspectionReader(store, InspectionScope(agent_id=agent_id))
    catalog = catalog or SystemCatalogReader(
        backends={},
        configs={},
        catalog_backend_ids=set(),
        capabilities=("agents", "agent-system-information"),
        agent=AgentConfig(id=agent_id, name="Agent"),
    )
    suite = SystemToolSuite(reader, catalog)
    return suite, {tool.spec.name: tool for tool in suite.tools()}


def test_registry_has_unique_ids_and_aliases_and_every_kind_is_describable():
    ids = [part.id for part in PARTS]
    assert len(ids) == len(set(ids))
    names = [name for part in PARTS for name in (part.id, *part.aliases)]
    assert len(names) == len(set(names))
    assert all(part.id == part.id.lower() for part in PARTS)
    assert all(part.summary for part in PARTS)
    assert all("describe" in part.operations for part in PARTS)
    for part in PARTS:
        assert set(part.operations) <= {"describe", "list", "get"}
    assert normalize_kind("agents") == "agent"
    assert normalize_kind("  CONFIGURATION ") == "config"
    assert normalize_kind("settings") == "config"
    assert normalize_kind("memory_stats") == "memory-stats"
    assert normalize_kind("unknown") == "unknown"


def test_tool_schemas_offer_exactly_the_registry_kinds_for_each_operation():
    store = InMemorySessionStore()
    agent = AgentConfig("agent", "Agent")
    suite = SystemToolSuite(
        SystemInspectionReader(store, InspectionScope("agent")),
        SystemCatalogReader(
            backends={}, configs={}, catalog_backend_ids=set(), capabilities=(), agent=agent
        ),
        turn=(Session("session"), agent, TurnToolSelection()),
    )
    specs = {tool.spec.name: tool.spec for tool in suite.tools()}
    assert tuple(specs) == SYSTEM_TOOL_NAMES
    for tool_name, operation in TOOL_OPERATION.items():
        spec = specs[tool_name]
        assert spec.parameters["properties"]["kind"]["enum"] == list(kinds_for(operation))
    list_properties = list(specs["system_list"].parameters["properties"])
    assert list_properties == ["kind", "backend_id", "section", "include", "limit", "cursor"]
    get_properties = list(specs["system_get"].parameters["properties"])
    assert get_properties == ["kind", "id", "include", "cursor"]
    describe_properties = list(specs["system_describe"].parameters["properties"])
    assert describe_properties == ["kind", "cursor"]


@pytest.mark.asyncio
async def test_alias_spelling_shares_the_canonical_cursor_stream():
    store = InMemorySessionStore()
    for name in ("A", "B", "C"):
        await store.create_agent(Agent(name.lower(), name))
    _suite_instance, tools = await _suite(store)
    first = _decode(
        (
            await tools["system_list"].invoke(
                ToolCall("call", "system_list", {"kind": "agents", "limit": 1})
            )
        ).content
    )
    assert first["kind"] == "agent"
    assert first["next_cursor"] is not None
    second = _decode(
        (
            await tools["system_list"].invoke(
                ToolCall(
                    "call",
                    "system_list",
                    {"kind": "agent", "limit": 1, "cursor": first["next_cursor"]},
                )
            )
        ).content
    )
    assert second["kind"] == "agent"
    assert [item["id"] for item in second["items"]] == ["b"]


@pytest.mark.asyncio
async def test_registry_errors_teach_the_supported_call():
    store = InMemorySessionStore()
    _suite_instance, tools = await _suite(store)

    with pytest.raises(ToolArgumentError) as error:
        await tools["system_list"].invoke(ToolCall("call", "system_list", {"kind": "defaults"}))
    message = error.value.explanation
    assert '"defaults" is not listable.' in message
    assert 'system_get(kind="defaults", id="current")' in message
    assert "system_list accepts: agent, backend, capability, config" in message

    with pytest.raises(ToolArgumentError) as error:
        await tools["system_list"].invoke(ToolCall("call", "system_list", {"kind": "agnt"}))
    assert 'unknown kind "agnt".' in error.value.explanation
    assert 'Did you mean "agent"?' in error.value.explanation

    with pytest.raises(ToolArgumentError) as error:
        await tools["system_list"].invoke(
            ToolCall("call", "system_list", {"kind": "agent", "backend_id": "stub"})
        )
    assert 'backend_id applies only to kind "model".' in error.value.explanation

    with pytest.raises(ToolArgumentError) as error:
        await tools["system_list"].invoke(ToolCall("call", "system_list", {"kind": "model"}))
    assert 'system_list kind "model" requires backend_id.' in error.value.explanation

    with pytest.raises(ToolArgumentError) as error:
        await tools["system_list"].invoke(
            ToolCall("call", "system_list", {"kind": "agent", "cursor": "bad"})
        )
    assert error.value.explanation == "invalid cursor. Call again without a cursor to restart."


@pytest.mark.asyncio
async def test_include_values_are_validated_and_duplicate_checked():
    store = InMemorySessionStore()
    _suite_instance, tools = await _suite(store)

    with pytest.raises(ToolArgumentError) as error:
        await tools["system_list"].invoke(
            ToolCall("call", "system_list", {"kind": "agent", "include": ["bogus"]})
        )
    assert error.value.explanation == 'include "bogus" is invalid. Allowed values: none.'

    with pytest.raises(ToolArgumentError) as error:
        await tools["system_list"].invoke(
            ToolCall("call", "system_list", {"kind": "agent", "include": ["text"]})
        )
    assert (
        error.value.explanation
        == 'include "text" applies only to system_get for kinds agent, skill.'
    )

    with pytest.raises(ToolArgumentError) as error:
        await tools["system_list"].invoke(
            ToolCall(
                "call",
                "system_list",
                {"kind": "role", "include": ["archived", "archived"]},
            )
        )
    assert error.value.explanation == (
        "include must not contain duplicates. Allowed values: archived."
    )

    with pytest.raises(ToolArgumentError) as error:
        await tools["system_list"].invoke(
            ToolCall("call", "system_list", {"kind": "role", "include": "archived"})
        )
    assert error.value.explanation == (
        "include must be an array of strings. Allowed values: archived."
    )


@pytest.mark.asyncio
async def test_system_self_reports_callable_disabled_restricted_and_unavailable_tools():
    store = InMemorySessionStore()
    agent = AgentConfig(
        "agent",
        "Agent",
        system_information_enabled=True,
        disabled_tools=frozenset({"system_list"}),
        capability_ceiling=("system_describe", "system_list", "system_self"),
    )
    selection = TurnToolSelection()
    selection.capture((ToolSpec("system_describe"),))
    suite = SystemToolSuite(
        SystemInspectionReader(store, InspectionScope("agent")),
        SystemCatalogReader(
            backends={}, configs={}, catalog_backend_ids=set(), capabilities=(), agent=agent
        ),
        turn=(Session("session"), agent, selection),
    )
    report = _decode(await suite.invoke(ToolCall("self", "system_self", {})))
    statuses = {item["name"]: item["status"] for item in report["tools"]}
    assert statuses["system_describe"] == "callable"
    assert statuses["system_list"] == "disabled"
    assert statuses["system_get"] == "restricted"
    assert statuses["system_self"] == "unavailable"
