"""Portable natural name ordering for directory pagination."""

import re
from collections.abc import Callable, Iterable

from aodev_core.domain import Page

_NAME_TOKENS = re.compile(r"[0-9]+|.", re.DOTALL)


class CatalogCursorNotFound(ValueError):
    """A name-ordered cursor no longer identifies an eligible entry."""


def natural_name_key(name: str) -> tuple[tuple[int, int, str], ...]:
    key = []
    for token in _NAME_TOKENS.findall(name.casefold()):
        if token[0] in "0123456789":
            significant = token.lstrip("0")
            key.append((ord("0"), len(significant), significant))
        else:
            key.append((ord(token), 0, ""))
    return tuple(key)


def name_page[T](
    items: Iterable[T],
    limit: int,
    cursor: str | None,
    *,
    identity: Callable[[T], str],
    name: Callable[[T], str],
    tie_id: Callable[[T], str] | None = None,
) -> Page[T]:
    """Order eligible metadata and traverse by the previous item's identity."""
    ordered = sorted(
        items,
        key=lambda item: (
            natural_name_key(name(item)),
            (tie_id or identity)(item),
            identity(item),
        ),
    )
    start = 0
    if cursor is not None:
        for index, item in enumerate(ordered):
            if identity(item) == cursor:
                start = index + 1
                break
        else:
            raise CatalogCursorNotFound("Cursor is absent from the eligible directory")
    page = tuple(ordered[start : start + limit])
    next_cursor = identity(page[-1]) if start + limit < len(ordered) else None
    return Page(page, next_cursor)


def name_id_page(entries: Iterable[tuple[str, str]], limit: int, cursor: str | None) -> Page[str]:
    page = name_page(
        entries, limit, cursor, identity=lambda item: item[0], name=lambda item: item[1]
    )
    return Page(tuple(item[0] for item in page.items), page.cursor)
