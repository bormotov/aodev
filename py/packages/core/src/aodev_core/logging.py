"""Logging configuration shared by every Python component.

Library modules obtain ``logger`` from loguru and never configure sinks. Each
entry point calls :func:`setup_logging` exactly once at startup.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from loguru import logger

from aodev_core.paths import user_directories

DEFAULT_LOG_FILE = user_directories().logs / "aodev.log"
DEFAULT_LOG_LEVEL = "INFO"
LOG_FORMAT = (
    "{time:YYYY-MM-DD HH:mm:ss.SSS} | {level} | "
    "session={extra[session_id]} | {name}:{function}:{line} - {message}"
)
CONSOLE_FORMAT = (
    "{time:YYYY-MM-DD HH:mm:ss.SSS} | <level>{level}</level> | "
    "session={extra[session_id]} | {name}:{function}:{line} - <level>{message}</level>"
)
LEVEL_COLORS = {
    "DEBUG": "<cyan>",
    "INFO": "<cyan>",
    "WARNING": "<yellow>",
    "ERROR": "<red>",
    "CRITICAL": "<red>",
}


def _resolve_colorize(colorize: bool | None) -> bool | None:
    """Honour ``NO_COLOR`` and otherwise leave color to loguru's TTY detection."""

    if colorize is not None:
        return colorize
    return False if "NO_COLOR" in os.environ else None


def setup_logging(
    log_file: str | Path = DEFAULT_LOG_FILE,
    level: str = DEFAULT_LOG_LEVEL,
    console: bool = False,
    colorize: bool | None = None,
) -> None:
    """Configure the process-wide loguru sinks.

    Replaces any previous configuration, creates the log file's parent
    directory, and appends to the file. A stderr sink is added only when
    ``console`` is true; nothing is ever written to stdout. The file sink is
    always plain; the console sink is colored by level when stderr is a TTY,
    unless ``NO_COLOR`` is set. ``colorize`` overrides the detection for tests.
    """

    logger.remove()
    logger.configure(extra={"session_id": "-"})
    path = Path(log_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    logger.add(
        path,
        level=level,
        format=LOG_FORMAT,
        mode="a",
        encoding="utf-8",
        colorize=False,
        backtrace=False,
        diagnose=False,
    )
    if console:
        for name, color in LEVEL_COLORS.items():
            logger.level(name, color=color)
        logger.add(
            sys.stderr,
            level=level,
            format=CONSOLE_FORMAT,
            colorize=_resolve_colorize(colorize),
            backtrace=False,
            diagnose=False,
        )
