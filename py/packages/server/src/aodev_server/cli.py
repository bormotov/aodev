"""The `aodev` command line: presentation over the wired agent loop."""

from __future__ import annotations

import asyncio
import dataclasses
import os
import sys
from pathlib import Path
from time import monotonic
from typing import Annotated

import typer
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
from aodev_core.protocols import BackendHealth
from loguru import logger

from aodev_server import hf_cache
from aodev_server.config import (
    DEFAULT_BACKEND_ID,
    ConfigError,
    load_backends,
)
from aodev_server.wiring import build_graph

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    help="Run agent turns against the configured backend composition.",
)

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


async def _load_graph(
    backend_id: str,
    config_path: str | None,
    system_prompt: str,
    max_steps: int,
    session_id: str,
):
    """Load backends and build the graph, raising ConfigError on failure."""

    loaded = load_backends(config_path)
    return await build_graph(
        loaded,
        backend_id,
        system_prompt=system_prompt,
        max_steps=max_steps,
        session_id=session_id,
    )


async def _run_turn(
    graph,
    user_input: str,
    *,
    show_events: bool,
) -> str | None:
    """Consume one turn, stream the reply to stdout, and return it (or None on failure)."""

    reply_written = False
    async for event in graph.loop.run(graph.agent, graph.session_id, user_input):
        if show_events:
            _echo_service(_format_event(event))
        if isinstance(event, ModelDelta):
            if not reply_written:
                reply_written = True
            typer.echo(event.text, nl=False, color=_color_mode())
        elif isinstance(event, TurnFinished):
            if not reply_written:
                typer.echo(event.message.content)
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
) -> None:
    """Create one session and run one turn with PROMPT."""

    _setup(log_file, log_level, verbose)

    try:
        graph = asyncio.run(_load_graph(backend, config, system_prompt, max_steps, "run-session"))
    except ConfigError as exc:
        _echo_error(f"configuration error: {exc}")
        raise typer.Exit(2) from None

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
) -> None:
    """Read lines from stdin and run one turn per non-empty line."""

    _setup(log_file, log_level, verbose)

    try:
        graph = asyncio.run(_load_graph(backend, config, system_prompt, max_steps, "chat-session"))
    except ConfigError as exc:
        _echo_error(f"configuration error: {exc}")
        raise typer.Exit(2) from None

    async def _main() -> int:
        for line in sys.stdin:
            text = line.rstrip("\n")
            if not text.strip():
                break
            reply = await _run_turn(graph, text, show_events=show_events)
            if reply is None:
                return 1
        return 0

    raise typer.Exit(asyncio.run(_main()))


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
