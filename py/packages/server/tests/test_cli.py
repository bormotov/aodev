"""Tests for the `aodev` CLI."""

import asyncio
import json
import os
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import aodev_server.managed_config as managed_config
import pytest
from aodev_core.authors import agent_author
from aodev_core.domain import (
    Agent,
    AgentConfig,
    AssistantMessage,
    BackendConfig,
    MemoryInput,
    MemoryScope,
    MemoryScopeKind,
    Project,
    TextPart,
    ToolCall,
)
from aodev_core.events import ModelDelta, TurnFailed, TurnFailureReason, TurnFinished, TurnStarted
from aodev_core.paths import UserDirectories
from aodev_inference import StubInferenceBackend
from aodev_server import cli
from aodev_server.config import ConfigError, LoadedBackends
from aodev_server.projects import register_project
from aodev_server.skill_discovery import resolve_skill_context
from aodev_server.workspace import CdTool, PwdTool
from aodev_store import InMemorySessionStore, SqliteMemoryStore
from memory_prompt_helpers import recalled_texts
from starlette.testclient import TestClient
from typer.testing import CliRunner

runner = CliRunner()


@pytest.fixture
def platform_dirs(tmp_path: Path) -> UserDirectories:
    return UserDirectories(
        config=tmp_path / "user-config" / "aodev",
        data=tmp_path / "user-data" / "aodev",
        state=tmp_path / "user-state" / "aodev",
        logs=tmp_path / "user-state" / "aodev",
        cache=tmp_path / "user-cache" / "aodev",
    )


@pytest.fixture(autouse=True)
def _isolate_cli_platform_dirs(
    platform_dirs: UserDirectories, monkeypatch: pytest.MonkeyPatch
) -> None:
    platform_dirs.logs.mkdir(parents=True)
    monkeypatch.setattr(managed_config, "user_directories", lambda: platform_dirs)
    monkeypatch.setattr(managed_config, "DEFAULT_LOG_FILE", platform_dirs.logs / "aodev.log")
    monkeypatch.setattr(cli, "DEFAULT_LOG_FILE", platform_dirs.logs / "aodev.log")


def test_token_command_persists_and_rotates(tmp_path, monkeypatch):
    monkeypatch.delenv("AODEV_TOKEN", raising=False)
    db = str(tmp_path / "sessions.db")
    first = runner.invoke(cli.app, ["token", "--db", db])
    assert first.exit_code == 0, first.output
    old = first.stdout.strip()
    again = runner.invoke(cli.app, ["token", "--db", db])
    assert again.stdout.strip() == old
    rotated = runner.invoke(cli.app, ["token", "--db", db, "--rotate"])
    assert rotated.exit_code == 0, rotated.output
    assert rotated.stdout.strip() != old
    link = runner.invoke(cli.app, ["token", "--db", db, "--url"])
    assert f"#token={rotated.stdout.strip()}" in link.stdout


@pytest.mark.parametrize(("command", "input_text"), [("run", None), ("chat", "hello\n\n")])
def test_persistent_cli_success_offers_one_memory_save_at_normal_exit(
    tmp_path, monkeypatch, command, input_text
):
    offered = []

    async def save(*args, **kwargs):
        offered.append(kwargs)

    monkeypatch.setattr(cli, "_save_cli_memory", save)
    args = [command, "hello"] if command == "run" else [command]
    args.extend(["--db", str(tmp_path / "sessions.db"), "--log-file", str(tmp_path / "aodev.log")])
    result = runner.invoke(cli.app, args, input=input_text)
    assert result.exit_code == 0, result.output
    assert len(offered) == 1
    assert offered[0]["system_default"] is True


@pytest.mark.parametrize(("command", "input_text"), [("run", None), ("chat", "hello\n\n")])
def test_cli_exit_offers_builtin_memory_guidance(tmp_path, monkeypatch, command, input_text):
    from aodev_core.domain import Agent, Done, TextDelta
    from aodev_store import SqliteSessionStore

    db = tmp_path / "sessions.db"

    async def seed():
        store = SqliteSessionStore(db)
        try:
            await store.create_agent(Agent("agent", "Agent", memory_tools=("memory_add",)))
            return (await store.create_for_agent("agent")).id
        finally:
            await store.aclose()

    requests = []

    async def stream(self, request):
        requests.append(request)
        yield TextDelta("private save reply" if len(requests) > 1 else "ordinary reply")
        yield Done()

    session_id = asyncio.run(seed())
    monkeypatch.setattr(StubInferenceBackend, "stream", stream)
    args = [command, "hello"] if command == "run" else [command]
    result = runner.invoke(
        cli.app,
        [*args, "--session", session_id, "--log-file", str(tmp_path / "aodev.log")],
        input=input_text,
        env=_aodev_db_env(tmp_path, db),
    )
    assert result.exit_code == 0, result.output
    assert "ordinary reply" in result.stdout
    assert "private save reply" not in result.stdout
    ordinary, save = requests
    assert all("asking-the-user" not in message.text for message in ordinary.messages)
    assert "ask_user" not in {tool.name for tool in ordinary.tools}
    assert "using-memory" in ordinary.messages[0].text
    assert "# Using memory" not in ordinary.messages[0].text
    assert "# Using memory" in save.messages[0].text
    assert "offered new committed activity" in save.messages[0].text
    assert save.messages[-1].text.startswith("<untrusted-session-activity>")
    assert {tool.name for tool in save.tools} == {"memory_add"}


@pytest.mark.parametrize(("command", "input_text"), [("run", None), ("chat", "hello\n\n")])
@pytest.mark.parametrize("opt_out", ["agent", "role"])
def test_cli_exit_respects_inherited_memory_save_opt_out(
    tmp_path, monkeypatch, command, input_text, opt_out
):
    from aodev_core.agent_roles import (
        AgentRole,
        AgentRoleSettings,
        AgentSettingValues,
        RoleId,
    )
    from aodev_core.domain import Done, TextDelta
    from aodev_store import SqliteSessionStore

    db = tmp_path / "sessions.db"

    async def seed():
        store = SqliteSessionStore(db)
        try:
            if opt_out == "role":
                role = await store.create_role(
                    AgentRole(
                        RoleId("role"),
                        "Role",
                        AgentSettingValues(memory_save_on_events=False),
                    )
                )
                agent = await store.create_agent(
                    Agent(
                        "agent",
                        "Agent",
                        memory_tools=("memory_add",),
                        role_settings=AgentRoleSettings(role_id=role.id),
                    )
                )
            else:
                agent = await store.create_agent(
                    Agent(
                        "agent",
                        "Agent",
                        memory_tools=("memory_add",),
                        memory_save_on_events=False,
                    )
                )
            return (await store.create_for_agent(agent.id)).id
        finally:
            await store.aclose()

    requests = []

    async def stream(self, request):
        requests.append(request)
        yield TextDelta("ordinary reply")
        yield Done()

    session_id = asyncio.run(seed())
    monkeypatch.setattr(StubInferenceBackend, "stream", stream)
    args = [command, "hello"] if command == "run" else [command]
    result = runner.invoke(
        cli.app,
        [*args, "--session", session_id, "--log-file", str(tmp_path / "aodev.log")],
        input=input_text,
        env=_aodev_db_env(tmp_path, db),
    )
    assert result.exit_code == 0, result.output
    assert len(requests) == 1


@pytest.mark.parametrize(("command", "input_text"), [("run", None), ("chat", "hello\n\n")])
def test_ephemeral_cli_skips_lifecycle_memory_save(tmp_path, monkeypatch, command, input_text):
    offered = []

    async def save(*args, **kwargs):
        offered.append(kwargs)

    monkeypatch.setattr(cli, "_save_cli_memory", save)
    args = [command, "hello"] if command == "run" else [command]
    args.extend(["--ephemeral", "--log-file", str(tmp_path / "aodev.log")])
    result = runner.invoke(cli.app, args, input=input_text)
    assert result.exit_code == 0, result.output
    assert offered == []


@pytest.mark.parametrize(
    ("command", "input_text", "expected_exit"), [("chat", "", 0), ("run", None, 1)]
)
def test_cli_does_not_offer_memory_save_without_successful_activity(
    tmp_path, monkeypatch, command, input_text, expected_exit
):
    offered = []

    async def save(*args, **kwargs):
        offered.append(kwargs)

    monkeypatch.setattr(cli, "_save_cli_memory", save)
    if command == "run":

        async def failed_turn(*args, **kwargs):
            return None

        monkeypatch.setattr(cli, "_run_turn", failed_turn)
    args = [command, "hello"] if command == "run" else [command]
    args.extend(["--db", str(tmp_path / "sessions.db"), "--log-file", str(tmp_path / "aodev.log")])
    result = runner.invoke(cli.app, args, input=input_text)
    assert result.exit_code == expected_exit
    assert offered == []


def test_serve_rejects_missing_web_directory(tmp_path):
    result = runner.invoke(
        cli.app,
        [
            "serve",
            "--web-dir",
            str(tmp_path / "missing"),
            "--log-file",
            str(tmp_path / "server.log"),
        ],
    )
    assert result.exit_code == 2
    assert "web directory" in result.stderr


def test_packaged_web_directory_requires_index(tmp_path, monkeypatch):
    package = tmp_path / "aodev_server"
    package.mkdir()
    monkeypatch.setattr(cli, "__file__", str(package / "cli.py"))
    assert cli.packaged_web_directory() is None
    web = package / "web"
    web.mkdir()
    (web / "index.html").write_text("<html></html>")
    assert cli.packaged_web_directory() == web


def test_packaged_web_default_is_not_persisted(tmp_path, monkeypatch):
    class Server:
        started = False

        async def serve(self):
            self.started = True
            return None

    packaged = tmp_path / "package-web"
    packaged.mkdir()
    (packaged / "index.html").write_text("<html></html>")
    captured = []
    monkeypatch.setattr(cli, "packaged_web_directory", lambda: packaged)

    def create_app(**kwargs):
        captured.append(kwargs["settings"])
        return object()

    monkeypatch.setattr(cli, "create_app", create_app)
    monkeypatch.setattr(cli.uvicorn, "Server", lambda config: Server())
    data_dir = tmp_path / "data"
    result = runner.invoke(
        cli.app,
        ["serve", "--data-dir", str(data_dir), "--no-auth", "--log-file", str(tmp_path / "log")],
    )
    assert result.exit_code == 0, result.output
    assert captured[0].web_dir == str(packaged)
    assert "web_dir" not in (data_dir / "aodev.toml").read_text(encoding="utf-8")


def test_explicit_web_directory_keeps_precedence(tmp_path):
    explicit = tmp_path / "ui"
    explicit.mkdir()
    settings = cli.load_server_settings_from_toml({}, web_dir=str(explicit))
    assert settings.web_dir == str(explicit)


def test_serve_can_disable_mcp_with_environment(tmp_path, monkeypatch):
    captured = []

    class Server:
        started = False

        def __init__(self, config):
            self.config = config

        async def serve(self):
            self.started = True

    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<html></html>", encoding="utf-8")

    def create_app(**kwargs):
        captured.append(kwargs)
        return object()

    monkeypatch.setattr(cli, "packaged_web_directory", lambda: web)
    monkeypatch.setattr(cli, "create_app", create_app)
    monkeypatch.setattr(cli.uvicorn, "Server", Server)
    monkeypatch.setenv("AODEV_MCP_ENABLED", "0")
    result = runner.invoke(
        cli.app,
        [
            "serve",
            "--data-dir",
            str(tmp_path / "data"),
            "--no-auth",
            "--log-file",
            str(tmp_path / "server.log"),
        ],
    )
    assert result.exit_code == 0, result.output
    assert captured[0]["mcp_enabled"] is False


def test_serve_reads_mcp_setting_from_managed_configuration(tmp_path, monkeypatch):
    captured = []

    class Server:
        started = False

        def __init__(self, config):
            self.config = config

        async def serve(self):
            self.started = True

    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<html></html>", encoding="utf-8")
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "aodev.toml").write_text("[server]\nmcp_enabled = false\n", encoding="utf-8")

    def create_app(**kwargs):
        captured.append(kwargs)
        return object()

    monkeypatch.delenv("AODEV_MCP_ENABLED", raising=False)
    monkeypatch.setattr(cli, "packaged_web_directory", lambda: web)
    monkeypatch.setattr(cli, "create_app", create_app)
    monkeypatch.setattr(cli.uvicorn, "Server", Server)
    result = runner.invoke(
        cli.app,
        [
            "serve",
            "--data-dir",
            str(data_dir),
            "--no-auth",
            "--log-file",
            str(tmp_path / "server.log"),
        ],
    )
    assert result.exit_code == 0, result.output
    assert captured[0]["mcp_enabled"] is False


def test_serve_opens_browser_after_startup(tmp_path, monkeypatch):
    opened = []

    class Server:
        started = False

        def __init__(self, config):
            self.config = config

        async def serve(self):
            assert opened == []
            self.started = True

    monkeypatch.setattr(cli.uvicorn, "Server", Server)
    monkeypatch.setattr(cli.webbrowser, "open", lambda url: opened.append(url) or True)
    db = tmp_path / "sessions.db"
    result = runner.invoke(
        cli.app,
        [
            "serve",
            "--conformance",
            "--open",
            "--db",
            str(db),
            "--port",
            "8123",
            "--log-file",
            str(tmp_path / "server.log"),
        ],
    )
    assert result.exit_code == 0, result.output
    assert opened == ["http://127.0.0.1:8123/"]
    assert opened[0] in result.stderr
    assert not db.exists()


def test_token_uses_config_and_refuses_environment_rotation(tmp_path, monkeypatch):
    config = tmp_path / "aodev.toml"
    config.write_text('[server]\nhost = "::1"\nport = 8123\ntoken_env = "TEST_TOKEN"\n')
    monkeypatch.setenv("TEST_TOKEN", "value+value")
    args = ["token", "--config", str(config)]
    result = runner.invoke(cli.app, [*args, "--url"])
    assert result.exit_code == 0, result.output
    assert result.stdout.strip() == "http://[::1]:8123/#token=value%2Bvalue"
    result = runner.invoke(cli.app, [*args, "--rotate"])
    assert result.exit_code == 2
    assert "environment" in result.stderr


def test_repeated_config_layers_and_data_directory_select_token(tmp_path, monkeypatch):
    monkeypatch.delenv("AODEV_TOKEN", raising=False)
    first = tmp_path / "first.toml"
    second = tmp_path / "second.toml"
    first.write_text('[server]\ntoken_env = "FIRST_TOKEN"\n')
    second.write_text('[server]\ntoken_env = "SECOND_TOKEN"\n')
    monkeypatch.setenv("FIRST_TOKEN", "first-secret")
    monkeypatch.setenv("SECOND_TOKEN", "second-secret")

    result = runner.invoke(
        cli.app,
        [
            "token",
            "--data-dir",
            str(tmp_path / "store"),
            "--config",
            str(first),
            "--config",
            str(second),
        ],
    )

    assert result.exit_code == 0, result.output
    assert result.stdout.strip() == "second-secret"


def test_serve_saves_managed_config_and_no_save_skips_it(tmp_path, monkeypatch):
    class Server:
        started = False

        def __init__(self, config):
            self.config = config

        async def serve(self):
            self.started = True

    monkeypatch.setattr(cli.uvicorn, "Server", Server)
    for no_save in (False, True):
        data_dir = tmp_path / ("no-save" if no_save else "saved")
        args = [
            "serve",
            "--data-dir",
            str(data_dir),
            "--port",
            "8124",
            "--no-auth",
            "--log-file",
            str(tmp_path / "server.log"),
        ]
        if no_save:
            args.append("--config-no-save")
        result = runner.invoke(cli.app, args)
        assert result.exit_code == 0, result.output
        managed = data_dir / "aodev.toml"
        assert managed.exists() is (not no_save)
        if managed.exists():
            assert "Managed by aodev" in managed.read_text(encoding="utf-8")


def test_argument_free_serve_uses_platform_data_layout(tmp_path, monkeypatch, platform_dirs):
    class Server:
        started = False

        def __init__(self, config):
            self.config = config

        async def serve(self):
            self.started = True

    monkeypatch.delenv("AODEV_DATA_DIR", raising=False)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli.uvicorn, "Server", Server)
    result = runner.invoke(cli.app, ["serve"])

    assert result.exit_code == 0, result.output
    managed = platform_dirs.config / "aodev.toml"
    assert managed.exists()
    assert 'id = "stub"' in managed.read_text(encoding="utf-8")
    assert (platform_dirs.data / "memory.db").exists()
    assert not (tmp_path / "data").exists()


def test_default_database_is_shared_across_working_directories(
    tmp_path, monkeypatch, platform_dirs
):
    first_dir = tmp_path / "first"
    second_dir = tmp_path / "second"
    first_dir.mkdir()
    second_dir.mkdir()

    monkeypatch.chdir(first_dir)
    first = runner.invoke(cli.app, ["db", "info"])
    monkeypatch.chdir(second_dir)
    second = runner.invoke(cli.app, ["sessions", "list"])

    assert first.exit_code == 0, first.output
    assert f"database: {platform_dirs.data / 'aodev.db'}" in first.stdout
    assert second.exit_code == 0, second.output
    assert (platform_dirs.data / "aodev.db").is_file()
    assert not (first_dir / "data").exists()
    assert not (second_dir / "data").exists()


def test_layered_restart_persists_file_values_but_not_port_override(tmp_path, monkeypatch):
    started_ports = []

    class Server:
        started = False

        def __init__(self, config):
            self.config = config
            started_ports.append(config.port)

        async def serve(self):
            self.started = True

    monkeypatch.setattr(cli.uvicorn, "Server", Server)
    data_dir = tmp_path / "data"
    first = tmp_path / "first.toml"
    second = tmp_path / "second.toml"
    first.write_text('[server]\nweb_palette = "brown"\n')
    second.write_text('[server]\nweb_palette = "sand"\n')

    for layer, port in ((first, "8125"), (second, "8126")):
        result = runner.invoke(
            cli.app,
            [
                "serve",
                "--data-dir",
                str(data_dir),
                "--config",
                str(layer),
                "--port",
                port,
                "--no-auth",
            ],
        )
        assert result.exit_code == 0, result.output

    managed = (data_dir / "aodev.toml").read_text(encoding="utf-8")
    backups = list(data_dir.glob("aodev.toml.bak-*"))
    assert started_ports == [8125, 8126]
    assert 'web_palette = "sand"' in managed
    assert "port = 8000" in managed
    assert "8126" not in managed
    assert len(backups) == 1


def test_serve_rejects_external_bind_without_auth(tmp_path, monkeypatch):
    def unexpected_server(*args, **kwargs):
        raise AssertionError("server must not start")

    monkeypatch.setattr(cli.uvicorn, "Server", unexpected_server)
    for flag in ("--no-auth", "--conformance"):
        result = runner.invoke(
            cli.app,
            [
                "serve",
                flag,
                "--host",
                "0.0.0.0",
                "--db",
                str(tmp_path / "sessions.db"),
                "--log-file",
                str(tmp_path / "server.log"),
            ],
        )
        assert result.exit_code == 2, result.output
        assert "non-loopback" in result.stderr


class FailingLoop:
    async def run(self, agent, session_id, user_message, *, already_persisted=False, turn_id=None):
        yield TurnFailed(reason=TurnFailureReason.BACKEND_ERROR, detail="boom")


class ScriptedLoop:
    """A loop that streams scripted text deltas."""

    def __init__(self, text: str = "hello back"):
        self._text = text

    async def run(self, agent, session_id, user_message, *, already_persisted=False, turn_id=None):
        yield TurnStarted(turn_id="t-1", session_id=session_id, agent_id=agent.id)
        for chunk in self._text.split(" "):
            yield ModelDelta(step=1, text=chunk + " ", author=agent_author("a-1"))
        message = AssistantMessage(id="m-1", content=(TextPart(self._text),))
        yield TurnFinished(message=message)


_VALID_BACKEND_IDS = {"stub", "other"}


async def load_graph_stub(
    backend_id,
    config_path=None,
    system_prompt="",
    max_steps=100,
    db=None,
    ephemeral=False,
    session=None,
    last=False,
    title=None,
):
    if backend_id not in _VALID_BACKEND_IDS:
        raise ConfigError(f"unknown backend id {backend_id!r}")
    store = InMemorySessionStore()
    agent = AgentConfig(id="agent-1", name="aodev", backend_id=backend_id)
    stored = await store.create(agent)
    graph = SimpleNamespace(
        loop=ScriptedLoop(),
        agent=agent,
        session_id=stored.id,
        project_id=None,
    )
    return graph, make_loaded_backends(), store, None, None


async def load_graph_failing(*args, **kwargs):
    store = InMemorySessionStore()
    agent = AgentConfig(id="agent-1", name="aodev")
    stored = await store.create(agent)
    graph = SimpleNamespace(
        loop=FailingLoop(),
        agent=agent,
        session_id=stored.id,
        project_id=None,
    )
    return graph, make_loaded_backends(), store, None, None


def make_loaded_backends():
    stub = StubInferenceBackend("stub")
    return LoadedBackends(
        configs=(
            BackendConfig(id="stub", kind="stub"),
            BackendConfig(id="other", kind="stub"),
        ),
        backends={"stub": stub, "other": stub},
    )


def test_run_prints_the_reply_and_exits_zero(tmp_path, monkeypatch):
    seen = {}

    async def load_graph(*args):
        seen["max_steps"] = args[3]
        return await load_graph_stub(*args)

    monkeypatch.setattr(cli, "_load_graph", load_graph)

    result = runner.invoke(
        app=cli.app,
        args=["run", "hello", "--log-file", str(tmp_path / "aodev.log")],
    )

    assert result.exit_code == 0
    assert "hello back" in result.stdout
    assert seen["max_steps"] is None


def test_run_failure_prints_reason_and_detail_to_stderr(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "_load_graph", load_graph_failing)

    result = runner.invoke(
        app=cli.app,
        args=["run", "hello", "--log-file", str(tmp_path / "aodev.log")],
    )

    assert result.exit_code == 1
    assert result.stdout == ""
    assert "backend_error" in result.stderr
    assert "boom" in result.stderr


def test_max_steps_zero_is_a_usage_error(tmp_path):
    result = runner.invoke(
        app=cli.app,
        args=["run", "hello", "--max-steps", "0", "--log-file", str(tmp_path / "aodev.log")],
    )

    assert result.exit_code == 2
    assert result.stdout == ""


def test_stdout_carries_only_the_reply_with_logging_and_events(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "_load_graph", load_graph_stub)

    result = runner.invoke(
        app=cli.app,
        args=[
            "run",
            "hello",
            "--log-file",
            str(tmp_path / "aodev.log"),
            "--verbose",
            "--show-events",
        ],
    )

    assert result.exit_code == 0
    assert "hello back" in result.stdout
    assert "TurnStarted" not in result.stdout
    assert "TurnStarted" in result.stderr


def test_chat_shares_history_between_lines(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "_load_graph", load_graph_stub)
    config = tmp_path / "catalog.toml"
    config.write_text(f'[disk_skills]\nworkspace_roots = ["{tmp_path}"]\n', encoding="utf-8")

    result = runner.invoke(
        app=cli.app,
        args=["chat", "--config", str(config), "--log-file", str(tmp_path / "aodev.log")],
        input="first line\nsecond line\n",
    )

    assert result.exit_code == 0
    assert "hello back" in result.stdout


def test_chat_stops_at_a_blank_line(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "_load_graph", load_graph_stub)

    result = runner.invoke(
        app=cli.app,
        args=["chat", "--log-file", str(tmp_path / "aodev.log")],
        input="first line\n\nafter blank\n",
    )

    assert result.exit_code == 0
    assert result.stdout.count("hello back") == 1
    assert "after blank" not in result.stdout


def test_chat_stops_at_end_of_input(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "_load_graph", load_graph_stub)

    result = runner.invoke(
        app=cli.app,
        args=["chat", "--log-file", str(tmp_path / "aodev.log")],
        input="only line\n",
    )

    assert result.exit_code == 0
    assert result.stdout.count("hello back") == 1


@pytest.mark.parametrize(("command", "input_text"), [("run", None), ("chat", "hello\n\n")])
def test_cli_retains_interrupted_output_and_reports_repetition(
    tmp_path, monkeypatch, command, input_text
):
    from aodev_core.domain import Done, ReasoningDelta, ReasoningPart
    from aodev_store import SqliteSessionStore

    # 130 code points, so eight consecutive copies trip the default thresholds.
    unit = "".join(str(index) for index in range(70))

    async def stream(self, request):
        text = unit * 8
        for index in range(0, len(text), 64):
            yield ReasoningDelta(text[index : index + 64], incremental=True)
        yield Done()

    monkeypatch.setattr(StubInferenceBackend, "stream", stream)
    db = str(tmp_path / "sessions.db")
    args = [command, "hello"] if command == "run" else [command]
    result = runner.invoke(
        cli.app,
        [*args, "--log-file", str(tmp_path / "aodev.log")],
        input=input_text,
        env=_aodev_db_env(tmp_path, db),
    )

    assert result.exit_code == 1, result.output
    assert "repetition_detected" in result.stderr

    # The repeating sample stays out of the failure channel and the log file.
    sample = unit[:80]
    assert sample not in result.stdout
    assert sample not in result.stderr
    assert sample not in (tmp_path / "aodev.log").read_text(encoding="utf-8")

    # The partial assistant message is retained in the session.

    async def read_session():
        store = SqliteSessionStore(db)
        try:
            page = await store.list(limit=1)
            return await store.get(page.items[0].id)
        finally:
            await store.aclose()

    session = asyncio.run(read_session())
    assert [message.role for message in session.messages] == ["user", "assistant"]
    assistant = session.messages[1]
    generation = assistant.generation
    assert generation is not None
    assert generation.finish_reason == "interrupted"
    interruption = generation.interruption
    assert interruption is not None
    assert interruption.kind == "repetition_detected"
    assert interruption.part == "reasoning"
    assert interruption.sample == sample
    assert interruption.turn_id == assistant.turn_id == session.messages[0].turn_id
    reasoning = "".join(part.text for part in assistant.content if isinstance(part, ReasoningPart))
    assert reasoning == unit * 8
    assert assistant.text == ""


def test_option_overrides_environment(tmp_path, monkeypatch):
    recorded = {}

    def fake_setup(resolved, *, console=False):
        recorded["log_file"] = Path(resolved.get("logging", "file"))
        recorded["level"] = resolved.get("logging", "level")

    monkeypatch.setattr(cli, "setup_resolved_logging", fake_setup)
    monkeypatch.setattr(cli, "_load_graph", load_graph_stub)
    env_file = tmp_path / "env.log"
    option_file = tmp_path / "option.log"

    result = runner.invoke(
        app=cli.app,
        args=[
            "run",
            "hello",
            "--log-file",
            str(option_file),
            "--log-level",
            "INFO",
        ],
        env={"AODEV_LOG_FILE": str(env_file), "AODEV_LOG_LEVEL": "DEBUG"},
    )

    assert result.exit_code == 0
    assert recorded["log_file"] == option_file
    assert recorded["level"] == "INFO"


def test_environment_overrides_defaults(tmp_path, monkeypatch):
    recorded = {}

    def fake_setup(resolved, *, console=False):
        recorded["log_file"] = Path(resolved.get("logging", "file"))
        recorded["level"] = resolved.get("logging", "level")

    monkeypatch.setattr(cli, "setup_resolved_logging", fake_setup)
    monkeypatch.setattr(cli, "_load_graph", load_graph_stub)
    env_file = tmp_path / "env.log"

    result = runner.invoke(
        app=cli.app,
        args=["run", "hello"],
        env={"AODEV_LOG_FILE": str(env_file), "AODEV_LOG_LEVEL": "DEBUG"},
    )

    assert result.exit_code == 0
    assert recorded["log_file"] == env_file
    assert recorded["level"] == "DEBUG"


def test_invalid_log_level_is_a_usage_error(tmp_path, monkeypatch):
    def fail_if_wired(**kwargs):
        raise AssertionError("the command body must not run")

    monkeypatch.setattr(cli, "_load_graph", fail_if_wired)

    result = runner.invoke(
        app=cli.app,
        args=["run", "hello", "--log-level", "NOT_A_LEVEL"],
    )

    assert result.exit_code == 2
    assert result.stdout == ""


def test_event_lines_are_cyan_when_color_is_forced(tmp_path, monkeypatch):
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setattr(cli, "_load_graph", load_graph_stub)

    result = runner.invoke(
        app=cli.app,
        args=[
            "run",
            "hello",
            "--log-file",
            str(tmp_path / "aodev.log"),
            "--show-events",
        ],
        color=True,
    )

    assert result.exit_code == 0
    assert "TurnStarted" in result.stderr or "ModelDelta" in result.stderr
    assert "\x1b[36m" in result.stderr
    assert "\x1b[" not in result.stdout


def test_failure_is_red_when_color_is_forced(tmp_path, monkeypatch):
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setattr(cli, "_load_graph", load_graph_failing)

    result = runner.invoke(
        app=cli.app,
        args=["run", "hello", "--log-file", str(tmp_path / "aodev.log")],
        color=True,
    )

    assert result.exit_code == 1
    assert "backend_error" in result.stderr
    assert "\x1b[31m" in result.stderr
    assert "\x1b[" not in result.stdout


def test_piped_output_has_no_ansi(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "_load_graph", load_graph_stub)

    result = runner.invoke(
        app=cli.app,
        args=[
            "run",
            "hello",
            "--log-file",
            str(tmp_path / "aodev.log"),
            "--verbose",
            "--show-events",
        ],
    )

    assert result.exit_code == 0
    assert "\x1b[" not in result.stdout
    assert "\x1b[" not in result.stderr


def test_no_color_environment_disables_color(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "_load_graph", load_graph_stub)

    result = runner.invoke(
        app=cli.app,
        args=[
            "run",
            "hello",
            "--log-file",
            str(tmp_path / "aodev.log"),
            "--show-events",
        ],
        env={"NO_COLOR": "1"},
        color=True,
    )

    assert result.exit_code == 0
    assert "TurnStarted" in result.stderr or "ModelDelta" in result.stderr
    assert "\x1b[" not in result.stderr


def test_config_error_exits_two(tmp_path, monkeypatch):
    config = tmp_path / "bad.toml"
    config.write_text("[broken\n", encoding="utf-8")

    result = runner.invoke(
        app=cli.app,
        args=[
            "run",
            "hello",
            "--config",
            str(config),
            "--log-file",
            str(tmp_path / "aodev.log"),
        ],
    )

    assert result.exit_code == 2
    assert result.stdout == ""
    assert "configuration error" in result.stderr


def test_unknown_backend_exits_two(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "_load_graph", load_graph_stub)

    result = runner.invoke(
        app=cli.app,
        args=[
            "run",
            "hello",
            "--backend",
            "no-such-backend",
            "--log-file",
            str(tmp_path / "aodev.log"),
        ],
    )

    assert result.exit_code == 2
    assert result.stdout == ""
    assert "unknown backend" in result.stderr


def test_backends_list(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "_load_graph", load_graph_stub)

    result = runner.invoke(
        app=cli.app,
        args=["backends", "list", "--log-file", str(tmp_path / "aodev.log")],
    )

    assert result.exit_code == 0
    assert result.stdout == ""
    assert "stub" in result.stderr


def test_backends_list_default_stub(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "_load_graph", load_graph_stub)

    result = runner.invoke(
        app=cli.app,
        args=["backends", "list", "--log-file", str(tmp_path / "aodev.log")],
    )

    assert result.exit_code == 0
    assert result.stdout == ""


def test_backends_check_ready(tmp_path, monkeypatch):
    loaded = make_loaded_backends()

    def fake_load(config=None):
        return loaded

    monkeypatch.setattr(cli, "load_backends_from_data", lambda _data: loaded)

    result = runner.invoke(
        app=cli.app,
        args=["backends", "check", "stub", "--log-file", str(tmp_path / "aodev.log")],
    )

    assert result.exit_code == 0
    assert result.stdout == ""


def test_backends_check_unknown_id_exits_two(tmp_path, monkeypatch):
    loaded = make_loaded_backends()

    def fake_load(config=None):
        return loaded

    monkeypatch.setattr(cli, "load_backends_from_data", lambda _data: loaded)

    result = runner.invoke(
        app=cli.app,
        args=["backends", "check", "no-such", "--log-file", str(tmp_path / "aodev.log")],
    )

    assert result.exit_code == 2
    assert result.stdout == ""


class LoadableBackend:
    """A mock backend that simulates loading a model."""

    def __init__(self, load_called: bool = False) -> None:
        self.load_called = load_called

    async def check(self, load: bool = False):
        self.load_called = load
        from aodev_core.domain import BackendStatus

        if load:
            return BackendStatus(
                ok=True,
                detail="model /models/llama.gguf is available "
                "(loaded in 123ms, GPU offload: n_gpu_layers=-1)",
            )
        return BackendStatus(ok=True, detail="model /models/llama.gguf is available (100 bytes)")


def test_backends_check_load_llamacpp(tmp_path, monkeypatch):
    backend = LoadableBackend(load_called=False)
    loaded = LoadedBackends(
        configs=(BackendConfig(id="llamacpp", kind="llamacpp"),),
        backends={"llamacpp": backend},
    )

    monkeypatch.setattr(cli, "load_backends_from_data", lambda _data: loaded)

    result = runner.invoke(
        app=cli.app,
        args=[
            "backends",
            "check",
            "llamacpp",
            "--load",
            "--log-file",
            str(tmp_path / "aodev.log"),
        ],
    )

    assert result.exit_code == 0
    assert result.stdout == ""
    assert backend.load_called is True
    assert "loaded in 123ms" in result.stderr


def test_backends_check_without_load_does_not_load(tmp_path, monkeypatch):
    backend = LoadableBackend(load_called=False)
    loaded = LoadedBackends(
        configs=(BackendConfig(id="llamacpp", kind="llamacpp"),),
        backends={"llamacpp": backend},
    )

    monkeypatch.setattr(cli, "load_backends_from_data", lambda _data: loaded)

    result = runner.invoke(
        app=cli.app,
        args=["backends", "check", "llamacpp", "--log-file", str(tmp_path / "aodev.log")],
    )

    assert result.exit_code == 0
    assert result.stdout == ""
    assert backend.load_called is False


def test_backends_check_stub_load_is_noop(tmp_path, monkeypatch):
    loaded = make_loaded_backends()

    def fake_load(config=None):
        return loaded

    monkeypatch.setattr(cli, "load_backends_from_data", fake_load)

    result = runner.invoke(
        app=cli.app,
        args=[
            "backends",
            "check",
            "stub",
            "--load",
            "--log-file",
            str(tmp_path / "aodev.log"),
        ],
    )

    assert result.exit_code == 0
    assert result.stdout == ""


def test_backends_check_reflection_probes_metadata_only_with_model(tmp_path, monkeypatch):
    """`backends check` probes model metadata only when a model is configured."""

    import httpx
    from aodev_inference.reflection import ReflectionBackend

    requested: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        return httpx.Response(
            200,
            json={"id": "Beam-1.0-501B-A23B", "object": "model"},
            request=request,
        )

    backend = ReflectionBackend(
        backend_id="reflection",
        model="Beam-1.0-501B-A23B",
        api_key="fixture-credential",
        transport=httpx.MockTransport(handler),
    )
    loaded = LoadedBackends(
        configs=(BackendConfig(id="reflection", kind="reflection"),),
        backends={"reflection": backend},
    )
    monkeypatch.setattr(cli, "load_backends_from_data", lambda _data: loaded)

    result = runner.invoke(
        app=cli.app,
        args=["backends", "check", "reflection", "--log-file", str(tmp_path / "aodev.log")],
    )

    assert result.exit_code == 0
    assert result.stdout == ""
    assert requested == ["https://api.reflection.ai/openai/v1/models/Beam-1.0-501B-A23B"]
    assert "Reflection default model 'Beam-1.0-501B-A23B' is available" in result.stderr


def test_backends_check_reflection_without_model_never_dials_out(tmp_path, monkeypatch):
    """A Reflection backend without a configured model fails without any request."""

    import httpx
    from aodev_inference.reflection import ReflectionBackend

    async def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        raise AssertionError("no model metadata request is allowed without a model")

    backend = ReflectionBackend(
        backend_id="reflection",
        model=None,
        api_key="fixture-credential",
        transport=httpx.MockTransport(handler),
    )
    loaded = LoadedBackends(
        configs=(BackendConfig(id="reflection", kind="reflection"),),
        backends={"reflection": backend},
    )
    monkeypatch.setattr(cli, "load_backends_from_data", lambda _data: loaded)

    result = runner.invoke(
        app=cli.app,
        args=["backends", "check", "reflection", "--log-file", str(tmp_path / "aodev.log")],
    )

    assert result.exit_code == 1
    assert result.stdout == ""
    assert "not configured" in result.stderr


class _CatalogBackendWithoutDefault:
    """A mock catalog backend whose default is unset."""

    def __init__(self, detail: str) -> None:
        self.detail = detail

    async def check(self, load: bool = False):
        from aodev_core.domain import BackendStatus

        return BackendStatus(ok=False, detail=self.detail)


def test_backends_check_ollama_without_default_names_model_option(tmp_path, monkeypatch):
    backend = _CatalogBackendWithoutDefault(
        "The backend's default model is not configured. This check did not probe the provider. "
        "Select a catalog model for the agent, or set model in the backend configuration "
        "to check the default."
    )
    loaded = LoadedBackends(
        configs=(BackendConfig(id="ollama", kind="ollama"),),
        backends={"ollama": backend},
    )
    monkeypatch.setattr(cli, "load_backends_from_data", lambda _data: loaded)

    result = runner.invoke(
        app=cli.app,
        args=["backends", "check", "ollama", "--log-file", str(tmp_path / "aodev.log")],
    )

    assert result.exit_code == 1
    assert result.stdout == ""
    assert "set model in the backend configuration" in result.stderr


class _LlamaCppWithoutSource:
    """A mock llama.cpp backend with neither model_path nor model."""

    async def check(self, load: bool = False):
        from aodev_core.domain import BackendStatus

        return BackendStatus(
            ok=False,
            detail=(
                "A llama.cpp backend model source is required. Set model_path to a GGUF file "
                "or model to a Hugging Face model ID in the backend configuration."
            ),
        )


def test_backends_check_llamacpp_without_source_names_options(tmp_path, monkeypatch):
    backend = _LlamaCppWithoutSource()
    loaded = LoadedBackends(
        configs=(BackendConfig(id="llamacpp", kind="llamacpp"),),
        backends={"llamacpp": backend},
    )
    monkeypatch.setattr(cli, "load_backends_from_data", lambda _data: loaded)

    result = runner.invoke(
        app=cli.app,
        args=[
            "backends",
            "check",
            "llamacpp",
            "--log-file",
            str(tmp_path / "aodev.log"),
        ],
    )

    assert result.exit_code == 1
    assert result.stdout == ""
    assert "Set model_path to a GGUF file" in result.stderr
    assert "or model to a Hugging Face model ID" in result.stderr


@pytest.mark.parametrize("direct_key", [None, "example-direct-secret"])
def test_openrouter_cli_uses_configured_credential_without_eager_network(
    tmp_path, monkeypatch, direct_key
):
    import httpx

    env_key = "example-environment-secret"
    monkeypatch.setenv("OPENROUTER_API_KEY", env_key)
    managed = tmp_path / "aodev.toml"
    managed.write_text(
        '[[backends]]\nid = "hosted"\nkind = "openrouter"\nmodel = "vendor/model"\n'
        'api_key_env = "OPENROUTER_API_KEY"\n'
        + (f'api_key = "{direct_key}"\n' if direct_key else ""),
        encoding="utf-8",
    )
    requests = []

    async def send(_client, request, **_kwargs):
        requests.append(request.url.path)
        assert request.headers["Authorization"] == f"Bearer {direct_key or env_key}"
        assert request.method == "GET"
        if request.url.path == "/api/v1/key":
            return httpx.Response(200, json={"data": {"label": "test"}})
        assert request.url.path == "/api/v1/models"
        return httpx.Response(200, json={"data": [{"id": "vendor/model"}]})

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    log_file = tmp_path / "cli.log"
    common = ["--data-dir", str(tmp_path), "--log-file", str(log_file)]
    listed = runner.invoke(cli.app, ["backends", "list", *common])
    assert listed.exit_code == 0, listed.output
    assert "hosted\topenrouter" in listed.stderr
    assert requests == []
    checked = runner.invoke(cli.app, ["backends", "check", "hosted", *common])
    assert checked.exit_code == 0, checked.output
    assert requests == ["/api/v1/key", "/api/v1/models"]
    for key in (env_key, direct_key):
        if key:
            assert key not in listed.output + checked.output + log_file.read_text(encoding="utf-8")


def test_hf_cache_list_empty(tmp_path, monkeypatch):
    """Empty HF cache lists with informational message."""
    monkeypatch.setattr(cli.hf_cache, "list_cache", lambda cache_dir=None: [])

    result = runner.invoke(
        app=cli.app,
        args=["hf", "cache", "list", "--log-file", str(tmp_path / "aodev.log")],
    )

    assert result.exit_code == 0
    assert result.stdout == ""
    assert "Models:" in result.stderr
    assert "(empty)" in result.stderr


def test_hf_cache_list_with_models(tmp_path, monkeypatch):
    """List cached models with model ID, path, and size."""
    from aodev_server.hf_cache import CachedModel

    models = [
        CachedModel(
            model_id="meta-llama/Llama-2-7b-chat-hf",
            path="/cache/models--meta-llama--Llama-2-7b-chat-hf",
            size_bytes=1024,
        ),
        CachedModel(
            model_id="mistralai/Mistral-7B-v0.1",
            path="/cache/models--mistralai--Mistral-7B-v0.1",
            size_bytes=2048,
        ),
    ]
    monkeypatch.setattr(cli.hf_cache, "list_cache", lambda cache_dir=None: models)

    result = runner.invoke(
        app=cli.app,
        args=["hf", "cache", "list", "--log-file", str(tmp_path / "aodev.log")],
    )

    assert result.exit_code == 0
    assert result.stdout == ""
    assert "meta-llama/Llama-2-7b-chat-hf" in result.stderr
    assert "mistralai/Mistral-7B-v0.1" in result.stderr
    assert "1.0 KB" in result.stderr
    assert "2.0 KB" in result.stderr


def _session_id_from_stderr(result) -> str:
    assert result.stderr.strip()
    return result.stderr.strip().split("session ", 1)[1]


def test_run_creates_session_and_prints_id_to_stderr(tmp_path):
    db = tmp_path / "sessions.db"
    result = runner.invoke(
        app=cli.app,
        args=[
            "run",
            "hello",
            "--db",
            str(db),
            "--log-file",
            str(tmp_path / "aodev.log"),
        ],
    )
    assert result.exit_code == 0
    assert result.stdout.strip()
    session_id = _session_id_from_stderr(result)
    assert session_id
    assert os.path.exists(db)
    with sqlite3.connect(db) as connection:
        (turn,) = connection.execute(
            "SELECT id, status, input_message_id FROM turns WHERE session_id = ?", (session_id,)
        ).fetchall()
        assert turn[1] == "finished"
        assert connection.execute(
            "SELECT id, turn_id FROM messages WHERE session_id = ? AND role = 'user'", (session_id,)
        ).fetchall() == [(turn[2], turn[0])]


def test_run_continue_by_full_id(tmp_path):
    db = tmp_path / "sessions.db"
    log = tmp_path / "aodev.log"
    first = runner.invoke(
        app=cli.app, args=["run", "first", "--db", str(db), "--log-file", str(log)]
    )
    assert first.exit_code == 0
    session_id = _session_id_from_stderr(first)

    second = runner.invoke(
        app=cli.app,
        args=[
            "run",
            "second",
            "--session",
            session_id,
            "--db",
            str(db),
            "--log-file",
            str(log),
        ],
    )
    assert second.exit_code == 0
    assert second.stdout.strip()


def test_run_continue_by_unique_prefix(tmp_path):
    db = tmp_path / "sessions.db"
    log = tmp_path / "aodev.log"
    first = runner.invoke(
        app=cli.app, args=["run", "first", "--db", str(db), "--log-file", str(log)]
    )
    assert first.exit_code == 0
    session_id = _session_id_from_stderr(first)

    second = runner.invoke(
        app=cli.app,
        args=[
            "run",
            "second",
            "--session",
            session_id[:4],
            "--db",
            str(db),
            "--log-file",
            str(log),
        ],
    )
    assert second.exit_code == 0


def test_run_continue_with_last(tmp_path):
    db = tmp_path / "sessions.db"
    log = tmp_path / "aodev.log"
    first = runner.invoke(
        app=cli.app, args=["run", "first", "--db", str(db), "--log-file", str(log)]
    )
    assert first.exit_code == 0

    second = runner.invoke(
        app=cli.app,
        args=["run", "second", "--last", "--db", str(db), "--log-file", str(log)],
    )
    assert second.exit_code == 0


def test_run_system_prompt_rejected_on_continue(tmp_path):
    db = tmp_path / "sessions.db"
    log = tmp_path / "aodev.log"
    first = runner.invoke(
        app=cli.app, args=["run", "hello", "--db", str(db), "--log-file", str(log)]
    )
    assert first.exit_code == 0
    session_id = _session_id_from_stderr(first)

    second = runner.invoke(
        app=cli.app,
        args=[
            "run",
            "hi",
            "--session",
            session_id,
            "--system-prompt",
            "x",
            "--db",
            str(db),
            "--log-file",
            str(log),
        ],
    )
    assert second.exit_code == 2
    assert second.stdout == ""


def test_session_and_last_are_mutually_exclusive(tmp_path):
    db = tmp_path / "sessions.db"
    log = tmp_path / "aodev.log"
    first = runner.invoke(
        app=cli.app, args=["run", "hello", "--db", str(db), "--log-file", str(log)]
    )
    assert first.exit_code == 0
    session_id = _session_id_from_stderr(first)

    result = runner.invoke(
        app=cli.app,
        args=[
            "run",
            "hi",
            "--session",
            session_id,
            "--last",
            "--db",
            str(db),
            "--log-file",
            str(log),
        ],
    )
    assert result.exit_code == 2
    assert result.stdout == ""


def test_unknown_session_exits_two(tmp_path):
    db = tmp_path / "sessions.db"
    result = runner.invoke(
        app=cli.app,
        args=[
            "run",
            "hello",
            "--session",
            "does-not-exist",
            "--db",
            str(db),
            "--log-file",
            str(tmp_path / "aodev.log"),
        ],
    )
    assert result.exit_code == 2
    assert result.stdout == ""


def test_ephemeral_leaves_no_database_file(tmp_path):
    db = tmp_path / "should_not_exist.db"
    result = runner.invoke(
        app=cli.app,
        args=[
            "run",
            "hello",
            "--db",
            str(db),
            "--ephemeral",
            "--data-dir",
            str(tmp_path),
            "--log-file",
            str(tmp_path / "aodev.log"),
        ],
    )
    assert result.exit_code == 0
    assert result.stdout.strip()
    assert recalled_texts(result.stdout) == []
    assert not os.path.exists(db)
    assert not (tmp_path / "memory.db").exists()


@pytest.mark.parametrize("command", [("run", "tea"), ("chat",), ("serve", "--no-auth")])
def test_memory_path_cannot_alias_session_database(tmp_path, command):
    result = runner.invoke(
        cli.app,
        [
            *command,
            "--data-dir",
            str(tmp_path),
            "--db",
            str(tmp_path / "memory.db"),
            "--log-file",
            str(tmp_path / "aodev.log"),
        ],
    )
    assert result.exit_code == 2, result.output
    assert "session database path must differ" in result.stderr
    assert not (tmp_path / "memory.db").exists()


@pytest.mark.parametrize("link", ["symlink", "hardlink"])
def test_configured_memory_path_cannot_alias_existing_session_database(tmp_path, monkeypatch, link):
    session = tmp_path / "sessions.db"
    session.write_bytes(b"existing contents")
    alias = tmp_path / "alias.db"
    if link == "symlink":
        alias.symlink_to(session)
    else:
        alias.hardlink_to(session)
    monkeypatch.setenv("AODEV_MEMORY_PATH", str(alias))

    result = _run_cli(tmp_path, session, "run", "tea")

    assert result.exit_code == 2, result.output
    assert "memory.path" in result.stderr
    assert "session database path must differ" in result.stderr
    assert session.read_bytes() == b"existing contents"


@pytest.mark.parametrize("profile", ["run", "serve"])
def test_stub_profiles_do_not_open_custom_memory(tmp_path, monkeypatch, profile):
    memory = tmp_path / "custom.db"
    monkeypatch.setenv("AODEV_MEMORY_PATH", str(memory))

    class Server:
        started = False

        def __init__(self, config):
            self.config = config

        async def serve(self):
            self.started = True

    monkeypatch.setattr(cli.uvicorn, "Server", Server)
    args = ["run", "tea", "--ephemeral"] if profile == "run" else ["serve", "--conformance"]
    result = runner.invoke(
        cli.app, [*args, "--data-dir", str(tmp_path), "--log-file", str(tmp_path / "aodev.log")]
    )

    assert result.exit_code == 0, result.output
    assert not memory.exists()
    assert not (tmp_path / "memory.db").exists()


def test_chat_uses_shared_memory_across_workspace_tool_rebuilds(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    path = data_dir / "memory.db"
    config = tmp_path / "extra.toml"
    workspace = tmp_path / "work"
    workspace.mkdir()
    config.write_text(f'[workspace]\nroot = "{workspace}"\n', encoding="utf-8")
    workspace_id = cli.resolve_skill_context(workspace).workspace_id
    assert workspace_id is not None
    store = SqliteMemoryStore(path)

    async def seed() -> None:
        await store.add(
            MemoryInput(
                "sencha gyokuro are green teas",
                MemoryScope(MemoryScopeKind.workspace, workspace_id),
            )
        )
        await store.add(
            MemoryInput("sencha unrelatedproject", MemoryScope(MemoryScopeKind.project, "other"))
        )

    asyncio.run(seed())
    digest_reads = []
    list_memory = SqliteMemoryStore.list

    async def capture(self, limit, cursor=None, *, query):
        page = await list_memory(self, limit, cursor, query=query)
        digest_reads.append((self, [record.text for record in page.items]))
        return page

    monkeypatch.setattr(SqliteMemoryStore, "list", capture)
    db = tmp_path / "override" / "sessions.db"
    args = [
        "--data-dir",
        str(data_dir),
        "--db",
        str(db),
        "--config",
        str(config),
        "--log-file",
        str(tmp_path / "aodev.log"),
    ]
    result = runner.invoke(cli.app, ["chat", *args], input="hello\ngoodbye\n")
    assert result.exit_code == 0, result.output
    assert set(recalled_texts(result.stdout)) == {"sencha gyokuro are green teas"}
    assert len(digest_reads) == 2 and digest_reads[0][0] is digest_reads[1][0]
    assert [texts for _, texts in digest_reads] == [["sencha gyokuro are green teas"]] * 2
    assert db.exists()
    assert not (db.parent / "memory.db").exists()

    snapshot = path.read_bytes()
    ephemeral = runner.invoke(cli.app, ["run", "sencha", *args, "--ephemeral"])
    assert ephemeral.exit_code == 0, ephemeral.output
    assert recalled_texts(ephemeral.stdout) == []
    assert path.read_bytes() == snapshot


def test_cli_workspace_starts_at_project_and_chat_resets_each_turn(tmp_path, monkeypatch):
    from aodev_store import SqliteSessionStore

    workspace = tmp_path / "workspace"
    project_dir = workspace / "project"
    (project_dir / "nested").mkdir(parents=True)
    (workspace / "nested").mkdir()
    config = tmp_path / "workspace.toml"
    config.write_text(f'[workspace]\nroot = "{workspace}"\n', encoding="utf-8")
    db = tmp_path / "sessions.db"
    context = resolve_skill_context(workspace)
    assert context.workspace_id is not None

    async def seed() -> tuple[str, str]:
        store = SqliteSessionStore(db)
        try:
            project = await register_project(
                store,
                Project("project", context.workspace_id, "Project", "project"),
                {context.workspace_id: workspace.resolve()},
            )
            agent = Agent("agent", "Agent", workspace_id=context.workspace_id)
            await store.create_agent(agent)
            project_session = await store.create_for_agent(
                agent.id, workspace_id=context.workspace_id, project_id=project.id
            )
            root_session = await store.create_for_agent(agent.id, workspace_id=context.workspace_id)
            return project_session.id, root_session.id
        finally:
            await store.aclose()

    project_session, root_session = asyncio.run(seed())
    starts: list[Path] = []

    async def capture(graph, user_input, *, show_events, store=None, turn_id=None):
        pwd = next(tool for tool in graph.loop._tools._tools.values() if isinstance(tool, PwdTool))
        cd = next(tool for tool in graph.loop._tools._tools.values() if isinstance(tool, CdTool))
        starts.append(pwd._workspace.absolute_cwd)
        await cd.invoke(ToolCall(id="navigate", name="cd", arguments={"path": "nested"}))
        return "ok"

    monkeypatch.setattr(cli, "_run_turn", capture)
    common = ["--db", str(db), "--config", str(config), "--log-file", str(tmp_path / "aodev.log")]
    project_run = runner.invoke(cli.app, ["run", "hello", "--session", project_session, *common])
    assert project_run.exit_code == 0, project_run.output
    root_run = runner.invoke(cli.app, ["run", "hello", "--session", root_session, *common])
    assert root_run.exit_code == 0, root_run.output
    chat = runner.invoke(
        cli.app, ["chat", "--session", project_session, *common], input="one\ntwo\n\n"
    )
    assert chat.exit_code == 0, chat.output

    assert starts == [project_dir, workspace, project_dir, project_dir]


def test_chat_continues_existing_session(tmp_path):
    db = tmp_path / "sessions.db"
    log = tmp_path / "aodev.log"
    first = runner.invoke(
        app=cli.app, args=["run", "hello", "--db", str(db), "--log-file", str(log)]
    )
    assert first.exit_code == 0
    session_id = _session_id_from_stderr(first)

    result = runner.invoke(
        app=cli.app,
        args=[
            "chat",
            "--session",
            session_id,
            "--db",
            str(db),
            "--log-file",
            str(log),
        ],
        input="hi\n",
    )
    assert result.exit_code == 0


def test_cli_continuation_reuses_the_current_body_of_a_loaded_skill(tmp_path, monkeypatch):
    from dataclasses import replace

    from aodev_core.domain import Done, Skill, TextDelta, ToolCallChunk
    from aodev_store import SqliteSessionStore

    db = tmp_path / "sessions.db"
    skill = Skill("plan", "planner", "Make a plan", "Original planning guidance.")

    async def seed():
        store = SqliteSessionStore(db)
        await store.create_skill(skill)
        await store.create_agent(
            Agent("agent", "Agent", skill_ids=(skill.id,), memory_save_on_events=False)
        )
        session = await store.create_for_agent("agent")
        await store.aclose()
        return session.id

    session_id = asyncio.run(seed())
    requests = []

    async def stream(self, request):
        requests.append(request)
        if len(requests) == 1:
            yield ToolCallChunk(ToolCall("load", "load_skill", {"skill_id": skill.name}))
        else:
            yield TextDelta("Paused for review.")
        yield Done()

    monkeypatch.setattr(StubInferenceBackend, "stream", stream)
    options = ["--session", session_id, "--log-file", str(tmp_path / "aodev.log")]
    env = _aodev_db_env(tmp_path, db)
    first = runner.invoke(cli.app, ["run", "Make a plan.", *options], env=env)
    assert first.exit_code == 0, first.output
    assert requests[-1].messages[-1].text == skill.body

    updated = "Stop once the plan is ready for review."

    async def update():
        store = SqliteSessionStore(db)
        await store.patch_skill(skill.id, lambda current: replace(current, body=updated))
        await store.aclose()

    asyncio.run(update())
    result = runner.invoke(cli.app, ["chat", *options], input="продолжай\n\n", env=env)
    assert result.exit_code == 0, result.output
    assert len(requests) == 3
    prompt = requests[-1].messages
    assert sum(message.text.count(updated) for message in prompt) == 1
    assert all(skill.body not in message.text for message in prompt)


def _aodev_db_env(tmp_path, db):
    env = dict(os.environ)
    env["AODEV_DATA_DIR"] = str(tmp_path / "data")
    env["AODEV_DB"] = str(db)
    return env


def _run_cli(tmp_path, db, *args):
    env = _aodev_db_env(tmp_path, db)
    return runner.invoke(
        cli.app,
        list(args) + ["--log-file", str(tmp_path / "aodev.log")],
        env=env,
    )


def _seed_sessions(db, ids):
    import sqlite3

    now = "2026-01-01T00:00:00+00:00"
    conn = sqlite3.connect(str(db))
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                agent_id TEXT NOT NULL,
                agent TEXT NOT NULL,
                title TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        for sid in ids:
            conn.execute(
                "INSERT INTO sessions (id, agent_id, agent, title, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (sid, "agent-1", "{}", "t", now, now),
            )
        conn.commit()
    finally:
        conn.close()


def test_sessions_list_shows_stored_sessions(tmp_path):
    db = tmp_path / "sessions.db"
    session_id = _create_cli_session(tmp_path, db, "hello")
    result = _run_cli(tmp_path, db, "sessions", "list")
    assert result.exit_code == 0
    assert session_id in result.output
    assert "agent-1" in result.output


def test_sessions_list_json(tmp_path):
    db = tmp_path / "sessions.db"
    session_id = _create_cli_session(tmp_path, db, "hello")
    result = _run_cli(tmp_path, db, "sessions", "list", "--json-output")
    assert result.exit_code == 0
    import json as _json

    data = _json.loads(result.output)
    assert len(data) == 1
    assert data[0]["id"] == session_id
    assert data[0]["agent_id"] == "agent-1"
    assert data[0]["message_count"] == 2


def test_sessions_show(tmp_path):
    db = tmp_path / "sessions.db"
    session_id = _create_cli_session(tmp_path, db, "hello")
    result = _run_cli(tmp_path, db, "sessions", "show", session_id)
    assert result.exit_code == 0
    assert session_id in result.output
    assert "agent-1" in result.output
    assert "messages=2" in result.output


def test_sessions_show_json(tmp_path):
    db = tmp_path / "sessions.db"
    session_id = _create_cli_session(tmp_path, db, "hello")
    result = _run_cli(tmp_path, db, "sessions", "show", session_id, "--json-output")
    assert result.exit_code == 0
    import json as _json

    data = _json.loads(result.output)
    assert data["id"] == session_id
    assert len(data["messages"]) == 2


def test_sessions_show_unknown_exits_two(tmp_path):
    db = tmp_path / "sessions.db"
    result = _run_cli(tmp_path, db, "sessions", "show", "does-not-exist")
    assert result.exit_code == 2
    assert "session not found" in result.stderr


def test_sessions_show_ambiguous_prefix_exits_two(tmp_path):
    db = tmp_path / "sessions.db"
    _seed_sessions(db, ["aaaa-1", "aaaa-2"])
    result = _run_cli(tmp_path, db, "sessions", "show", "aaaa")
    assert result.exit_code == 2
    assert "ambiguous" in result.stderr


def test_sessions_rename(tmp_path):
    db = tmp_path / "sessions.db"
    session_id = _create_cli_session(tmp_path, db, "hello")
    result = _run_cli(tmp_path, db, "sessions", "rename", session_id, "Renamed")
    assert result.exit_code == 0
    result = _run_cli(tmp_path, db, "sessions", "show", session_id)
    assert "Renamed" in result.output


def test_sessions_delete_yes(tmp_path):
    db = tmp_path / "sessions.db"
    session_id = _create_cli_session(tmp_path, db, "hello")
    result = _run_cli(tmp_path, db, "sessions", "delete", session_id, "--yes")
    assert result.exit_code == 0
    result = _run_cli(tmp_path, db, "sessions", "list")
    assert session_id not in result.output


def test_sessions_delete_unknown_exits_two(tmp_path):
    db = tmp_path / "sessions.db"
    result = _run_cli(tmp_path, db, "sessions", "delete", "does-not-exist", "--yes")
    assert result.exit_code == 2
    assert "session not found" in result.stderr


def test_sessions_export_json(tmp_path):
    db = tmp_path / "sessions.db"
    session_id = _create_cli_session(tmp_path, db, "hello")
    result = _run_cli(tmp_path, db, "sessions", "export", session_id)
    assert result.exit_code == 0
    import json as _json

    data = _json.loads(result.output)
    assert data["id"] == session_id


def test_sessions_export_markdown(tmp_path):
    db = tmp_path / "sessions.db"
    session_id = _create_cli_session(tmp_path, db, "hello")
    result = _run_cli(tmp_path, db, "sessions", "export", session_id, "--format", "markdown")
    assert result.exit_code == 0
    assert f"# {session_id}" in result.output


def test_sessions_export_unknown_format_exits_two(tmp_path):
    db = tmp_path / "sessions.db"
    session_id = _create_cli_session(tmp_path, db, "hello")
    result = _run_cli(tmp_path, db, "sessions", "export", session_id, "--format", "xml")
    assert result.exit_code == 2
    assert "unknown format" in result.stderr


def test_cli_continues_session_with_configured_integration(tmp_path, monkeypatch):
    from aodev_core.domain import Agent
    from aodev_core.integrations import IntegrationTool
    from aodev_core.tools import StubTool
    from aodev_server import integrations as integration_module
    from aodev_server.integrations import IntegrationDefinition
    from aodev_store import SqliteSessionStore

    definition = IntegrationDefinition(
        "fake",
        "Fake",
        "https://provider.example",
        lambda _endpoint, _key: (IntegrationTool("echo", StubTool("external_echo")),),
    )
    monkeypatch.setattr(integration_module, "BUILTIN_INTEGRATIONS", (definition,))
    database = tmp_path / "session.db"

    async def setup():
        store = SqliteSessionStore(database)
        service = integration_module.configured_integrations(store)
        assert service is not None
        await service.patch("fake", {"api_key": "private-fixture-key"})
        agent = await store.create_agent(Agent("agent", "Agent", integration_ids=("fake",)))
        session = await store.create_for_agent(agent.id)
        await store.aclose()
        return session.id

    session_id = asyncio.run(setup())
    result = _run_cli(
        tmp_path, database, "run", "/tool external_echo test", "--session", session_id
    )
    assert result.exit_code == 0, result.output
    assert "[stub-tool name=external_echo]" in result.output
    assert "private-fixture-key" not in result.output


def test_db_info(tmp_path):
    from aodev_store import sqlite as sqlite_store

    db = tmp_path / "sessions.db"
    _create_cli_session(tmp_path, db, "hello")
    result = _run_cli(tmp_path, db, "db", "info")
    assert result.exit_code == 0
    assert str(db) in result.output
    assert f"schema version: {sqlite_store.SCHEMA_VERSION}" in result.output
    assert "sessions: 1" in result.output
    assert "messages: 2" in result.output


def test_cli_continues_project_session_with_board_tools(tmp_path, monkeypatch):
    from aodev_core.domain import Done, TextDelta
    from aodev_server.kanban_tools import ADD, BOARD_GUIDES, FINISH, INSPECT, TAKE
    from aodev_store import SqliteSessionStore

    async def seed():
        store = SqliteSessionStore(tmp_path / "sessions.db")
        project = await store.create_project(Project("project", "workspace", "Project"))
        await store.set_board_enabled(project.workspace_id, project.id, True)
        session = await store.create(
            AgentConfig("agent", "Agent"),
            workspace_id=project.workspace_id,
            project_id=project.id,
        )
        await store.aclose()
        return session.id

    session_id = asyncio.run(seed())

    async def stream(self, request):
        assert {INSPECT, ADD, TAKE, FINISH, "load_skill"} <= {tool.name for tool in request.tools}
        assert all(
            name in request.messages[0].text
            for name, tool in BOARD_GUIDES.items()
            if tool in {INSPECT, ADD, TAKE, FINISH}
        )
        assert "editing-project-board-card" not in request.messages[0].text
        yield TextDelta("Board ready.")
        yield Done()

    monkeypatch.setattr(StubInferenceBackend, "stream", stream)
    result = _run_cli(
        tmp_path, tmp_path / "sessions.db", "run", "Check board", "--session", session_id
    )
    assert result.exit_code == 0, result.output
    assert result.stdout.strip() == "Board ready."


def _create_cli_session(tmp_path, db, prompt):
    result = _run_cli(tmp_path, db, "run", prompt)
    assert result.exit_code == 0
    return _session_id_from_stderr(result)


def test_reasoning_visibility_and_exports(tmp_path):
    import json

    db = tmp_path / "sessions.db"
    session_id = _create_cli_session(tmp_path, db, "/think secret")
    default = _run_cli(tmp_path, db, "sessions", "show", session_id)
    visible = _run_cli(tmp_path, db, "sessions", "show", session_id, "--reasoning", "--full")
    assert default.exit_code == visible.exit_code == 0
    assert "reasoning:" not in default.output
    assert "reasoning:" in visible.output
    assert "generation:" in visible.output
    json_export = _run_cli(tmp_path, db, "sessions", "export", session_id)
    messages = json.loads(json_export.output)["messages"]
    assert any(part["type"] == "reasoning" for message in messages for part in message["content"])
    assert any(message.get("generation") for message in messages)
    markdown = _run_cli(tmp_path, db, "sessions", "export", session_id, "--format", "markdown")
    assert "\n> " in markdown.output


def test_json_export_preserves_unknown_parts(tmp_path):
    import json
    import sqlite3

    db = tmp_path / "sessions.db"
    session_id = _create_cli_session(tmp_path, db, "hello")
    with sqlite3.connect(db) as connection:
        content = json.loads(
            connection.execute(
                "SELECT content_json FROM messages WHERE role='assistant'"
            ).fetchone()[0]
        )
        content.append({"type": "future", "nested": {"value": 1}})
        connection.execute(
            "UPDATE messages SET content_json=? WHERE role='assistant'", (json.dumps(content),)
        )
    result = _run_cli(tmp_path, db, "sessions", "export", session_id)
    assert result.exit_code == 0
    parts = json.loads(result.output)["messages"][-1]["content"]
    assert {"type": "future", "nested": {"value": 1}} in parts


def _write_workspace_config(tmp_path, body: str) -> Path:
    workspace = tmp_path / "workspace"
    workspace.mkdir(exist_ok=True)
    config = tmp_path / "aodev.toml"
    config.write_text(
        f'[[backends]]\nid = "stub"\nkind = "stub"\n[workspace]\nroot = "{workspace}"\n{body}',
        encoding="utf-8",
    )
    return config


def test_run_rejects_a_non_boolean_edit_setting(tmp_path):
    db = tmp_path / "sessions.db"
    config = _write_workspace_config(tmp_path, 'edit_enabled = "yes"\n')

    result = _run_cli(tmp_path, db, "run", "hello", "--config", str(config))

    assert result.exit_code == 2
    assert "edit_enabled must be a boolean" in result.stderr


def test_run_rejects_edit_enabled_without_a_workspace_root(tmp_path):
    db = tmp_path / "sessions.db"
    config = tmp_path / "aodev.toml"
    config.write_text(
        '[[backends]]\nid = "stub"\nkind = "stub"\n[workspace]\nedit_enabled = true\n',
        encoding="utf-8",
    )

    result = _run_cli(tmp_path, db, "run", "hello", "--config", str(config))

    assert result.exit_code == 2
    assert "edit_enabled requires [workspace].root" in result.stderr


def test_run_accepts_edit_enabled_with_a_workspace_root(tmp_path):
    db = tmp_path / "sessions.db"
    config = _write_workspace_config(tmp_path, "edit_enabled = true\n")

    result = _run_cli(tmp_path, db, "run", "hello", "--config", str(config))

    assert result.exit_code == 0
    assert "hello" in result.stdout


def test_run_rejects_non_boolean_write_setting(tmp_path):
    config = _write_workspace_config(tmp_path, 'write_enabled = "yes"\n')
    result = _run_cli(tmp_path, tmp_path / "sessions.db", "run", "hello", "--config", str(config))
    assert result.exit_code == 2
    assert "write_enabled must be a boolean" in result.stderr


def test_run_rejects_write_enabled_without_root(tmp_path):
    config = tmp_path / "aodev.toml"
    config.write_text(
        '[[backends]]\nid = "stub"\nkind = "stub"\n[workspace]\nwrite_enabled = true\n',
        encoding="utf-8",
    )
    result = _run_cli(tmp_path, tmp_path / "sessions.db", "run", "hello", "--config", str(config))
    assert result.exit_code == 2
    assert "write_enabled requires [workspace].root" in result.stderr


def test_run_accepts_write_enabled_with_root(tmp_path):
    config = _write_workspace_config(tmp_path, "write_enabled = true\n")
    result = _run_cli(tmp_path, tmp_path / "sessions.db", "run", "hello", "--config", str(config))
    assert result.exit_code == 0


def test_sessions_show_renders_known_and_fallback_author_labels(tmp_path):
    db = tmp_path / "sessions.db"
    session_id = _create_cli_session(tmp_path, db, "hello")
    result = _run_cli(tmp_path, db, "sessions", "show", session_id, "--full")
    assert result.exit_code == 0
    # The agent carries its known label; the human has none and falls back.
    assert "assistant (aodev):" in result.output
    assert "user (human:local-human):" in result.output


def test_markdown_export_identifies_every_message_author(tmp_path):
    db = tmp_path / "sessions.db"
    session_id = _create_cli_session(tmp_path, db, "hello")
    result = _run_cli(tmp_path, db, "sessions", "export", session_id, "--format", "markdown")
    assert result.exit_code == 0
    assert "## user (human:local-human)" in result.output
    assert "## assistant (aodev)" in result.output


def test_json_views_and_exports_retain_authors(tmp_path):
    import json

    db = tmp_path / "sessions.db"
    session_id = _create_cli_session(tmp_path, db, "hello")
    shown = json.loads(
        _run_cli(tmp_path, db, "sessions", "show", session_id, "--json-output").output
    )
    exported = json.loads(_run_cli(tmp_path, db, "sessions", "export", session_id).output)

    for view in (shown, exported):
        assert [message["author"] for message in view["messages"]] == [
            {"kind": "human", "id": "local-human"},
            {"kind": "agent", "id": "agent-1"},
        ]


def test_tool_result_shows_its_call_reference_and_author(tmp_path):
    import json
    import sqlite3

    db = tmp_path / "sessions.db"
    session_id = _create_cli_session(tmp_path, db, "hello")
    with sqlite3.connect(db) as connection:
        connection.execute(
            "UPDATE messages SET tool_calls=? WHERE role='assistant'",
            (json.dumps([{"id": "call-1", "name": "echo", "arguments": {}}]),),
        )
        connection.execute(
            "INSERT INTO messages (session_id, seq, id, role, content_json, tool_calls,"
            " tool_call_id, created_at, generation_json, author_json)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                session_id,
                99,
                "tool-1",
                "tool",
                json.dumps([{"type": "text", "text": "echoed"}]),
                "[]",
                "call-1",
                "2026-01-01T00:00:00+00:00",
                None,
                json.dumps({"kind": "tool", "id": "builtin_echo_0123456789abcdef"}),
            ),
        )
        connection.commit()

    shown = _run_cli(tmp_path, db, "sessions", "show", session_id, "--full")
    assert shown.exit_code == 0
    assert "tool call call-1 echo" in shown.output
    assert "(reply to call-1)" in shown.output
    assert "tool (tool:builtin_echo_0123456789abcdef)" in shown.output

    exported = _run_cli(tmp_path, db, "sessions", "export", session_id, "--format", "markdown")
    assert "## tool (tool:builtin_echo_0123456789abcdef)" in exported.output


def test_managed_memory_path_switches_on_restart(tmp_path, monkeypatch):
    applications = []

    class Server:
        started = False

        def __init__(self, config):
            applications.append(config.app)

        async def serve(self):
            self.started = True

    monkeypatch.setattr(cli.uvicorn, "Server", Server)
    monkeypatch.delenv("AODEV_MEMORY_PATH", raising=False)
    monkeypatch.delenv("AODEV_DB", raising=False)
    managed = tmp_path / "aodev.toml"
    session_path = tmp_path / "aodev.db"
    original = tmp_path / "memory.db"
    alternate = tmp_path / "other" / "custom.db"
    config_url = "/v1/system/config"
    stats_url = "/v1/memory/stats"
    entries_url = "/v2/memory/entries"
    entries_read_url = "/v1/memory/entries"
    args = ["--data-dir", str(tmp_path), "--log-file", str(tmp_path / "aodev.log")]

    def start():
        result = runner.invoke(cli.app, ["serve", "--no-auth", *args])
        assert result.exit_code == 0, result.output
        return TestClient(applications[-1], base_url="http://127.0.0.1")

    def memory_option(response):
        return next(
            option for option in response.json()["options"] if option["key"] == ["memory", "path"]
        )

    def patch(client, value, etag):
        return client.patch(
            config_url, json={"memory": {"path": value}}, headers={"If-Match": etag}
        )

    with start() as client:
        response = client.get(config_url)
        etag = response.headers["ETag"]
        option = memory_option(response)
        assert (option["value"], option["source"]) == (str(original), "default")
        assert "[memory]" not in managed.read_text()
        entry = client.post(entries_url, json={"text": "original entry"})
        assert entry.status_code == 201
        stats = client.get(stats_url).json()
        assert stats["storage_location"] == str(original.resolve())
        assert stats["storage_size_bytes"] > 0
        assert stats["total_entries"] == 1

        before = managed.read_bytes()
        files = set(tmp_path.glob("aodev.toml*"))
        for invalid in (
            "",
            "relative.db",
            str(tmp_path) + "\x00.db",
            str(tmp_path),
            str(session_path),
        ):
            rejected = patch(client, invalid, etag)
            assert rejected.status_code == 400, rejected.text
            assert rejected.json()["errors"] == ["memory.path"]
            assert managed.read_bytes() == before
            assert set(tmp_path.glob("aodev.toml*")) == files
        saved = patch(client, str(alternate), etag)
        assert saved.status_code == 200, saved.text
        assert saved.json()["changes"] == [
            {
                "key": ["memory", "path"],
                "stored_value": str(alternate),
                "effective_value": str(original),
                "restart_required": True,
            }
        ]
        assert memory_option(client.get(config_url))["pending_value"] == str(alternate)
        assert client.get(stats_url).json() == stats
        assert not alternate.parent.exists()

    with start() as client:
        response = client.get(config_url)
        option = memory_option(response)
        assert (option["value"], option["source"]) == (str(alternate), "managed")
        assert "pending_value" not in option
        stats = client.get(stats_url).json()
        assert stats["storage_location"] == str(alternate.resolve())
        assert stats["total_entries"] == 0
        assert client.post(entries_url, json={"text": "gyokuro custom entry"}).status_code == 201
        turn = runner.invoke(cli.app, ["run", "gyokuro", *args])
        assert turn.exit_code == 0, turn.output
        assert recalled_texts(turn.stdout) == ["gyokuro custom entry"]
        removed = patch(client, None, response.headers["ETag"])
        assert removed.status_code == 200, removed.text
        assert memory_option(client.get(config_url))["pending_value"] is None
        assert client.get(stats_url).json()["storage_location"] == str(alternate.resolve())

    with start() as client:
        assert memory_option(client.get(config_url))["value"] == str(original)
        assert client.get(f"{entries_read_url}/{entry.json()['id']}").json() == entry.json()
        assert alternate.exists()


@pytest.mark.parametrize("profile", ["regular", "legacy", "no-save", "conformance"])
def test_serve_wires_managed_configuration_profile(tmp_path, monkeypatch, profile):
    applications = []

    class Server:
        started = False

        def __init__(self, config):
            applications.append(config.app)

        async def serve(self):
            self.started = True

    monkeypatch.setattr(cli.uvicorn, "Server", Server)
    monkeypatch.setenv("AODEV_TOKEN", "configuration-test-bearer")
    managed = tmp_path / "aodev.toml"
    if profile == "legacy":
        managed.write_text('[[backends]]\nid = "legacy-stub"\nkind = "stub"\n', encoding="utf-8")
    args = [
        "serve",
        "--data-dir",
        str(tmp_path),
        "--log-file",
        str(tmp_path / "server.log"),
    ]
    if profile == "no-save":
        args.append("--config-no-save")
    elif profile == "conformance":
        args.append("--conformance")

    result = runner.invoke(cli.app, args)
    assert result.exit_code == 0, result.output
    assert managed.exists() == (profile in {"regular", "legacy"})
    assert (tmp_path / "memory.db").exists() == (profile != "conformance")
    url = "/v1/system/config"
    with TestClient(applications[0], base_url="http://127.0.0.1") as client:
        capabilities = client.get("/v1/info").json()["capabilities"]
        assert "system-configuration" in capabilities
        assert "agents" in capabilities
        assert ("system-configuration-write" in capabilities) == (profile != "conformance")
        assert ("openrouter-backend" in capabilities) == (profile != "conformance")
        assert ("opencode-backend" in capabilities) == (profile != "conformance")
        assert ("mcp-integrations" in capabilities) == (profile != "conformance")
        backends = client.get("/v1/backends").json()["backends"]
        # Saving startup seeds the missing kind as a disabled entry; the
        # read-only profiles add nothing to the managed file.
        for kind in ("openrouter", "opencode"):
            seeds = [backend for backend in backends if backend["kind"] == kind]
            assert [backend["id"] for backend in seeds] == (
                [kind] if profile in {"regular", "legacy"} else []
            )
        if profile == "legacy":
            assert any(backend["id"] == "legacy-stub" for backend in backends)
        if profile == "conformance":
            assert client.get("/v1/inventory").json()["memory"]["implementation"] == "in-memory"
            assert "ETag" not in client.get(url).headers
            assert client.patch(url, json={}).status_code == 405
            return
        unauthorized = client.patch(url, json={})
        assert unauthorized.status_code == 401
        assert unauthorized.headers["WWW-Authenticate"] == "Bearer"
        auth = {"Authorization": "Bearer configuration-test-bearer"}
        assert (
            client.get("/v1/inventory", headers=auth).json()["memory"]["implementation"] == "sqlite"
        )
        if profile in {"regular", "legacy"}:
            rows = [
                row
                for row in client.get(url, headers=auth).json()["options"]
                if row.get("backend_id") == "openrouter"
            ]
            kind = next(row for row in rows if row["key"] == ["kind"])
            enabled = next(row for row in rows if row["key"] == ["enabled"])
            assert (kind["value"], enabled["value"]) == ("openrouter", False)
        tag = client.get(url, headers=auth).headers["ETag"]
        response = client.patch(
            url,
            json={"server": {"web_palette": "sand"}},
            headers={**auth, "If-Match": tag},
        )
        if profile == "no-save":
            assert response.status_code == 403
            assert response.json()["code"] == "config_read_only"
            assert not managed.exists()
            assert not list(tmp_path.glob("*.bak-*"))
        else:
            assert response.status_code == 200, response.text
            assert response.headers["ETag"] != tag


def test_run_is_read_only_and_adds_no_backend_seeds(tmp_path):
    """A CLI turn resolves configuration read-only: no managed file, no seeds."""
    log_file = tmp_path / "cli.log"
    result = runner.invoke(
        cli.app,
        ["run", "hello", "--data-dir", str(tmp_path), "--log-file", str(log_file)],
    )
    assert result.exit_code == 0, result.output
    assert not (tmp_path / "aodev.toml").exists()
    assert not list(tmp_path.glob("aodev.toml.bak-*"))


@pytest.mark.parametrize("profile", ["regular", "conformance"])
def test_serve_disk_skill_catalog_startup_snapshot(tmp_path, monkeypatch, profile):
    monkeypatch.setenv("AODEV_DATA_DIR", str(tmp_path / "managed-data"))
    applications = []

    class Server:
        started = False

        def __init__(self, config):
            applications.append(config.app)

        async def serve(self):
            self.started = True

    monkeypatch.setattr(cli.uvicorn, "Server", Server)
    workspace = tmp_path / "workspace"
    project = tmp_path / "project"
    built_in = tmp_path / "application-skills"
    workspace_skill = workspace / ".claude/skills/shared.md"
    project_skill = project / ".agents/skills/shared.md"
    built_in_skill = built_in / ".agents/skills/shared.md"
    workspace_skill.parent.mkdir(parents=True)
    project_skill.parent.mkdir(parents=True)
    built_in_skill.parent.mkdir(parents=True)
    workspace_skill.write_text(
        "---\nname: shared\ndescription: workspace\n---\nbody", encoding="utf-8"
    )
    project_skill.write_text("---\nname: shared\ndescription: project\n---\nbody", encoding="utf-8")
    built_in_skill.write_text(
        "---\nname: shared\ndescription: application\n---\nbody", encoding="utf-8"
    )
    config = tmp_path / "catalog.toml"
    config.write_text(
        f'[workspace]\nroot = "{workspace}"\n'
        f'[disk_skills]\nworkspace_roots = ["{workspace}", "{workspace}/."]\n'
        f'project_roots = ["{project}", "{project}/."]\n'
        f'built_in_roots = ["{built_in}", "{built_in}/."]\n',
        encoding="utf-8",
    )
    log_file = tmp_path / "server.log"
    args = ["serve", "--config", str(config), "--log-file", str(log_file)]
    args.append("--no-auth" if profile == "regular" else "--conformance")
    result = runner.invoke(cli.app, args)
    assert result.exit_code == 0, result.output
    log = log_file.read_text(encoding="utf-8")
    assert log.count("Disk Skill source") == 9
    assert log.count("Disk Skill discovered") == 3
    assert f"Disk Skill discovered path={str(built_in_skill.resolve())!r}" in log
    with TestClient(applications[0], base_url="http://127.0.0.1") as client:
        assert "disk-skills" in client.get("/v1/info").json()["capabilities"]
        page = client.get("/v1/disk-skills").json()
        assert [item["id"] for item in page["items"]] == sorted(
            item["id"] for item in page["items"]
        )
        assert {item["description"] for item in page["items"]} == {"project", "workspace"}
        project_skill.write_text(
            "---\nname: shared\ndescription: edited\n---\nchanged", encoding="utf-8"
        )
        assert client.get("/v1/disk-skills").json() == page


def test_conformance_turn_does_not_offer_the_bundled_question_guide(tmp_path, monkeypatch):
    from aodev_core.domain import Done, TextDelta

    applications = []
    requests = []

    class Server:
        started = False

        def __init__(self, config):
            applications.append(config.app)

        async def serve(self):
            self.started = True

    async def stream(self, request):
        requests.append(request)
        yield TextDelta("reply")
        yield Done()

    monkeypatch.setattr(cli.uvicorn, "Server", Server)
    monkeypatch.setattr(cli.ConformanceBackend, "stream", stream)
    monkeypatch.setenv("AODEV_DATA_DIR", str(tmp_path))
    (tmp_path / "aodev.toml").write_text(
        f"[workspace]\nroot = {json.dumps(str(tmp_path))}\nexec_enabled = true\n",
        encoding="utf-8",
    )
    result = runner.invoke(
        cli.app, ["serve", "--conformance", "--log-file", str(tmp_path / "server.log")]
    )
    assert result.exit_code == 0, result.output
    with TestClient(applications[0], base_url="http://127.0.0.1") as client:
        inventory = client.get("/v1/inventory")
        assert {"pwd", "exec", "shell"}.isdisjoint(
            tool["name"] for tool in inventory.json()["tools"]
        )
        catalog = client.get("/v1/disk-skills", params={"include_built_in": "true"})
        assert "/!/asking-the-user" in {item["skill_ref"] for item in catalog.json()["items"]}
        response = client.post("/v1/sessions", json={"backend_id": "conformance"})
        assert response.status_code == 201, response.text
        session = response.json()
        response = client.post(f"/v1/sessions/{session['id']}/turns", json={"text": "hello"})
        assert response.status_code == 202, response.text
        turn = response.json()
        events = client.get(f"/v1/sessions/{session['id']}/turns/{turn['id']}/events")
        assert events.status_code == 200, events.text
        assert "turn.finished" in events.text
    (request,) = requests
    assert all("asking-the-user" not in message.text for message in request.messages)
    names = {tool.name for tool in request.tools}
    assert "ask_user" in names
    assert {"exec", "shell"}.isdisjoint(names)


def test_cli_continuation_invokes_selected_memory_tool(tmp_path, monkeypatch):
    from aodev_core.domain import Agent, Done, TextDelta, ToolCall, ToolCallChunk
    from aodev_store import SqliteSessionStore

    db = tmp_path / "sessions.db"
    memory = SqliteMemoryStore(tmp_path / "data" / "memory.db")

    async def seed():
        store = SqliteSessionStore(db)
        await store.create_agent(Agent("agent", "Agent", memory_tools=("memory_add",)))
        session = await store.create_for_agent("agent")
        await store.aclose()
        return session.id

    async def stream(self, request):
        assert "memory_add" in {tool.name for tool in request.tools}
        if request.messages[-1].role == "user":
            assert "using-memory" in request.messages[0].text
            assert "load_skill" in {tool.name for tool in request.tools}
            assert "# Using memory" not in request.messages[0].text
            yield ToolCallChunk(ToolCall("add", "memory_add", {"text": "prefer small patches"}))
        else:
            assert "Memory entry created." in request.messages[-1].text
            yield TextDelta("Saved.")
        yield Done()

    session_id = asyncio.run(seed())
    monkeypatch.setattr(StubInferenceBackend, "stream", stream)
    result = _run_cli(tmp_path, db, "run", "Remember my preference", "--session", session_id)
    assert result.exit_code == 0, result.output
    assert "Saved." in result.stdout
    (saved,) = asyncio.run(memory.search("patches", 3))
    assert saved.scope == MemoryScope()
    assert saved.source.session_id == session_id
    assert saved.source.agent_id == "agent"
    assert saved.source.user_id == "local-human"
    assert saved.source.turn_id
    assert saved.source.backend_id == "stub"
    assert saved.source.model is None
    assert saved.source.method == "tool"

    async def check_agent():
        store = SqliteSessionStore(db)
        try:
            agent = await store.get_agent("agent")
            assert agent.memory_tools == ("memory_add",)
            assert agent.ordered_skill_attachments == ()
        finally:
            await store.aclose()

    asyncio.run(check_agent())


def test_cli_read_permission_exposes_list_search_and_read(tmp_path, monkeypatch):
    from aodev_core.domain import Agent, Done, TextDelta, ToolCall, ToolCallChunk
    from aodev_store import SqliteSessionStore

    db = tmp_path / "sessions.db"
    memory_path = tmp_path / "data" / "memory.db"

    async def seed():
        store = SqliteSessionStore(db)
        try:
            await store.create_agent(Agent("agent", "Agent", memory_tools=("memory_read",)))
            session = await store.create_for_agent("agent")
            await SqliteMemoryStore(memory_path).add(
                MemoryInput("cli browseable marker", MemoryScope())
            )
            return session.id
        finally:
            await store.aclose()

    session_id = asyncio.run(seed())

    async def stream(self, request):
        names = {tool.name for tool in request.tools}
        assert {"memory_list", "memory_search", "memory_read"} <= names
        assert {"memory_add", "memory_update", "memory_delete"}.isdisjoint(names)
        if request.messages[-1].role == "user":
            yield ToolCallChunk(ToolCall("browse", "memory_list", {"limit": 1}))
        else:
            assert "cli browseable marker" in request.messages[-1].text
            yield TextDelta("Browse complete.")
        yield Done()

    monkeypatch.setattr(StubInferenceBackend, "stream", stream)
    result = _run_cli(tmp_path, db, "run", "Browse memory", "--session", session_id)
    assert result.exit_code == 0, result.output
    assert "Browse complete." in result.stdout


def test_cli_rejects_direct_call_to_disabled_memory_tool_without_write(tmp_path, monkeypatch):
    from aodev_core.domain import Agent, Done, TextDelta, ToolCall, ToolCallChunk
    from aodev_store import SqliteSessionStore

    db = tmp_path / "sessions.db"
    memory_path = tmp_path / "data" / "memory.db"

    async def seed():
        store = SqliteSessionStore(db)
        try:
            await store.create_agent(Agent("agent", "Agent", memory_tools=("memory_read",)))
            session = await store.create_for_agent("agent")
            return session.id
        finally:
            await store.aclose()

    session_id = asyncio.run(seed())

    async def stream(self, request):
        assert "memory_add" not in {tool.name for tool in request.tools}
        if request.messages[-1].role == "user":
            yield ToolCallChunk(ToolCall("write", "memory_add", {"text": "should not persist"}))
        else:
            assert request.messages[-1].text == "[tool error] The requested tool is unknown."
            yield TextDelta("Tool call was rejected.")
        yield Done()

    monkeypatch.setattr(StubInferenceBackend, "stream", stream)
    result = _run_cli(tmp_path, db, "run", "Write memory", "--session", session_id)
    assert result.exit_code == 0, result.stderr
    assert "Tool call was rejected." in result.stdout
    assert "tool_error" not in result.stderr
    assert "should not persist" not in result.stderr
    assert asyncio.run(SqliteMemoryStore(memory_path).list(10)).items == ()


def test_cli_turn_keeps_captured_memory_permissions_after_store_edit(tmp_path, monkeypatch):
    from dataclasses import replace

    from aodev_core.domain import Agent, Done, TextDelta, ToolCall, ToolCallChunk
    from aodev_store import SqliteSessionStore

    db = tmp_path / "sessions.db"
    memory_path = tmp_path / "data" / "memory.db"
    stored_agent = Agent("agent", "Agent", memory_tools=("memory_add",))

    async def seed():
        store = SqliteSessionStore(db)
        try:
            await store.create_agent(stored_agent)
            session = await store.create_for_agent("agent")
            return session.id
        finally:
            await store.aclose()

    session_id = asyncio.run(seed())

    async def stream(self, request):
        if request.messages[-1].role == "user":
            store = SqliteSessionStore(db)
            try:
                await store.update_agent(replace(stored_agent, memory_tools=()))
            finally:
                await store.aclose()
            yield ToolCallChunk(ToolCall("write", "memory_add", {"text": "mid-turn captured fact"}))
        else:
            assert "Memory entry created." in request.messages[-1].text
            yield TextDelta("Captured.")
        yield Done()

    monkeypatch.setattr(StubInferenceBackend, "stream", stream)
    result = _run_cli(tmp_path, db, "run", "Capture memory", "--session", session_id)
    assert result.exit_code == 0, result.output
    entries = asyncio.run(SqliteMemoryStore(memory_path).list(10)).items
    assert [entry.text for entry in entries] == ["mid-turn captured fact"]

    async def stored_tools():
        store = SqliteSessionStore(db)
        try:
            return (await store.get_agent("agent")).memory_tools
        finally:
            await store.aclose()

    assert asyncio.run(stored_tools()) == ()


def test_ephemeral_cli_omits_automatic_memory_guide_even_when_selected(tmp_path, monkeypatch):
    from dataclasses import replace

    from aodev_core.domain import Done, TextDelta
    from aodev_server import wiring

    make_agent = wiring.inline_agent_config

    def selected_agent(*args, **kwargs):
        return replace(make_agent(*args, **kwargs), memory_tools=("memory_read",))

    async def stream(self, request):
        assert all("using-memory" not in message.text for message in request.messages)
        assert {"load_skill", "memory_search"}.isdisjoint(tool.name for tool in request.tools)
        yield TextDelta("reply")
        yield Done()

    monkeypatch.setattr(wiring, "inline_agent_config", selected_agent)
    monkeypatch.setattr(StubInferenceBackend, "stream", stream)
    result = _run_cli(tmp_path, tmp_path / "sessions.db", "run", "hello", "--ephemeral")
    assert result.exit_code == 0, result.output
    assert "reply" in result.stdout


def test_cli_reads_server_redactions_from_shared_memory_database(tmp_path, monkeypatch):
    from aodev_core.domain import Agent, Done, TextDelta, ToolCall, ToolCallChunk
    from aodev_core.runtime import SystemClock, Uuid4IdGenerator
    from aodev_server.api.app import create_app
    from aodev_server.config import ServerSettings
    from aodev_store import InMemorySessionStore, SqliteSessionStore

    memory_path = tmp_path / "shared" / "memory.db"
    memory_path.parent.mkdir()
    monkeypatch.setenv("AODEV_MEMORY_PATH", str(memory_path))
    api_store = InMemorySessionStore()
    settings = ServerSettings(
        host="127.0.0.1",
        port=8000,
        token_env=None,
        auth_enabled=False,
        allowed_hosts=("127.0.0.1",),
        token=None,
        cors_origins=(),
        event_retention_seconds=300,
        max_retained_turns=1000,
        max_events_per_turn=100_000,
        max_request_bytes=1_048_576,
        cancel_wait_seconds=5,
        shutdown_grace_seconds=10,
    )
    app = create_app(
        settings=settings,
        backends={},
        store=api_store,
        turn_store=api_store,
        memory_obj=SqliteMemoryStore(memory_path),
        clock=SystemClock(),
        ids=Uuid4IdGenerator(),
    )
    with TestClient(app, base_url="http://127.0.0.1") as client:
        response = client.post(
            "/v2/memory/entries", json={"text": "shared fact password=fixture-shared-secret"}
        )
        assert response.status_code == 201
        assert response.json()["text"] == "shared fact password=[REDACTED:password]"

    session_db = tmp_path / "sessions.db"

    async def seed_session():
        sessions = SqliteSessionStore(session_db)
        await sessions.create_agent(Agent("agent", "Agent", memory_tools=("memory_read",)))
        session = await sessions.create_for_agent("agent")
        await sessions.aclose()
        return session.id

    async def stream(self, request):
        if request.messages[-1].role == "user":
            assert any("REDACTED" in message.text for message in request.messages)
            assert "fixture-shared-secret" not in str(request.messages)
            yield ToolCallChunk(ToolCall("search", "memory_search", {"query": "shared fact"}))
        else:
            assert "fixture-shared-secret" not in request.messages[-1].text
            assert "REDACTED" in request.messages[-1].text
            yield TextDelta("Found the shared fact.")
        yield Done()

    session_id = asyncio.run(seed_session())
    monkeypatch.setattr(StubInferenceBackend, "stream", stream)
    result = _run_cli(
        tmp_path, session_db, "run", "Recall the shared fact", "--session", session_id
    )
    assert result.exit_code == 0, result.output
    assert "Found the shared fact." in result.stdout


def test_run_with_inert_default_backend_requires_explicit_selection(tmp_path):
    """An inert default ID fails through ordinary selection without rerouting."""
    config = tmp_path / "mixed.toml"
    config.write_text(
        '[[backends]]\nid="stub"\nkind="stub"\nfuture_knob="x"\n'
        '[[backends]]\nid="alt"\nkind="stub"\n',
        encoding="utf-8",
    )
    db = tmp_path / "sessions.db"
    failed = _run_cli(tmp_path, db, "run", "hello", "--config", str(config))
    assert failed.exit_code == 2
    assert "unknown backend id 'stub'" in failed.stderr
    ok = _run_cli(tmp_path, db, "run", "hello", "--config", str(config), "--backend", "alt")
    assert ok.exit_code == 0, ok.output
