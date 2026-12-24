"""The `aodev` command line: presentation over the wired agent loop."""

from __future__ import annotations

import asyncio
import builtins
import dataclasses
import errno
import inspect
import json
import logging
import os
import socket
import sys
import webbrowser
from contextlib import aclosing, nullcontext
from dataclasses import replace
from pathlib import Path
from time import monotonic
from typing import Annotated, Any
from urllib.parse import urlencode

import typer
import uvicorn
from aodev_core.authors import AGENT_KIND, local_human_author, runtime_author
from aodev_core.domain import (
    BackendConfig,
    ReasoningPart,
    SkillContext,
    TextPart,
    Turn,
    TurnExecution,
    UserMessage,
)
from aodev_core.error_reporting import (
    enable_server_error_reporting,
    report_server_error,
)
from aodev_core.errors import AmbiguousSessionId, SessionConflict, SessionNotFound, StorageError
from aodev_core.events import (
    AgentEvent,
    ModelDelta,
    ModelInterrupted,
    ModelResponded,
    TurnFailed,
    TurnFinished,
)
from aodev_core.logging import (
    DEFAULT_LOG_FILE,
    DEFAULT_LOG_LEVEL,
    setup_logging,
)
from aodev_core.memory import MemoryService
from aodev_core.memory_save import MemorySaveRequest, MemorySaveTrigger, save_session_memory
from aodev_core.protocols import BackendHealth, InferenceBackend, ProjectStore
from aodev_core.runtime import SystemClock, Uuid4IdGenerator
from aodev_store import InMemorySessionStore, SqliteMemoryStore, SqliteSessionStore, StubMemory
from loguru import logger

from aodev_server import hf_cache
from aodev_server.api.app import create_app
from aodev_server.api.mappers import message_author
from aodev_server.change_plan_config import ChangePlanSettings, load_change_plan_settings
from aodev_server.composition import inventory_tool_registry
from aodev_server.config import (
    DEFAULT_BACKEND_ID,
    ConfigError,
    LoadedBackends,
    ServerSettings,
    load_backends_from_data,
    load_server_settings_from_toml,
    load_workspace_edit_enabled,
    load_workspace_exec_enabled,
    load_workspace_root,
    load_workspace_write_enabled,
    resolve_db_path_from_data,
    validate_bind_address,
)
from aodev_server.config_snapshot import (
    ConfigSnapshot,
    capture_config_snapshot_from_text,
)
from aodev_server.config_validation import resolve_memory_path, validate_configuration_relationships
from aodev_server.conformance_backend import (
    ConformanceBackend,
    PermissiveToolRegistry,
    conformance_integrations,
)
from aodev_server.documentation_source import load_built_in_documentation
from aodev_server.integrations import configured_integrations
from aodev_server.local_token import TokenError, rotate_token
from aodev_server.managed_config import (
    ResolvedConfiguration,
    resolve_and_save_configuration,
    resolve_configuration,
    setup_resolved_logging,
)
from aodev_server.managed_store import ManagedConfigurationStore
from aodev_server.openspec import OpenSpecCliProbe
from aodev_server.projects import (
    bind_legacy_project_scopes,
    project_workspace_roots,
    resolve_project_workspace_roots,
)
from aodev_server.skill_discovery import (
    build_disk_skill_catalog,
    resolve_effective_agent,
    resolve_skill_context,
)
from aodev_server.skill_installation.workspace_destination import recover_workspace_publications
from aodev_server.system_config import (
    build_system_config,
    build_system_config_sources,
    collect_component_runtime,
)
from aodev_server.wiring import build_graph

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    help="Run agent turns against the configured backend composition.",
)


def _login_url(settings: ServerSettings, port: int) -> str:
    host = {"0.0.0.0": "127.0.0.1", "::": "::1"}.get(settings.host, settings.host)
    if ":" in host:
        host = f"[{host}]"
    fragment = "#" + urlencode({"token": settings.token}) if settings.token else ""
    return f"http://{host}:{port}/{fragment}"


async def _serve_with_login(
    server: uvicorn.Server,
    settings: ServerSettings,
    open_browser: bool,
    sockets: list[socket.socket] | None = None,
) -> None:
    if sockets is None:
        task = asyncio.create_task(server.serve())
    else:
        task = asyncio.create_task(server.serve(sockets=sockets))
    try:
        while not server.started and not task.done():
            await asyncio.wait({task}, timeout=0.05)
        if server.started:
            port = settings.port or server.servers[0].sockets[0].getsockname()[1]
            url = _login_url(settings, port)
            _echo_service(url)
            if open_browser:
                try:
                    opened = await asyncio.to_thread(webbrowser.open, url)
                except (OSError, webbrowser.Error):
                    opened = False
                if not opened:
                    _echo_error("Could not open the browser. Open the printed URL manually.")
        await task
    finally:
        if not task.done():
            server.should_exit = True
            await task


@app.command("token")
def token_command(
    config: ConfigPaths = None,
    data_dir: DataDir = None,
    db: DbPath = None,
    url: bool = typer.Option(False, "--url"),
    rotate: bool = typer.Option(False, "--rotate"),
) -> None:
    """Print the current local credential or its login URL."""
    try:
        resolved = _resolve_runtime_configuration(
            config,
            data_dir,
            cli={"storage.path": str(db) if db is not None else None},
        )
        db_path = resolve_db_path_from_data(db, resolved.values, resolved.default_db_path)
        settings = load_server_settings_from_toml(resolved.values, db_path=db_path)
        value = settings.token
        if rotate:
            if settings.token_file is None:
                raise ConfigError(
                    "environment token cannot be rotated; update its environment variable"
                )
            value = rotate_token(settings.token_file)
    except (ConfigError, TokenError) as exc:
        _echo_error(str(exc))
        raise typer.Exit(2) from None
    if url:
        settings = dataclasses.replace(settings, token=value)
    typer.echo(_login_url(settings, settings.port) if url else value)


backends_app = typer.Typer(
    add_completion=False,
    help="List and check configured inference backends.",
)
app.add_typer(backends_app, name="backends")

hf_cache_app = typer.Typer(
    add_completion=False,
    help="List and manage Hugging Face Hub cache models.",
)
cache_app = typer.Typer(
    add_completion=False,
    help="List cached Hugging Face Hub models.",
)
hf_cache_app.add_typer(cache_app, name="cache")
app.add_typer(hf_cache_app, name="hf")


@cache_app.command()
def list(
    log_file: LogFile = None,
    log_level: LogLevel = None,
    verbose: Verbose = False,
) -> None:
    """List models in the Hugging Face Hub cache."""
    _setup(log_file, log_level, verbose)

    cache_dir = Path.home() / ".cache" / "huggingface" / "hub"
    try:
        models = hf_cache.list_cache(cache_dir)
    except Exception as exc:
        _echo_error(f"error listing HF cache: {exc}")
        raise typer.Exit(1) from None

    _echo_service(hf_cache.format_cache_list(models, cache_dir))
    raise typer.Exit(0)


def _validate_log_level(value: str | None) -> str | None:
    """Reject unknown log levels before a turn runs (Typer usage error, exit 2)."""

    if value is None:
        return None
    normalized = value.upper()
    try:
        logger.level(normalized)
    except ValueError:
        raise typer.BadParameter(f"unknown log level: {value!r}") from None
    return normalized


SystemPrompt = Annotated[
    str,
    typer.Option("--system-prompt", help="System prompt prepended to every turn."),
]
MaxSteps = Annotated[
    int | None,
    typer.Option("--max-steps", min=1, help="Maximum number of backend calls per turn."),
]
BackendId = Annotated[
    str,
    typer.Option("--backend", help="Backend id to use for the turn."),
]
ConfigPaths = Annotated[
    builtins.list[str] | None,
    typer.Option("--config", help="TOML configuration layer; repeat to add ordered layers."),
]
DataDir = Annotated[
    Path | None,
    typer.Option("--data-dir", help="Directory for the managed config and default database."),
]
LogFile = Annotated[
    Path | None,
    typer.Option(
        "--log-file",
        help="Append-only log file.",
    ),
]
LogLevel = Annotated[
    str | None,
    typer.Option(
        "--log-level",
        callback=_validate_log_level,
        help="Log level.",
    ),
]
Verbose = Annotated[
    bool,
    typer.Option("--verbose", help="Mirror log records to stderr."),
]
ShowEvents = Annotated[
    bool,
    typer.Option("--show-events", help="Write one line per turn event to stderr."),
]
LoadModel = Annotated[
    bool,
    typer.Option("--load", help="Load the model and report load time (llamacpp only)."),
]
DbPath = Annotated[
    Path | None,
    typer.Option("--db", help="Path to the session database."),
]
Ephemeral = Annotated[
    bool,
    typer.Option(
        "--ephemeral",
        help="Use the in-memory session store (no database file is created).",
    ),
]
SessionOption = Annotated[
    str | None,
    typer.Option(
        "--session",
        help="Continue an existing session by id (or a unique prefix).",
    ),
]
LastOption = Annotated[
    bool,
    typer.Option("--last", help="Continue the most recently updated session."),
]
TitleOption = Annotated[
    str | None,
    typer.Option("--title", help="Title for a new session."),
]


def _format_event(event: AgentEvent) -> str:
    fields = ", ".join(
        f"{field.name}={getattr(event, field.name)!r}" for field in dataclasses.fields(event)
    )
    return f"{type(event).__name__}: {fields}"


def _color_mode() -> bool | None:
    """Disable styling under ``NO_COLOR``; otherwise let Typer detect the stream."""

    return False if "NO_COLOR" in os.environ else None


def _echo_service(message: str) -> None:
    """Write a cyan service line (events, progress) to stderr."""

    typer.secho(message, fg=typer.colors.CYAN, err=True, color=_color_mode())


def _echo_error(message: str) -> None:
    """Write a red failure line to stderr."""

    typer.secho(message, fg=typer.colors.RED, err=True, color=_color_mode())


def _bind_server_socket(settings: ServerSettings) -> socket.socket:
    """Bind the API listener before Uvicorn starts its async task."""
    family = socket.AF_INET6 if ":" in settings.host else socket.AF_INET
    listener = socket.socket(family=family)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        listener.bind((settings.host, settings.port))
    except OSError as exc:
        listener.close()
        address = f"{settings.host}:{settings.port}"
        if exc.errno == errno.EADDRINUSE:
            reason = "address already in use"
            advice = "Stop the process using it or choose another port with --port."
        elif exc.errno in (errno.EACCES, errno.EPERM):
            reason = "permission denied"
            advice = "Choose a permitted host and port."
        else:
            reason = exc.strerror or str(exc)
            advice = "Check the host and port configuration."
        message = f"Cannot start API server on {address}: {reason}. {advice}"
        logger.error(
            "API server bind failed host={} port={} reason={}",
            settings.host,
            settings.port,
            reason,
        )
        _echo_error(message)
        raise typer.Exit(code=1) from None
    listener.set_inheritable(True)
    return listener


def _setup(log_file: Path | None, log_level: str | None, verbose: bool) -> None:
    setup_logging(
        log_file or DEFAULT_LOG_FILE,
        level=log_level or DEFAULT_LOG_LEVEL,
        console=verbose,
    )


def _resolve_runtime_configuration(
    config_paths: builtins.list[str] | None,
    data_dir: Path | None,
    *,
    log_file: Path | None = None,
    log_level: str | None = None,
    verbose: bool = False,
    cli: dict[str, object] | None = None,
    save: bool = False,
    no_save: bool = False,
    validate=None,
) -> ResolvedConfiguration:
    """Resolve all command settings once and configure Loguru from that snapshot."""
    options = dict(cli or {})
    if log_file is not None:
        options["logging.file"] = str(log_file)
    if log_level is not None:
        options["logging.level"] = log_level
    resolver = resolve_and_save_configuration if save else resolve_configuration
    try:
        resolved = resolver(
            data_dir=data_dir,
            config_paths=config_paths or [],
            cli=options,
            **({"no_save": no_save} if save else {}),
            **({"validate": validate} if save and validate is not None else {}),
        )
        if not save and validate is not None:
            validate(resolved)
    except (ConfigError, TokenError) as exc:
        report_server_error("startup", "configuration", error=exc)
        _echo_error(f"configuration error: {exc}")
        raise typer.Exit(2) from None
    except Exception as exc:
        report_server_error("startup", "configuration", error=exc)
        raise
    setup_resolved_logging(resolved, console=verbose)
    return resolved


def _author_label(message, agent) -> str:
    """A known participant label for a message, or its identity as a fallback.

    Only the configured agent carries a display name in this version; every
    other participant falls back to kind and id, which stay readable and
    stable across exports.
    """

    author = message_author(message, agent=agent)
    if author.kind == AGENT_KIND and agent is not None and author.id == agent.id and agent.name:
        return agent.name
    return f"{author.kind}:{author.id}"


def _route_uvicorn_logging_to_loguru() -> None:
    """Route uvicorn's stdlib logging through the loguru sinks.

    Uvicorn configures its own stdlib loggers by default. With
    ``log_config=None`` it installs nothing, so we attach an interception
    handler that forwards ``uvicorn``, ``uvicorn.access`` and
    ``uvicorn.error`` records to loguru (file + optional console sink).
    """

    class _InterceptHandler(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            # OAuth callback queries contain one-time credentials. The HTTP
            # middleware already records the route template and status.
            if (
                record.name == "uvicorn.access"
                and isinstance(record.args, tuple)
                and len(record.args) >= 3
                and "/authorization/callback" in str(record.args[2])
            ):
                return
            if record.levelno >= logging.ERROR:
                error = record.exc_info[1] if record.exc_info else None
                report_server_error(
                    "framework",
                    record.name,
                    error=error,
                    kind=record.levelname,
                    diagnostic=None if error is not None else record.getMessage(),
                )
                return
            logger.opt(depth=6).log(record.levelname, record.getMessage())

    for name in ("uvicorn", "uvicorn.access", "uvicorn.error"):
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers = [_InterceptHandler()]
        uvicorn_logger.propagate = False


def _build_store(
    db: Path | None,
    ephemeral: bool,
    config: ResolvedConfiguration,
) -> InMemorySessionStore | SqliteSessionStore:
    """Build the session store: in-memory under --ephemeral, SQLite otherwise."""

    if ephemeral:
        return InMemorySessionStore()
    return SqliteSessionStore(resolve_db_path_from_data(db, config.values, config.default_db_path))


def _skill_workspace_roots(config: ResolvedConfiguration) -> tuple[Path, ...]:
    return tuple(Path(path) for path in config.get("disk_skills", "workspace_roots", default=()))


def _built_in_skill_roots(config: ResolvedConfiguration) -> tuple[Path, ...]:
    return tuple(Path(path) for path in config.get("disk_skills", "built_in_roots", default=()))


async def _load_graph(
    backend_id: str,
    config: ResolvedConfiguration,
    system_prompt: str,
    max_steps: int | None,
    db: Path | None,
    ephemeral: bool,
    session: str | None,
    last: bool,
    title: str | None,
):
    """Load backends, resolve the session store and session, and build the graph.

    Raises ConfigError (exit 2) for unknown or ambiguous session references.

    Return the graph and its dependencies so chat can rebuild the tool
    registry while retaining the same memory adapter.
    """

    config_data = config.values
    loaded = load_backends_from_data(config_data)
    store = _build_store(db, ephemeral, config)
    workspace_root = load_workspace_root(config_data)
    exec_enabled = load_workspace_exec_enabled(config_data)
    edit_enabled = load_workspace_edit_enabled(config_data)
    write_enabled = load_workspace_write_enabled(config_data)

    session_id: str | None = None
    if session is not None and last:
        raise ConfigError("--session and --last are mutually exclusive")
    if isinstance(store, SqliteSessionStore):
        memory = SqliteMemoryStore(
            resolve_memory_path(config_data["memory"]["path"], session_path=store.db_path)
        )
        await memory.initialize()
    else:
        memory = StubMemory()
    if session is not None:
        try:
            session_id = await store.resolve_id(session)
        except (SessionNotFound, AmbiguousSessionId) as exc:
            raise ConfigError(str(exc)) from None
    elif last:
        page = await store.list(limit=1)
        if not page.items:
            raise ConfigError("no sessions to continue")
        session_id = page.items[0].id

    graph = await build_graph(
        loaded,
        store,
        backend_id,
        system_prompt=system_prompt,
        max_steps=max_steps,
        session_id=session_id,
        title=title,
        workspace_root=workspace_root,
        skill_workspace_roots=_skill_workspace_roots(config),
        registered_workspace_parent=load_change_plan_settings(config_data).workspace_parent,
        built_in_roots=_built_in_skill_roots(config),
        memory=memory,
        documentation=load_built_in_documentation(),
        memory_digest_budget_bytes=config_data["memory"]["digest_budget_bytes"],
        memory_save_on_events=config_data["memory"]["save_on_events"],
        repetition_min_fragment_length=config_data["repetition_detection"]["min_fragment_length"],
        repetition_repeat_count=config_data["repetition_detection"]["repeat_count"],
        exec_enabled=exec_enabled,
        edit_enabled=edit_enabled,
        write_enabled=write_enabled,
    )
    return graph, loaded, store, memory, workspace_root


async def _run_turn(
    graph,
    user_input: str,
    *,
    show_events: bool,
    store: InMemorySessionStore | SqliteSessionStore,
    turn_id: str | None = None,
) -> str | None:
    """Admit and finalize one CLI turn while streaming its reply to stdout."""

    turn_id = turn_id or Uuid4IdGenerator().new_id()
    owner = store.hold_cli_turn(turn_id) if isinstance(store, SqliteSessionStore) else nullcontext()
    try:
        with owner:
            return await _run_owned_turn(
                graph, user_input, show_events=show_events, store=store, turn_id=turn_id
            )
    except OSError as exc:
        _echo_error(f"could not run the turn: {exc}")
        return None


async def _run_owned_turn(
    graph,
    user_input: str,
    *,
    show_events: bool,
    store: InMemorySessionStore | SqliteSessionStore,
    turn_id: str,
) -> str | None:
    clock = SystemClock()
    ids = Uuid4IdGenerator()
    agent = getattr(graph, "turn_agent", None)
    if agent is None:
        agent = resolve_effective_agent(
            graph.agent, getattr(graph, "skill_context", SkillContext())
        )
    try:
        session = await store.get(graph.session_id)
        participant = session.agent_participant
        if participant is None:
            raise StorageError("turn execution requires an agent membership")
        message = UserMessage(
            id=ids.new_id(),
            content=(TextPart(user_input),),
            author=local_human_author(),
            participant_id=session.user_participant.id if session.user_participant else None,
            turn_id=turn_id,
        )
        execution = TurnExecution(
            participant.id,
            model=agent.model or getattr(graph, "backend_model", None),
            role_ids=getattr(graph, "turn_role_ids", ()),
            role_values=agent.captured_role_values,
        )
        turn = Turn(
            turn_id,
            session.id,
            "running",
            backend_id=agent.backend_id,
            input_message_id=message.id,
            started_at=clock.now().isoformat(),
            execution=execution,
        )
        await store.admit_turn(turn, message, expected_count=len(session.messages))
    except (SessionConflict, SessionNotFound, StorageError) as exc:
        _echo_error(str(exc))
        return None

    reply_written = False
    finalized = False
    try:
        async with aclosing(
            graph.loop.run(
                agent, session.id, user_message=message, already_persisted=True, turn_id=turn_id
            )
        ) as events:
            async for event in events:
                if show_events:
                    _echo_service(_format_event(event))
                if isinstance(event, ModelInterrupted):
                    finalized = await store.finalize_interruption(
                        turn_id,
                        session_id=session.id,
                        message=event.message,
                        expected_count=event.expected_count,
                        detail="Generation stopped after the response repeated the same fragment.",
                        finished_at=clock.now().isoformat(),
                        source=event.message.author,
                    )
                elif isinstance(event, ModelResponded):
                    if execution.model is None and event.completion.model is not None:
                        stored_execution = await store.complete_turn_execution(
                            turn_id, replace(execution, model=event.completion.model)
                        )
                        if stored_execution is not None:
                            execution = stored_execution
                elif isinstance(event, ModelDelta) and event.part == "text":
                    reply_written = True
                    typer.echo(event.text, nl=False, color=_color_mode())
                elif isinstance(event, TurnFinished):
                    finished = await store.finish_turn(
                        turn_id, status="finished", finished_at=clock.now().isoformat()
                    )
                    finalized = True
                    if not finished:
                        return None
                    if reply_written:
                        typer.echo("")
                    else:
                        typer.echo(event.message.text)
                    return ""
                elif isinstance(event, TurnFailed):
                    if not finalized:
                        await store.finish_turn(
                            turn_id,
                            status="failed",
                            reason=event.reason.value,
                            detail=event.detail,
                            error_kind=event.error_kind.value if event.error_kind else None,
                            finished_at=clock.now().isoformat(),
                            source=event.source,
                        )
                        finalized = True
                    if reply_written:
                        typer.echo("", color=_color_mode())
                    _echo_error(
                        f"{event.reason.value}: {event.detail}"
                        + (f" (kind={event.error_kind.value})" if event.error_kind else "")
                    )
                    return None
    except (asyncio.CancelledError, KeyboardInterrupt):
        await store.finish_turn(turn_id, status="cancelled", finished_at=clock.now().isoformat())
        finalized = True
        raise
    except (SessionConflict, StorageError) as exc:
        _echo_error(str(exc))
    finally:
        if not finalized:
            await store.finish_turn(
                turn_id,
                status="failed",
                reason="storage_error",
                detail="The CLI turn ended before committing an outcome.",
                finished_at=clock.now().isoformat(),
                source=runtime_author("turn-runner"),
            )
    return None


async def _save_cli_memory(
    graph,
    loaded: LoadedBackends,
    store: SqliteSessionStore,
    memory_store: SqliteMemoryStore,
    *,
    system_default: bool,
    turn_id: str | None = None,
) -> None:
    """Offer the final successful persistent CLI boundary to memory saving."""
    session = await store.get(graph.session_id)
    if not session.messages:
        return
    agent = graph.turn_agent or graph.agent
    last_message = session.messages[-1]
    user_message = next((item for item in reversed(session.messages) if item.role == "user"), None)
    await save_session_memory(
        MemorySaveRequest(
            trigger=MemorySaveTrigger.cli_exit,
            session=session,
            agent=agent,
            through_message_id=last_message.id,
            user_id=(
                user_message.author.id
                if user_message is not None and user_message.author is not None
                else None
            ),
            workspace_id=graph.skill_context.workspace_id,
            turn_id=turn_id,
        ),
        backend=loaded.select(agent.backend_id),
        sessions=store,
        memory=MemoryService(memory_store),
        ids=Uuid4IdGenerator(),
        system_default=system_default,
    )


@app.command()
def run(
    prompt: Annotated[str, typer.Argument(help="The user prompt for a single turn.")],
    system_prompt: SystemPrompt = "",
    max_steps: MaxSteps | None = None,
    backend: BackendId = DEFAULT_BACKEND_ID,
    config: ConfigPaths = None,
    data_dir: DataDir = None,
    log_file: LogFile = None,
    log_level: LogLevel = None,
    verbose: Verbose = False,
    show_events: ShowEvents = False,
    db: DbPath = None,
    ephemeral: Ephemeral = False,
    session: SessionOption = None,
    last: LastOption = False,
    title: TitleOption = None,
) -> None:
    """Create one session and run one turn with PROMPT."""

    if max_steps is not None and max_steps < 1:
        _echo_error("--max-steps must be at least 1")
        raise typer.Exit(2)

    resolved = _resolve_runtime_configuration(
        config,
        data_dir,
        log_file=log_file,
        log_level=log_level,
        verbose=verbose,
        cli={"storage.path": str(db) if db is not None else None},
    )

    if (session is not None or last) and system_prompt:
        _echo_error("--system-prompt is not allowed when continuing a session")
        raise typer.Exit(2)

    is_new = session is None and not last
    try:
        graph, _loaded, _store, _memory, _root = asyncio.run(
            _load_graph(
                backend,
                resolved,
                system_prompt,
                max_steps,
                db,
                ephemeral,
                session,
                last,
                title,
            )
        )
    except ConfigError as exc:
        _echo_error(f"configuration error: {exc}")
        raise typer.Exit(2) from None
    except StorageError as exc:
        _echo_error(str(exc))
        raise typer.Exit(1) from None

    if is_new:
        _echo_service(f"session {graph.session_id}")

    async def _main() -> str | None:
        turn_id = Uuid4IdGenerator().new_id()
        reply = await _run_turn(
            graph, prompt, show_events=show_events, store=_store, turn_id=turn_id
        )
        if reply is not None and not ephemeral and isinstance(_store, SqliteSessionStore):
            await _save_cli_memory(
                graph,
                _loaded,
                _store,
                _memory,
                system_default=resolved.values["memory"]["save_on_events"],
                turn_id=turn_id,
            )
        return reply

    reply = asyncio.run(_main())
    raise typer.Exit(0 if reply is not None else 1)


@app.command()
def chat(
    system_prompt: SystemPrompt = "",
    max_steps: MaxSteps | None = None,
    backend: BackendId = DEFAULT_BACKEND_ID,
    config: ConfigPaths = None,
    data_dir: DataDir = None,
    log_file: LogFile = None,
    log_level: LogLevel = None,
    verbose: Verbose = False,
    show_events: ShowEvents = False,
    db: DbPath = None,
    ephemeral: Ephemeral = False,
    session: SessionOption = None,
    last: LastOption = False,
) -> None:
    """Read lines from stdin and run one turn per non-empty line."""

    if max_steps is not None and max_steps < 1:
        _echo_error("--max-steps must be at least 1")
        raise typer.Exit(2)

    resolved = _resolve_runtime_configuration(
        config,
        data_dir,
        log_file=log_file,
        log_level=log_level,
        verbose=verbose,
        cli={"storage.path": str(db) if db is not None else None},
    )

    if (session is not None or last) and system_prompt:
        _echo_error("--system-prompt is not allowed when continuing a session")
        raise typer.Exit(2)

    try:
        graph, loaded, store, memory, workspace_root = asyncio.run(
            _load_graph(
                backend,
                resolved,
                system_prompt,
                max_steps,
                db,
                ephemeral,
                session,
                last,
                title=None,
            )
        )
    except ConfigError as exc:
        _echo_error(f"configuration error: {exc}")
        raise typer.Exit(2) from None
    except StorageError as exc:
        _echo_error(str(exc))
        raise typer.Exit(1) from None

    session_id = graph.session_id
    skill_workspace_roots = _skill_workspace_roots(resolved)
    registered_workspace_parent = load_change_plan_settings(resolved.values).workspace_parent
    refresh_graph = (
        workspace_root is not None
        or (
            (bool(skill_workspace_roots) or registered_workspace_parent)
            and graph.project_id is not None
        )
        or getattr(graph, "turn_agent", None) is not None
    )
    exec_enabled = load_workspace_exec_enabled(resolved.values)
    edit_enabled = load_workspace_edit_enabled(resolved.values)
    write_enabled = load_workspace_write_enabled(resolved.values)

    async def _main() -> int:
        last_successful_graph = None
        last_turn_id = None
        for line in sys.stdin:
            text = line.rstrip("\n")
            if not text.strip():
                break
            turn_graph = graph
            if refresh_graph:
                # Refresh workspace state and the persisted agent before the next turn.
                turn_graph = await build_graph(
                    loaded,
                    store,
                    backend,
                    system_prompt=system_prompt,
                    max_steps=max_steps,
                    session_id=session_id,
                    title=None,
                    workspace_root=workspace_root,
                    skill_workspace_roots=skill_workspace_roots,
                    registered_workspace_parent=registered_workspace_parent,
                    built_in_roots=_built_in_skill_roots(resolved),
                    memory=memory,
                    memory_digest_budget_bytes=resolved.values["memory"]["digest_budget_bytes"],
                    memory_save_on_events=resolved.values["memory"]["save_on_events"],
                    repetition_min_fragment_length=resolved.values["repetition_detection"][
                        "min_fragment_length"
                    ],
                    repetition_repeat_count=resolved.values["repetition_detection"]["repeat_count"],
                    exec_enabled=exec_enabled,
                    edit_enabled=edit_enabled,
                    write_enabled=write_enabled,
                )
            turn_id = Uuid4IdGenerator().new_id()
            reply = await _run_turn(
                turn_graph, text, show_events=show_events, store=store, turn_id=turn_id
            )
            if reply is None:
                return 1
            last_successful_graph = turn_graph
            last_turn_id = turn_id
        if (
            last_successful_graph is not None
            and not ephemeral
            and isinstance(store, SqliteSessionStore)
        ):
            await _save_cli_memory(
                last_successful_graph,
                loaded,
                store,
                memory,
                system_default=resolved.values["memory"]["save_on_events"],
                turn_id=last_turn_id,
            )
        return 0

    raise typer.Exit(asyncio.run(_main()))


sessions_app = typer.Typer(
    add_completion=False,
    help="Manage stored sessions.",
)
app.add_typer(sessions_app, name="sessions")


@sessions_app.command(name="list")
def sessions_list(
    limit: int = 10,
    agent: str | None = None,
    json_output: bool = False,
    config: ConfigPaths = None,
    data_dir: DataDir = None,
    log_file: LogFile = None,
    log_level: LogLevel = None,
    verbose: Verbose = False,
) -> None:
    """List stored sessions (id, agent, title, message count, last update)."""

    resolved = _resolve_runtime_configuration(
        config, data_dir, log_file=log_file, log_level=log_level, verbose=verbose
    )

    async def _main() -> None:
        store = _build_store(None, False, resolved)
        try:
            page = await store.list(limit=limit, agent_id=agent)
        finally:
            await store.aclose()
        if json_output:
            payload = [
                {
                    "id": item.id,
                    "agent_id": item.agent_id,
                    "title": item.title,
                    "created_at": item.created_at,
                    "updated_at": item.updated_at,
                    "message_count": item.message_count,
                }
                for item in page.items
            ]
            typer.echo(json.dumps(payload, ensure_ascii=False))
        else:
            typer.echo("ID\tAGENT\tTITLE\tMESSAGES")
            for item in page.items:
                typer.echo(f"{item.id}\t{item.agent_id}\t{item.title}\t{item.message_count}")

    asyncio.run(_main())
    raise typer.Exit(0)


@sessions_app.command()
def show(
    session_id: str,
    full: bool = False,
    reasoning: bool = False,
    json_output: bool = False,
    config: ConfigPaths = None,
    data_dir: DataDir = None,
    log_file: LogFile = None,
    log_level: LogLevel = None,
    verbose: Verbose = False,
) -> None:
    """Show a session's header and messages."""

    resolved = _resolve_runtime_configuration(
        config, data_dir, log_file=log_file, log_level=log_level, verbose=verbose
    )

    async def _main() -> None:
        store = _build_store(None, False, resolved)
        try:
            try:
                resolved_session_id = await store.resolve_id(session_id)
            except (SessionNotFound, AmbiguousSessionId) as exc:
                _echo_error(str(exc))
                raise typer.Exit(2) from None
            session = await store.get(resolved_session_id)
        finally:
            await store.aclose()

        if json_output:
            from aodev_server.api.mappers import message_to_dto

            messages = [
                message_to_dto(m, agent=session.agent).model_dump(mode="json", exclude_none=True)
                for m in session.messages
            ]
            if not reasoning:
                for message in messages:
                    message["content"] = [p for p in message["content"] if p["type"] != "reasoning"]
            typer.echo(
                json.dumps(
                    {
                        "id": session.id,
                        "agent_id": session.agent.id if session.agent else "",
                        "title": session.title,
                        "messages": messages,
                    },
                    ensure_ascii=False,
                )
            )
        else:
            typer.echo(f"id={session.id}")
            typer.echo(f"agent={session.agent.id if session.agent else ''}")
            typer.echo(f"title={session.title}")
            typer.echo(f"messages={len(session.messages)}")
            for m in session.messages:
                content = m.text if full else _truncate(m.text)
                prefix = f"{m.role} ({_author_label(m, session.agent)}):"
                if m.role == "tool":
                    prefix += f" (reply to {m.tool_call_id})"
                typer.echo(f"  {prefix} {content}")
                if reasoning:
                    for part in m.content:
                        if isinstance(part, ReasoningPart):
                            typer.echo(f"    reasoning: {part.text}")
                if m.role == "assistant":
                    for call in m.tool_calls:
                        typer.echo(f"    tool call {call.id} {call.name}")
                    if full and m.generation:
                        typer.echo(f"    generation: {m.generation}")

    asyncio.run(_main())
    raise typer.Exit(0)


@sessions_app.command()
def rename(
    session_id: str,
    title: str,
    config: ConfigPaths = None,
    data_dir: DataDir = None,
    log_file: LogFile = None,
    log_level: LogLevel = None,
    verbose: Verbose = False,
) -> None:
    """Rename a session."""

    resolved = _resolve_runtime_configuration(
        config, data_dir, log_file=log_file, log_level=log_level, verbose=verbose
    )

    async def _main() -> None:
        store = _build_store(None, False, resolved)
        try:
            try:
                resolved_session_id = await store.resolve_id(session_id)
            except (SessionNotFound, AmbiguousSessionId) as exc:
                _echo_error(str(exc))
                raise typer.Exit(2) from None
            await store.set_title(resolved_session_id, title)
        finally:
            await store.aclose()

    asyncio.run(_main())
    raise typer.Exit(0)


@sessions_app.command()
def delete(
    session_id: str,
    yes: bool = False,
    config: ConfigPaths = None,
    data_dir: DataDir = None,
    log_file: LogFile = None,
    log_level: LogLevel = None,
    verbose: Verbose = False,
) -> None:
    """Delete a session (asks for confirmation unless --yes)."""

    resolved = _resolve_runtime_configuration(
        config, data_dir, log_file=log_file, log_level=log_level, verbose=verbose
    )

    async def _main() -> None:
        store = _build_store(None, False, resolved)
        try:
            try:
                resolved_session_id = await store.resolve_id(session_id)
            except (SessionNotFound, AmbiguousSessionId) as exc:
                _echo_error(str(exc))
                raise typer.Exit(2) from None
            if not yes and not typer.confirm(f"Delete session {resolved_session_id}?", err=True):
                raise typer.Exit(1)
            await store.delete(resolved_session_id)
        finally:
            await store.aclose()

    asyncio.run(_main())
    raise typer.Exit(0)


@sessions_app.command()
def export(
    session_id: str,
    format: str = "json",
    output: str | None = None,
    config: ConfigPaths = None,
    data_dir: DataDir = None,
    log_file: LogFile = None,
    log_level: LogLevel = None,
    verbose: Verbose = False,
) -> None:
    """Export a session as JSON or Markdown (defaults to stdout)."""

    resolved = _resolve_runtime_configuration(
        config, data_dir, log_file=log_file, log_level=log_level, verbose=verbose
    )

    async def _main() -> str:
        store = _build_store(None, False, resolved)
        try:
            try:
                resolved_session_id = await store.resolve_id(session_id)
            except (SessionNotFound, AmbiguousSessionId) as exc:
                _echo_error(str(exc))
                raise typer.Exit(2) from None
            session = await store.get(resolved_session_id)
        finally:
            await store.aclose()

        if format == "json":
            from aodev_server.api.mappers import message_to_dto

            messages = [
                message_to_dto(m, agent=session.agent).model_dump(mode="json", exclude_none=True)
                for m in session.messages
            ]
            return json.dumps(
                {
                    "id": session.id,
                    "agent_id": session.agent.id if session.agent else "",
                    "title": session.title,
                    "messages": messages,
                },
                indent=2,
                ensure_ascii=False,
            )
        if format == "markdown":
            lines = [f"# {session.title or session.id}", ""]
            if session.agent is not None:
                lines.append(f"Agent: {session.agent.id}")
                lines.append("")
            for m in session.messages:
                lines.append(f"## {m.role} ({_author_label(m, session.agent)})")
                for part in m.content:
                    if isinstance(part, ReasoningPart):
                        lines.extend(f"> {line}" for line in part.text.splitlines())
                    elif isinstance(part, TextPart):
                        lines.append(part.text)
                lines.append("")
            return "\n".join(lines)
        _echo_error(f"unknown format {format!r}; use json or markdown")
        raise typer.Exit(2)

    text = asyncio.run(_main())
    if text is None:
        return
    if output is not None:
        Path(output).write_text(text, encoding="utf-8")
    else:
        typer.echo(text)
    raise typer.Exit(0)


db_app = typer.Typer(
    add_completion=False,
    help="Inspect the session database.",
)
app.add_typer(db_app, name="db")


@db_app.command()
def info(
    config: ConfigPaths = None,
    data_dir: DataDir = None,
    log_file: LogFile = None,
    log_level: LogLevel = None,
    verbose: Verbose = False,
) -> None:
    """Report session database details."""

    resolved = _resolve_runtime_configuration(
        config, data_dir, log_file=log_file, log_level=log_level, verbose=verbose
    )

    async def _main() -> None:
        db_path = resolve_db_path_from_data(None, resolved.values, resolved.default_db_path)
        store = SqliteSessionStore(db_path)
        try:
            version = await store.schema_version()
            sessions = await store.count_sessions()
            messages = await store.count_messages()
        finally:
            await store.aclose()
        size = db_path.stat().st_size if db_path.exists() else 0
        typer.echo(f"database: {db_path}")
        typer.echo(f"schema version: {version}")
        typer.echo(f"size: {size} bytes")
        typer.echo(f"sessions: {sessions}")
        typer.echo(f"messages: {messages}")

    asyncio.run(_main())
    raise typer.Exit(0)


def _truncate(content: str, max_len: int = 120) -> str:
    if len(content) <= max_len:
        return content
    return content[: max_len - 3] + "..."


@backends_app.command(name="list")
def list_backends(
    config: ConfigPaths = None,
    data_dir: DataDir = None,
    log_file: LogFile = None,
    log_level: LogLevel = None,
    verbose: Verbose = False,
) -> None:
    """List configured backends (id<TAB>kind) to stderr."""

    resolved = _resolve_runtime_configuration(
        config, data_dir, log_file=log_file, log_level=log_level, verbose=verbose
    )

    try:
        loaded = load_backends_from_data(resolved.values)
    except ConfigError as exc:
        _echo_error(f"configuration error: {exc}")
        raise typer.Exit(2) from None

    for backend_config in loaded.list():
        _echo_service(f"{backend_config.id}\t{backend_config.kind}")
    raise typer.Exit(0)


@backends_app.command()
def check(
    backend_id: str,
    config: ConfigPaths = None,
    data_dir: DataDir = None,
    log_file: LogFile = None,
    log_level: LogLevel = None,
    verbose: Verbose = False,
    load: LoadModel = False,
) -> None:
    """Check whether a backend is ready to serve requests.

    Reports readiness for the backend's configured model. Exit 0 when ready,
    1 when not ready, and 2 for an unknown backend. Catalog backends without a
    default explain that an agent can select a catalog model or the operator
    can set model in the backend configuration.
    """

    resolved = _resolve_runtime_configuration(
        config, data_dir, log_file=log_file, log_level=log_level, verbose=verbose
    )

    try:
        loaded = load_backends_from_data(resolved.values)
        backend = loaded.select(backend_id)
    except ConfigError as exc:
        _echo_error(f"configuration error: {exc}")
        raise typer.Exit(2) from None

    if isinstance(backend, BackendHealth):
        start = monotonic()
        status = asyncio.run(backend.check(load=load))
        if status.ok:
            detail = status.detail
            if load:
                duration_ms = int((monotonic() - start) * 1000)
                detail = f"{detail} (loaded in {duration_ms}ms)"
            _echo_service(f"{backend_id}: {detail}")
            raise typer.Exit(0)
        _echo_error(f"{backend_id}: {status.detail}")
        raise typer.Exit(1)
    _echo_service(f"{backend_id}: no health check available")
    raise typer.Exit(0)


def packaged_web_directory() -> Path | None:
    """Return the installed UI directory when its index is present."""
    directory = Path(__file__).resolve().parent / "web"
    return directory if (directory / "index.html").is_file() else None


@app.command()
def serve(
    host: Annotated[
        str | None,
        typer.Option("--host", help="Bind address (defaults to loopback 127.0.0.1)."),
    ] = None,
    port: Annotated[int | None, typer.Option("--port", help="Bind port (default 8000).")] = None,
    token_env: Annotated[
        str | None,
        typer.Option(
            "--token-env",
            envvar="AODEV_SERVER_TOKEN_ENV",
            help="Environment variable name holding the bearer token.",
        ),
    ] = None,
    no_auth: Annotated[
        bool,
        typer.Option(
            "--no-auth",
            help="Disable bearer authentication (loopback only).",
        ),
    ] = False,
    open_browser: Annotated[
        bool, typer.Option("--open", help="Open the login URL in a browser.")
    ] = False,
    config: ConfigPaths = None,
    data_dir: DataDir = None,
    config_no_save: Annotated[
        bool,
        typer.Option("--config-no-save", help="Do not update the managed configuration file."),
    ] = False,
    web_dir: Annotated[
        str | None, typer.Option("--web-dir", help="Directory containing the built WebUI.")
    ] = None,
    db: DbPath = None,
    log_file: LogFile = None,
    log_level: LogLevel = None,
    verbose: Verbose = False,
    conformance: Annotated[
        bool,
        typer.Option(
            "--conformance",
            help="Run the deterministic conformance backend instead of configured backends.",
        ),
    ] = False,
) -> None:
    """Start the HTTP API server (``aodev serve``)."""

    enable_server_error_reporting()
    startup: dict[str, Any] = {}

    def validate_startup(configuration: ResolvedConfiguration) -> None:
        validate_configuration_relationships(
            configuration.values, auth_enabled=not (no_auth or conformance)
        )
        db_path = resolve_db_path_from_data(db, configuration.values, configuration.default_db_path)
        startup["db_path"] = db_path
        startup["memory"] = (
            StubMemory()
            if conformance
            else SqliteMemoryStore(
                resolve_memory_path(configuration.values["memory"]["path"], session_path=db_path)
            )
        )
        startup["documentation"] = None if conformance else load_built_in_documentation()
        startup["loaded"] = load_backends_from_data(configuration.values)
        settings = load_server_settings_from_toml(
            configuration.values,
            host=host,
            port=port,
            token_env=token_env,
            no_auth=no_auth or conformance,
            db_path=db_path,
            web_dir=web_dir,
        )
        if settings.web_dir is None:
            packaged_web = packaged_web_directory()
            if packaged_web is not None:
                settings = dataclasses.replace(settings, web_dir=str(packaged_web))
        startup["settings"] = settings
        validate_bind_address(
            startup["settings"].host,
            startup["settings"].port,
            startup["settings"].auth_enabled,
        )
        load_workspace_root(configuration.values)
        load_workspace_exec_enabled(configuration.values)
        load_workspace_edit_enabled(configuration.values)
        load_workspace_write_enabled(configuration.values)
        startup["components"] = collect_component_runtime(startup["loaded"].backends)

    resolved = _resolve_runtime_configuration(
        config,
        data_dir,
        log_file=log_file,
        log_level=log_level,
        verbose=verbose,
        cli={
            "server.host": host,
            "server.port": port,
            "server.token_env": token_env,
            "server.web_dir": web_dir,
            "storage.path": str(db) if db is not None else None,
        },
        save=not conformance,
        no_save=config_no_save,
        validate=validate_startup,
    )

    loaded = startup["loaded"]

    memory = startup["memory"]
    if isinstance(memory, SqliteMemoryStore):
        try:
            asyncio.run(memory.initialize())
        except StorageError as exc:
            report_server_error("storage", "memory_initialize", error=exc)
            _echo_error(str(exc))
            raise typer.Exit(1) from None
    store = InMemorySessionStore() if conformance else SqliteSessionStore(startup["db_path"])
    turn_store = store
    workspace_root = load_workspace_root(resolved.values)
    exec_enabled = load_workspace_exec_enabled(resolved.values)
    edit_enabled = load_workspace_edit_enabled(resolved.values)
    write_enabled = load_workspace_write_enabled(resolved.values)

    settings = startup["settings"]

    if conformance:
        backends_map: dict[str, InferenceBackend] = {
            "conformance": ConformanceBackend(),
        }
        backend_configs_map: dict[str, BackendConfig] = {
            "conformance": BackendConfig(id="conformance", kind="stub"),
        }
        # Conformance keeps its explicit permissive registry; it is not built
        # per turn by the workspace factory.
        tools = PermissiveToolRegistry()
        inventory_tools = PermissiveToolRegistry()
        runner_workspace_root = None
    else:
        backends_map = loaded.backends
        backend_configs_map = {c.id: c for c in loaded.configs}
        # Build a fresh registry per turn in the runner so each turn starts at
        # the workspace root; pass None to defer to the factory.
        tools = None
        # A stable registry snapshot is used only for the inventory endpoint.
        # It falls back to any available backend so an inert default ID does
        # not block regular serve.
        inventory_tools = inventory_tool_registry(
            loaded,
            workspace_root,
            exec_enabled,
            edit_enabled,
            write_enabled,
        )
        runner_workspace_root = workspace_root

    # Disk skills are part of every deployment shape, including the
    # conformance profile: build the same snapshot for both so the profile
    # advertises `disk-skills` and exercises the production read path.
    disk_skills = resolved.get("disk_skills", default={})
    skill_workspace_roots = _skill_workspace_roots(resolved)
    configured_project_roots = tuple(Path(path) for path in disk_skills.get("project_roots", ()))
    catalog_context = resolve_skill_context(workspace_root)
    change_plan_settings = (
        ChangePlanSettings() if conformance else load_change_plan_settings(resolved.values)
    )
    workspace_roots_by_id = project_workspace_roots(catalog_context, skill_workspace_roots)
    stored_projects = ()
    if not conformance:
        # Workspace publication recovery and legacy scope binding mutate
        # durable state; the conformance profile stays out of both.
        if workspace_root is not None:
            recover_workspace_publications(workspace_root)
        if isinstance(store, ProjectStore):
            workspace_roots_by_id = asyncio.run(
                resolve_project_workspace_roots(
                    store, workspace_roots_by_id, change_plan_settings.workspace_parent
                )
            )
            stored_projects = asyncio.run(
                bind_legacy_project_scopes(
                    store,
                    asyncio.run(store.list_projects()),
                    workspace_roots_by_id,
                    configured_project_roots,
                )
            )
    disk_skills_snapshot = build_disk_skill_catalog(
        workspace_root,
        workspace_roots=skill_workspace_roots,
        project_roots=configured_project_roots,
        built_in_roots=tuple(Path(path) for path in disk_skills.get("built_in_roots", ())),
        stored_projects=stored_projects,
        workspace_roots_by_id=workspace_roots_by_id,
        context=catalog_context,
    )

    if resolved.file_snapshots:
        snapshot_source, snapshot_text = resolved.file_snapshots[-1]
        config_snapshot = capture_config_snapshot_from_text(snapshot_source, snapshot_text)
    else:
        config_snapshot = ConfigSnapshot(source="defaults", file=None, contents=None)

    system_config = build_system_config(resolved, components=startup.get("components"))
    system_config_sources = build_system_config_sources(resolved)

    app = create_app(
        settings=settings,
        backends=backends_map,
        backend_configs=backend_configs_map,
        store=store,
        turn_store=turn_store,
        tools=tools,
        inventory_tools=inventory_tools,
        integrations=conformance_integrations(store)
        if conformance
        else configured_integrations(store),
        mcp_enabled=not conformance and bool(resolved.get("server", "mcp_enabled", default=True)),
        workspace_root=runner_workspace_root,
        data_dir=data_dir,
        skill_workspace_roots=skill_workspace_roots,
        change_plan_settings=change_plan_settings,
        change_plans_enabled=not conformance,
        configuration_review_enabled=not conformance,
        built_in_skill_roots=tuple(
            Path(path) for path in resolved.get("disk_skills", "built_in_roots", default=())
        ),
        user_input_guide_enabled=not conformance,
        disk_skills_snapshot=disk_skills_snapshot,
        skill_install_enabled=not conformance,
        exec_enabled=exec_enabled,
        edit_enabled=edit_enabled,
        write_enabled=write_enabled,
        memory_obj=memory,
        documentation_obj=startup.get("documentation"),
        memory_digest_budget_bytes=resolved.values["memory"]["digest_budget_bytes"],
        memory_save_on_events=resolved.values["memory"]["save_on_events"],
        system_information_enabled=not conformance,
        repetition_min_fragment_length=resolved.values["repetition_detection"][
            "min_fragment_length"
        ],
        repetition_repeat_count=resolved.values["repetition_detection"]["repeat_count"],
        memory_tools_enabled=not conformance,
        config_snapshot=config_snapshot,
        system_config=system_config,
        system_config_sources=system_config_sources,
        openrouter_supported=not conformance,
        opencode_supported=not conformance,
        openspec_probe=None if conformance else OpenSpecCliProbe(),
        managed_config_store=(
            None
            if conformance
            else ManagedConfigurationStore(
                resolved, read_only=config_no_save, auth_enabled=settings.auth_enabled
            )
        ),
        clock=SystemClock(),
        ids=Uuid4IdGenerator(),
    )

    _route_uvicorn_logging_to_loguru()

    uvicorn_config = uvicorn.Config(
        app=app,
        host=settings.host,
        port=settings.port,
        log_config=None,
        timeout_graceful_shutdown=settings.shutdown_grace_seconds,
    )
    server = uvicorn.Server(uvicorn_config)
    sockets = None
    if "sockets" in inspect.signature(server.serve).parameters:
        sockets = [_bind_server_socket(settings)]
    _echo_service(f"serving on {settings.host}:{settings.port}")
    if settings.auth_enabled:
        _echo_service("bearer auth required on non-public paths")
    try:
        asyncio.run(_serve_with_login(server, settings, open_browser, sockets=sockets))
    finally:
        for listener in sockets or ():
            listener.close()
