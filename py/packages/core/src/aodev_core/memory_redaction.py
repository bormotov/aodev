"""Detect and replace secrets supplied as memory entry text."""

import re
import tomllib
from bisect import bisect_right
from dataclasses import dataclass
from functools import cache
from importlib.resources import files

from aodev_core.errors import StorageError

_KIND_PATTERN = r"[a-z][a-z0-9-]{0,63}"
_PLACEHOLDER = re.compile(rf"\[REDACTED:{_KIND_PATTERN}\]")


@dataclass(frozen=True, slots=True)
class _Rule:
    kind: str
    pattern: re.Pattern[str]
    capture: str


class MemoryRedactor:
    def __init__(self, rules: tuple[_Rule, ...]) -> None:
        self._rules = rules

    @classmethod
    def from_toml(cls, catalog: str) -> "MemoryRedactor":
        try:
            data = tomllib.loads(catalog)
            if (
                set(data) != {"version", "rules"}
                or type(data["version"]) is not int
                or data["version"] != 1
                or not isinstance(data["rules"], list)
                or not data["rules"]
            ):
                raise ValueError
            rules = []
            for item in data["rules"]:
                if set(item) != {"kind", "pattern", "capture"}:
                    raise ValueError
                kind, expression, capture = item["kind"], item["pattern"], item["capture"]
                if not re.fullmatch(_KIND_PATTERN, kind):
                    raise ValueError
                pattern = re.compile(expression)
                if capture not in pattern.groupindex:
                    raise ValueError
                rules.append(_Rule(kind, pattern, capture))
        except (ValueError, TypeError, re.error):
            raise ValueError("invalid memory redaction catalog") from None
        return cls(tuple(rules))

    def redact(self, text: str) -> tuple[str, tuple[str, ...]]:
        placeholders = [match.span() for match in _PLACEHOLDER.finditer(text)]
        placeholder_starts = [start for start, _ in placeholders]
        spans: list[tuple[int, int, int]] = []
        kinds: set[str] = set()
        for priority, rule in enumerate(self._rules):
            for match in rule.pattern.finditer(text):
                start, end = match.span(rule.capture)
                if start == end:
                    continue
                preceding = bisect_right(placeholder_starts, start) - 1
                if preceding >= 0 and end <= placeholders[preceding][1]:
                    continue
                spans.append((start, end, priority))
                kinds.add(rule.kind)
        if not spans:
            return text, ()

        merged: list[tuple[int, int, int]] = []
        for start, end, priority in sorted(spans):
            if merged and start < merged[-1][1]:
                previous_start, previous_end, previous_priority = merged[-1]
                merged[-1] = (
                    previous_start,
                    max(end, previous_end),
                    min(priority, previous_priority),
                )
            else:
                merged.append((start, end, priority))
        fragments = []
        cursor = 0
        for start, end, priority in merged:
            fragments.extend((text[cursor:start], f"[REDACTED:{self._rules[priority].kind}]"))
            cursor = end
        fragments.append(text[cursor:])
        return "".join(fragments), tuple(sorted(kinds))


@cache
def _bundled_redactor() -> MemoryRedactor:
    catalog = files("aodev_core").joinpath("memory_redaction_rules.toml")
    return MemoryRedactor.from_toml(catalog.read_text(encoding="utf-8"))


def redact_memory_text(text: str) -> tuple[str, tuple[str, ...]]:
    try:
        return _bundled_redactor().redact(text)
    except Exception:
        # Matcher and resource exceptions can contain input, patterns or paths.
        raise StorageError("memory text redaction failed") from None
