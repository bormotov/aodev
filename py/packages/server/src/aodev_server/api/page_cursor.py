"""Opaque, scope-bound HTTP pagination cursors."""

import hmac
import json
import re
import secrets

_CURSOR = re.compile(r"([1-9][0-9]{0,18})-([0-9a-f]{32})")


class ScopedPageCursor:
    """Sign a compact store position bound to the supplied scope."""

    def __init__(self) -> None:
        self._key = secrets.token_bytes(32)

    def encode(self, position: str, binding: tuple[str | None, ...]) -> str:
        data = json.dumps((position, binding), ensure_ascii=False, separators=(",", ":")).encode(
            "utf-8"
        )
        return f"{position}-{hmac.digest(self._key, data, 'sha256')[:16].hex()}"

    def decode(self, cursor: str, binding: tuple[str | None, ...]) -> str:
        match = _CURSOR.fullmatch(cursor)
        if match is None or not hmac.compare_digest(cursor, self.encode(match[1], binding)):
            raise ValueError("invalid cursor")
        return match[1]
