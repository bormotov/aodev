"""Keyset cursors and turn projection shared by the session stores."""

import base64
import json
from datetime import UTC, datetime

from aodev_core.domain import BackendErrorHistoryEntry, Turn

type FailureKey = tuple[int, str, str]


def failure_key(turn: Turn, sequence: int | None) -> FailureKey:
    if sequence is not None:
        return sequence, "", ""
    return 0, legacy_failure_timestamp(turn.finished_at), turn.id


def legacy_failure_timestamp(value: str | None) -> str:
    if not value:
        return ""
    try:
        timestamp = datetime.fromisoformat(value)
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=UTC)
        return timestamp.astimezone(UTC).isoformat(timespec="microseconds")
    except (ValueError, OverflowError):
        return value


def encode_failure_cursor(session_id: str, key: FailureKey) -> str:
    payload = json.dumps([session_id, *key], ensure_ascii=False, separators=(",", ":")).encode(
        "utf-8"
    )
    return base64.urlsafe_b64encode(payload).decode().rstrip("=")


def decode_failure_cursor(session_id: str, cursor: str | None) -> FailureKey:
    if cursor is None:
        return -1, "", ""
    if len(cursor) > 1024:
        raise ValueError("invalid backend error history cursor")
    try:
        payload = base64.b64decode(cursor + "=" * (-len(cursor) % 4), b"-_", validate=True)
        values = json.loads(payload)
        if not isinstance(values, list):
            raise ValueError
        scope, sequence, finished_at, turn_id = values
        if (
            scope == session_id
            and type(sequence) is int
            and 0 <= sequence <= 2**63 - 1
            and isinstance(finished_at, str)
            and isinstance(turn_id, str)
            and ((not finished_at and not turn_id) if sequence else bool(turn_id))
        ):
            key = (sequence, finished_at, turn_id)
            if encode_failure_cursor(session_id, key) == cursor:
                return key
    except ValueError:
        pass
    raise ValueError("invalid backend error history cursor")


def history_entry(turn: Turn, after_message_id: str | None) -> BackendErrorHistoryEntry:
    return BackendErrorHistoryEntry(
        turn_id=turn.id,
        finished_at=turn.finished_at,
        after_message_id=after_message_id,
        error_kind=turn.error_kind,
        stored_detail=turn.detail,
        source=turn.source,
        participant_id=turn.participant_id,
    )
