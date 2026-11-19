"""The `aodev` command line: presentation over the wired agent loop."""

from __future__ import annotations

import asyncio
import dataclasses
import json
import logging
import os
import sys
import webbrowser
from pathlib import Path
from time import monotonic
from typing import Annotated
from urllib.parse import urlencode

import typer
import uvicorn
from aodev_core.authors import AGENT_KIND
from aodev_core.domain import BackendConfig, ReasoningPart, TextPart
from aodev_core.errors import AmbiguousSessionId, SessionNotFound
from aodev_core.events import (
    AgentEvent,
    ModelDelta,
    TurnFailed,
    TurnFinished,
)
from aodev_core.logging import (
    DEFAULT_LOG_FILE,
    DEFAULT_LOG_LEVEL,
    setup_logging,
)
from aodev_core.protocols import BackendHealth, InferenceBackend
from aodev_store import InMemorySessionStore, SqliteSessionStore
from loguru import logger

from aodev_server import hf_cache
from aodev_server.api.app import create_app
from aodev_server.api.mappers import message_author
from aodev_server.composition import build_services, build_tools
from aodev_server.config import (
    DEFAULT_BACKEND_ID,
    ConfigError,
    ServerSettings,
    load_backends,
    load_server_settings_from_toml,
    load_workspace_edit_enabled,
    load_workspace_exec_enabled,
    load_workspace_root,
    load_workspace_write_enabled,
    resolve_db_path,
    validate_bind_address,
)
from aodev_server.config_snapshot import capture_config_snapshot
from aodev_server.conformance_backend import (
    ConformanceBackend,
    PermissiveToolRegistry,
)
from aodev_server.local_token import TokenError, rotate_token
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
    server: uvicorn.Server, settings: ServerSettings, open_browser: bool
) -> None:
    task = asyncio.create_task(server.serve())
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
    config: ConfigPath = None,
    db: DbPath = None,
    url: bool = typer.Option(False, "--url"),
    rotate: bool = typer.Option(False, "--rotate"),
) -> None:
    """Print the current local credential or its login URL."""
    try:
        db_path = resolve_db_path(db, config)
        settings = load_server_settings_from_toml(config, db_path=db_path)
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
    log_file: LogFile = DEFAULT_LOG_FILE,
    log_level: LogLevel = DEFAULT_LOG_LEVEL,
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


def _validate_log_level(value: str) -> str:
    """Reject unknown log levels before a turn runs (Typer usage error, exit 2)."""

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
    int,
    typer.Option("--max-steps", min=1, help="Maximum number of backend calls per turn."),
]
BackendId = Annotated[
    str,
    typer.Option("--backend", help="Backend id to use for the turn."),
]
ConfigPath = Annotated[
    str | None,
    typer.Option("--config", help="Path to the TOML configuration file."),
]
LogFile = Annotated[
    Path,
    typer.Option(
        "--log-file",
        envvar="AODEV_LOG_FILE",
        help="Append-only log file.",
    ),
]
LogLevel = Annotated[
    str,
    typer.Option(
        "--log-level",
        envvar="AODEV_LOG_LEVEL",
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


def _setup(log_file: Path, log_level: str, verbose: bool) -> None:
    setup_logging(log_file, level=log_level, console=verbose)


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
            logger.opt(depth=6, exception=record.exc_info).log(
                record.levelname, record.getMessage()
            )

    for name in ("uvicorn", "uvicorn.access", "uvicorn.error"):
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers = [_InterceptHandler()]
        uvicorn_logger.propagate = False


def _build_store(
    db: Path | None,
    ephemeral: bool,
    config_path: str | Path | None,
):
    """Build the session store: in-memory under --ephemeral, SQLite otherwise."""

    if ephemeral:
        return InMemorySessionStore()
    return SqliteSessionStore(resolve_db_path(db, config_path))


async def _load_graph(
    backend_id: str,
    config_path: str | None,
    system_prompt: str,
    max_steps: int,
    db: Path | None,
    ephemeral: bool,
    session: str | None,
    last: bool,
    title: str | None,
):
    """Load backends, resolve the session store and session, and build the graph.

    Raises ConfigError (exit 2) for unknown or ambiguous session references.

    Returns ``(graph, loaded, store, workspace_root)`` so callers that rebuild
    the loop per input (notably ``chat``) can rebuild it with a fresh registry.
    """

    loaded = load_backends(config_path)
    store = _build_store(db, ephemeral, config_path)
    workspace_root = load_workspace_root(config_path)
    exec_enabled = load_workspace_exec_enabled(config_path)
    edit_enabled = load_workspace_edit_enabled(config_path)
    write_enabled = load_workspace_write_enabled(config_path)

    session_id: str | None = None
    if session is not None and last:
        raise ConfigError("--session and --last are mutually exclusive")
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
        exec_enabled=exec_enabled,
        edit_enabled=edit_enabled,
        write_enabled=write_enabled,
    )
    return graph, loaded, store, workspace_root


async def _run_turn(
    graph,
    user_input: str,
    *,
    show_events: bool,
) -> str | None:
    """Consume one turn, stream the reply to stdout, and return it (or None on failure)."""

    reply_written = False
    async for event in graph.loop.run(graph.agent, graph.session_id, user_input=user_input):
        if show_events:
            _echo_service(_format_event(event))
        if isinstance(event, ModelDelta) and event.part == "text":
            if not reply_written:
                reply_written = True
            typer.echo(event.text, nl=False, color=_color_mode())
        elif isinstance(event, TurnFinished):
            if not reply_written:
                typer.echo(event.message.text)
            reply_written = True
        elif isinstance(event, TurnFailed):
            _echo_error(
                f"{event.reason.value}: {event.detail}"
                + (f" (kind={event.error_kind.value})" if event.error_kind is not None else "")
            )
            return None
    if reply_written:
        typer.echo("")
    return "" if reply_written else None


@app.command()
def run(
    prompt: Annotated[str, typer.Argument(help="The user prompt for a single turn.")],
    system_prompt: SystemPrompt = "",
    max_steps: MaxSteps = 8,
    backend: BackendId = DEFAULT_BACKEND_ID,
    config: ConfigPath = None,
    log_file: LogFile = DEFAULT_LOG_FILE,
    log_level: LogLevel = DEFAULT_LOG_LEVEL,
    verbose: Verbose = False,
    show_events: ShowEvents = False,
    db: DbPath = None,
    ephemeral: Ephemeral = False,
    session: SessionOption = None,
    last: LastOption = False,
    title: TitleOption = None,
) -> None:
    """Create one session and run one turn with PROMPT."""

    _setup(log_file, log_level, verbose)

    if (session is not None or last) and system_prompt:
        _echo_error("--system-prompt is not allowed when continuing a session")
        raise typer.Exit(2)

    is_new = session is None and not last
    try:
        graph, _loaded, _store, _root = asyncio.run(
            _load_graph(
                backend,
                config,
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

    if is_new:
        _echo_service(f"session {graph.session_id}")
    reply = asyncio.run(_run_turn(graph, prompt, show_events=show_events))
    raise typer.Exit(0 if reply is not None else 1)


@app.command()
def chat(
    system_prompt: SystemPrompt = "",
    max_steps: MaxSteps = 8,
    backend: BackendId = DEFAULT_BACKEND_ID,
    config: ConfigPath = None,
    log_file: LogFile = DEFAULT_LOG_FILE,
    log_level: LogLevel = DEFAULT_LOG_LEVEL,
    verbose: Verbose = False,
    show_events: ShowEvents = False,
    db: DbPath = None,
    ephemeral: Ephemeral = False,
    session: SessionOption = None,
    last: LastOption = False,
) -> None:
    """Read lines from stdin and run one turn per non-empty line."""

    _setup(log_file, log_level, verbose)

    if (session is not None or last) and system_prompt:
        _echo_error("--system-prompt is not allowed when continuing a session")
        raise typer.Exit(2)

    try:
        graph, loaded, store, workspace_root = asyncio.run(
            _load_graph(
                backend,
                config,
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

    session_id = graph.session_id
    exec_enabled = load_workspace_exec_enabled(config)
    edit_enabled = load_workspace_edit_enabled(config)
    write_enabled = load_workspace_write_enabled(config)

    async def _main() -> int:
        for line in sys.stdin:
            text = line.rstrip("\n")
            if not text.strip():
                break
            turn_graph = graph
            if workspace_root is not None:
                # A fresh registry per input when a workspace is configured, so
                # each turn starts at the workspace root and navigation never
                # leaks between chat inputs. The existing session is continued.
                turn_graph = await build_graph(
                    loaded,
                    store,
                    backend,
                    system_prompt=system_prompt,
                    max_steps=max_steps,
                    session_id=session_id,
                    title=None,
                    workspace_root=workspace_root,
                    exec_enabled=exec_enabled,
                    edit_enabled=edit_enabled,
                    write_enabled=write_enabled,
                )
            reply = await _run_turn(turn_graph, text, show_events=show_events)
            if reply is None:
                return 1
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
    config: ConfigPath = None,
    log_file: LogFile = DEFAULT_LOG_FILE,
    log_level: LogLevel = DEFAULT_LOG_LEVEL,
    verbose: Verbose = False,
) -> None:
    """List stored sessions (id, agent, title, message count, last update)."""

    _setup(log_file, log_level, verbose)

    async def _main() -> None:
        store = _build_store(None, False, config)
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
    config: ConfigPath = None,
    log_file: LogFile = DEFAULT_LOG_FILE,
    log_level: LogLevel = DEFAULT_LOG_LEVEL,
    verbose: Verbose = False,
) -> None:
    """Show a session's header and messages."""

    _setup(log_file, log_level, verbose)

    async def _main() -> None:
        store = _build_store(None, False, config)
        try:
            try:
                resolved = await store.resolve_id(session_id)
            except (SessionNotFound, AmbiguousSessionId) as exc:
                _echo_error(str(exc))
                raise typer.Exit(2) from None
            session = await store.get(resolved)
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
    config: ConfigPath = None,
    log_file: LogFile = DEFAULT_LOG_FILE,
    log_level: LogLevel = DEFAULT_LOG_LEVEL,
    verbose: Verbose = False,
) -> None:
    """Rename a session."""

    _setup(log_file, log_level, verbose)

    async def _main() -> None:
        store = _build_store(None, False, config)
        try:
            try:
                resolved = await store.resolve_id(session_id)
            except (SessionNotFound, AmbiguousSessionId) as exc:
                _echo_error(str(exc))
                raise typer.Exit(2) from None
            await store.set_title(resolved, title)
        finally:
            await store.aclose()

    asyncio.run(_main())
    raise typer.Exit(0)


@sessions_app.command()
def delete(
    session_id: str,
    yes: bool = False,
    config: ConfigPath = None,
    log_file: LogFile = DEFAULT_LOG_FILE,
    log_level: LogLevel = DEFAULT_LOG_LEVEL,
    verbose: Verbose = False,
) -> None:
    """Delete a session (asks for confirmation unless --yes)."""

    _setup(log_file, log_level, verbose)

    async def _main() -> None:
        store = _build_store(None, False, config)
        try:
            try:
                resolved = await store.resolve_id(session_id)
            except (SessionNotFound, AmbiguousSessionId) as exc:
                _echo_error(str(exc))
                raise typer.Exit(2) from None
            if not yes and not typer.confirm(f"Delete session {resolved}?", err=True):
                raise typer.Exit(1)
            await store.delete(resolved)
        finally:
            await store.aclose()

    asyncio.run(_main())
    raise typer.Exit(0)


@sessions_app.command()
def export(
    session_id: str,
    format: str = "json",
    output: str | None = None,
    config: ConfigPath = None,
    log_file: LogFile = DEFAULT_LOG_FILE,
    log_level: LogLevel = DEFAULT_LOG_LEVEL,
    verbose: Verbose = False,
) -> None:
    """Export a session as JSON or Markdown (defaults to stdout)."""

    _setup(log_file, log_level, verbose)

    async def _main() -> str:
        store = _build_store(None, False, config)
        try:
            try:
                resolved = await store.resolve_id(session_id)
            except (SessionNotFound, AmbiguousSessionId) as exc:
                _echo_error(str(exc))
                raise typer.Exit(2) from None
            session = await store.get(resolved)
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
    config: ConfigPath = None,
    log_file: LogFile = DEFAULT_LOG_FILE,
    log_level: LogLevel = DEFAULT_LOG_LEVEL,
    verbose: Verbose = False,
) -> None:
    """Report session database details."""

    _setup(log_file, log_level, verbose)

    async def _main() -> None:
        db_path = resolve_db_path(None, config)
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
    config: ConfigPath = None,
    log_file: LogFile = DEFAULT_LOG_FILE,
    log_level: LogLevel = DEFAULT_LOG_LEVEL,
    verbose: Verbose = False,
) -> None:
    """List configured backends (id<TAB>kind) to stderr."""

    _setup(log_file, log_level, verbose)

    try:
        loaded = load_backends(config)
    except ConfigError as exc:
        _echo_error(f"configuration error: {exc}")
        raise typer.Exit(2) from None

    for backend_config in loaded.list():
        _echo_service(f"{backend_config.id}\t{backend_config.kind}")
    raise typer.Exit(0)


@backends_app.command()
def check(
    backend_id: str,
    config: ConfigPath = None,
    log_file: LogFile = DEFAULT_LOG_FILE,
    log_level: LogLevel = DEFAULT_LOG_LEVEL,
    verbose: Verbose = False,
    load: LoadModel = False,
) -> None:
    """Check whether a backend is ready to serve requests."""

    _setup(log_file, log_level, verbose)

    try:
        loaded = load_backends(config)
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
    config: ConfigPath = None,
    web_dir: Annotated[
        str | None, typer.Option("--web-dir", help="Directory containing the built WebUI.")
    ] = None,
    db: DbPath = None,
    log_file: LogFile = DEFAULT_LOG_FILE,
    log_level: LogLevel = DEFAULT_LOG_LEVEL,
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

    _setup(log_file, log_level, verbose)

    try:
        loaded = load_backends(config)
    except ConfigError as exc:
        _echo_error(f"configuration error: {exc}")
        raise typer.Exit(2) from None

    store = (
        InMemorySessionStore() if conformance else SqliteSessionStore(resolve_db_path(db, config))
    )
    services = build_services(loaded, store)
    turn_store = store
    workspace_root = load_workspace_root(config)
    exec_enabled = load_workspace_exec_enabled(config)
    edit_enabled = load_workspace_edit_enabled(config)
    write_enabled = load_workspace_write_enabled(config)

    try:
        settings = load_server_settings_from_toml(
            config,
            host=host,
            port=port,
            token_env=token_env,
            no_auth=no_auth or conformance,
            db_path=resolve_db_path(db, config),
            web_dir=web_dir,
        )
        validate_bind_address(settings.host, settings.port, settings.auth_enabled)
    except (ConfigError, TokenError) as exc:
        _echo_error(str(exc))
        raise typer.Exit(2) from None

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
        inventory_tools = build_tools(
            loaded.select(DEFAULT_BACKEND_ID),
            workspace_root,
            exec_enabled,
            edit_enabled,
            write_enabled,
        )
        runner_workspace_root = workspace_root

    config_snapshot = capture_config_snapshot(config)

    app = create_app(
        settings=settings,
        backends=backends_map,
        backend_configs=backend_configs_map,
        store=store,
        turn_store=turn_store,
        tools=tools,
        inventory_tools=inventory_tools,
        workspace_root=runner_workspace_root,
        exec_enabled=exec_enabled,
        edit_enabled=edit_enabled,
        write_enabled=write_enabled,
        memory_obj=services.memory,
        config_snapshot=config_snapshot,
        clock=services.clock,
        ids=services.ids,
    )

    _route_uvicorn_logging_to_loguru()

    _echo_service(f"serving on {settings.host}:{settings.port}")
    if settings.auth_enabled:
        _echo_service("bearer auth required on non-public paths")

    uvicorn_config = uvicorn.Config(
        app=app,
        host=settings.host,
        port=settings.port,
        log_config=None,
    )
    server = uvicorn.Server(uvicorn_config)
    asyncio.run(_serve_with_login(server, settings, open_browser))
