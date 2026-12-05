"""Live OpenCode Markdown command discovery."""

from __future__ import annotations

import os
import re
import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml
from aodev_core.domain import CommandArgumentRange, CommandDisplay, SkillContext

from aodev_server import skill_discovery
from aodev_server.skill_markdown import split_skill_markdown

type TemplateOrigin = Literal["built-in", "global", "workspace", "project"]

RESERVED_COMMAND_NAMES = frozenset({"compact", "help", "search"})
_PLACEHOLDER = re.compile(r"\$(ARGUMENTS|[1-9][0-9]*)")


@dataclass(frozen=True, slots=True)
class CommandTemplate:
    name: str
    origin: TemplateOrigin
    description: str
    body: str


def discover_command_templates(
    context: SkillContext, data_dir: Path, built_in_roots: tuple[Path, ...]
) -> dict[str, CommandTemplate]:
    if not skill_discovery.SKILL_DIRECTORIES_TRUSTED:
        return {}

    templates: dict[str, CommandTemplate] = {}
    workspace = Path(context.workspace_root) if context.workspace_root is not None else None
    project = Path(context.project_root) if context.project_root is not None else None
    for root in reversed(built_in_roots):
        templates.update(_discover(root, "built-in"))
    templates.update(_discover(data_dir, "global"))
    if workspace is not None:
        templates.update(_discover(workspace, "workspace"))
        if project is not None:
            templates.update(_discover(project, "project", within=workspace))
    return templates


def _discover(
    root: Path, origin: TemplateOrigin, *, within: Path | None = None
) -> dict[str, CommandTemplate]:
    try:
        root = root.resolve(strict=True)
        if within is not None and not root.is_relative_to(within.resolve(strict=True)):
            return {}
    except (OSError, RuntimeError):
        return {}

    base = root if origin == "built-in" else root / ".opencode"
    templates: dict[str, CommandTemplate] = {}
    for directory_name in ("command", "commands"):
        source = base / directory_name
        try:
            source = source.resolve(strict=True)
        except (OSError, RuntimeError):
            continue
        if not source.is_relative_to(root):
            continue
        for directory, dirs, files in os.walk(source, followlinks=False):
            dirs[:] = sorted(
                name for name in dirs if not name.startswith(".") and name != "node_modules"
            )
            for filename in sorted(files):
                if filename.startswith(".") or not filename.endswith(".md"):
                    continue
                path = Path(directory) / filename
                name = path.relative_to(source).with_suffix("").as_posix()
                if name in RESERVED_COMMAND_NAMES or any(char.isspace() for char in name):
                    continue
                template = _read_template(path, source, name, origin)
                if template is not None:
                    templates[name] = template
    return templates


def _read_template(
    path: Path, source: Path, name: str, origin: TemplateOrigin
) -> CommandTemplate | None:
    try:
        resolved = path.resolve(strict=True)
        if not resolved.is_relative_to(source) or not resolved.is_file():
            return None
        frontmatter, body = split_skill_markdown(resolved.read_text(encoding="utf-8"))
        metadata = (
            {} if frontmatter is None or not frontmatter.strip() else yaml.safe_load(frontmatter)
        )
        description = metadata.get("description", "") if isinstance(metadata, dict) else None
        if not isinstance(description, str) or not body.strip():
            return None
    except (OSError, RuntimeError, ValueError, yaml.YAMLError):
        return None
    return CommandTemplate(name, origin, description, body.strip())


def command_argument_hint(body: str) -> str:
    numbered = sorted(_command_placeholders(body) - {"ARGUMENTS"}, key=_position_order)
    if numbered:
        return " ".join([*(f"[${number}]" for number in numbered[:-1]), f"[${numbered[-1]} ...]"])
    return "[arguments]"


def _command_placeholders(body: str) -> set[str]:
    return {match[1] for match in _PLACEHOLDER.finditer(body)}


def _position_order(number: str) -> tuple[int, str]:
    return len(number), number


def expand_command_template(
    body: str, arguments: str, *, command_line: str
) -> tuple[str, CommandDisplay]:
    has_arguments = bool(arguments.strip())
    placeholders = _command_placeholders(body)
    if not placeholders:
        if has_arguments:
            start = len(body) + 2
            span = CommandArgumentRange(start, start + len(arguments))
            return f"{body}\n\n{arguments}", CommandDisplay(command_line, (span,), ())
        return body, CommandDisplay(command_line, (), (len(body),))

    values = {"ARGUMENTS": arguments}
    numbered = placeholders - values.keys()
    if numbered:
        highest = max(numbered, key=_position_order)
        try:
            positions = shlex.split(arguments)
        except ValueError:
            raise ValueError("Command arguments contain invalid quoting.") from None
        for index, value in enumerate(positions, start=1):
            number = str(index)
            values[number] = " ".join(positions[index - 1 :]) if number == highest else value

    ranges: list[CommandArgumentRange] = []
    defaults: list[int] = []
    length_change = 0

    def substitute(match: re.Match[str]) -> str:
        nonlocal length_change
        value = values.get(match[1], "")
        start = match.start() + length_change
        length_change += len(value) - len(match[0])
        if not has_arguments:
            defaults.append(start)
        elif value:
            ranges.append(CommandArgumentRange(start, start + len(value)))
        return value

    text = _PLACEHOLDER.sub(substitute, body)
    return text, CommandDisplay(command_line, tuple(ranges), tuple(defaults))
