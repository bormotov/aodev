"""Session-owned MCP connections, tool mapping and result normalization."""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
from collections.abc import AsyncIterator, Iterator, Mapping, Sequence
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, timedelta
from http import HTTPStatus
from typing import TYPE_CHECKING, Any

from aodev_core.domain import ToolCall, ToolResult, ToolSpec
from aodev_core.error_reporting import report_server_error
from aodev_core.errors import SkillNotFound, ToolExecutionError
from aodev_core.integrations import IntegrationContribution, IntegrationTool
from aodev_store.mcp import McpRecord, McpRecordNotFound, McpRevisionConflict
from mcp import types as mcp_types
from mcp.shared.exceptions import McpError

from aodev_server.integrations import CredentialUnavailable
from aodev_server.mcp import client as mcp_client
from aodev_server.mcp.client import REQUEST_SECONDS

if TYPE_CHECKING:
    from aodev_server.mcp.service import McpIntegrationService

__all__ = [
    "MAX_RESULT_BYTES",
    "STATE_LOSS_NOTICE",
    "McpRuntime",
    "McpTool",
    "mcp_tool_alias",
    "normalize_call_result",
]

MAX_RESULT_BYTES = 64 * 1024
MAX_DIAGNOSTIC_CHARS = 500
_DIAGNOSTIC_SCAN_BYTES = 64 * 1024
_DIAGNOSTIC_BLOCKS = 32
_IDLE_POLL_SECONDS = 0.05
_CLOSE_DRAIN_SECONDS = 2.0
_SHUTDOWN_DRAIN_SECONDS = 5.0
_TOOL_NAME_MAX = 64
_ALIAS_HASH_CHARS = 8
_FALLBACK_HASH_CHARS = 8
_RESULT_TRUNCATED = "\n[result truncated]"
STATE_LOSS_NOTICE = (
    "[MCP notice] The connection was reconnected; unsaved application state may have been lost."
)
# Compatibility alias for the notice text used by the runtime and tests.
_STATE_LOSS_NOTICE = STATE_LOSS_NOTICE

_UNCERTAIN_TIMEOUT = (
    "Its completion is uncertain and side effects may already have occurred. "
    "The call was not retried."
)
_BLENDER_BRIDGE_TIMEOUT = "Blender bridge timed out"
_BLENDER_CLI_TIMEOUT = "Blender CLI timed out"
_BLENDER_DIAGNOSTICS = (
    (
        re.compile(r"\bCannot connect to Blender at\s+", re.IGNORECASE),
        "Blender bridge is unavailable",
    ),
    (re.compile(r"\bBlender connection timed out at\s+", re.IGNORECASE), _BLENDER_BRIDGE_TIMEOUT),
    (
        re.compile(r"\bBlender CLI timed out after\s+\d+(?:\.\d+)?s\b", re.IGNORECASE),
        _BLENDER_CLI_TIMEOUT,
    ),
)

_SAFE_DIAGNOSTIC_PATTERNS = (
    re.compile(
        r"(?i)ModuleNotFoundError: No module named ['\"]([A-Za-z_][A-Za-z0-9_.]{0,127})['\"]"
    ),
    re.compile(
        r"(?i)(FileNotFoundError|PermissionError|ConnectionRefusedError|TimeoutError): "
        r"([^\r\n]{1,300})"
    ),
    re.compile(
        r"(?i)(connection refused|permission denied|executable not found|file not found)"
        r"(?:[: ]+([A-Za-z0-9_. -]{1,200}))?"
    ),
)


def safe_mcp_diagnostic(result: object, sensitive_values: Sequence[str] = ()) -> str | None:
    """Extract one recognized cause from bounded MCP text without echoing inputs."""
    try:
        blocks = result.content
        if not isinstance(blocks, Sequence):
            return None
        pieces: list[str] = []
        used = 0
        for block in blocks[:_DIAGNOSTIC_BLOCKS]:
            if not isinstance(block, mcp_types.TextContent) or not isinstance(block.text, str):
                continue
            raw = block.text
            size = len(raw.encode("utf-8", errors="replace"))
            if used + size > _DIAGNOSTIC_SCAN_BYTES:
                remaining = max(0, _DIAGNOSTIC_SCAN_BYTES - used)
                if remaining < 2:
                    break
                half = remaining // 2
                encoded = raw.encode("utf-8", errors="replace")
                head = encoded[:half].decode("utf-8", errors="ignore")
                tail = encoded[-(remaining - half) :].decode("utf-8", errors="ignore")
                # Keep complete lines at the scan boundaries so fragments cannot
                # be accidentally joined into a fabricated diagnostic.
                head = head[: head.rfind("\n") + 1] if "\n" in head else ""
                tail = tail[tail.find("\n") + 1 :] if "\n" in tail else ""
                raw = head + "\n" + tail if head and tail else head or tail
            pieces.append(raw)
            used += len(raw.encode("utf-8", errors="replace"))
            if used >= _DIAGNOSTIC_SCAN_BYTES:
                break
        joined = "\n".join(pieces)
        # Reject the whole response if it contains controls or any echoed sensitive input.
        if any(ord(char) < 32 and char not in "\r\n\t" for char in joined):
            return None
        compact = re.sub(r"\s+", "", joined)
        if any(
            value and (value in joined or re.sub(r"\s+", "", value) in compact)
            for value in sensitive_values
        ):
            return None
        if re.search(r"(?i)(?:bearer\s+\S+|(?:token|secret|password|api[_-]?key)\s*[=:])", joined):
            return None
        for pattern, cause in _BLENDER_DIAGNOSTICS:
            if pattern.search(joined):
                return cause
        matches: list[tuple[int, str]] = []
        for pattern in _SAFE_DIAGNOSTIC_PATTERNS:
            for match in pattern.finditer(joined):
                if pattern is _SAFE_DIAGNOSTIC_PATTERNS[0]:
                    candidate = f"ModuleNotFoundError: No module named '{match.group(1)}'"
                elif pattern is _SAFE_DIAGNOSTIC_PATTERNS[1]:
                    candidate = f"{match.group(1)}: {match.group(2)}"
                else:
                    candidate = match.group(0).strip()
                if re.search(
                    r"(?i)(?:/|\\\\|https?://|traceback|stack|please|run |execute|ignore|"
                    r"system prompt)",
                    candidate,
                ):
                    continue
                matches.append((match.start(), candidate))
        if not matches:
            return None
        candidate = matches[-1][1]
        candidate = " ".join(candidate.split())
        if not candidate or len(candidate) > MAX_DIAGNOSTIC_CHARS:
            return None
        return candidate
    except Exception:
        return None


def mcp_tool_alias(integration_id: str, remote_name: str) -> str:
    """Return a stable backend tool name namespaced by its MCP connection.

    All tools from one connection share one short connection-ID digest prefix.
    Valid original tool names are kept verbatim so they remain recognizable.
    Names that are not model-compatible or that exceed the length budget get a
    sanitized/truncated body plus a short digest of the original name so two
    distinct remote names cannot collapse to the same alias.
    """
    connection_digest = hashlib.sha256(
        integration_id.encode("utf-8", errors="surrogatepass")
    ).hexdigest()[:_ALIAS_HASH_CHARS]
    prefix = f"mcp_{connection_digest}_"
    available = _TOOL_NAME_MAX - len(prefix)
    if re.fullmatch(rf"[A-Za-z0-9_-]{{1,{available}}}", remote_name):
        return prefix + remote_name
    normalized = re.sub(r"[^A-Za-z0-9_-]+", "_", remote_name).strip("_") or "tool"
    tail = hashlib.sha256(remote_name.encode("utf-8", errors="surrogatepass")).hexdigest()[
        :_FALLBACK_HASH_CHARS
    ]
    room = available - len(tail) - 1
    body = normalized[:room].rstrip("_") or "tool"
    return f"{prefix}{body}_{tail}"


def _mime_type(value: object, fallback: str = "application/octet-stream") -> str:
    text = value if isinstance(value, str) else ""
    if re.fullmatch(r"[A-Za-z0-9!#$&^_.+-]+/[A-Za-z0-9!#$&^_.+-]+", text):
        return text[:120]
    return fallback


def _truncate_utf8(text: str, limit: int) -> str:
    encoded = text.encode("utf-8", errors="replace")
    if len(encoded) <= limit:
        return encoded.decode("utf-8")
    if limit <= 0:
        return ""
    kept = encoded[:limit]
    while kept:
        try:
            return kept.decode("utf-8")
        except UnicodeDecodeError:
            kept = kept[:-1]
    return ""


def _bounded_text(text: str, limit: int = MAX_RESULT_BYTES) -> str:
    encoded = text.encode("utf-8", errors="replace")
    if len(encoded) <= limit:
        return encoded.decode("utf-8")
    marker = _RESULT_TRUNCATED.encode()
    if limit <= len(marker):
        return _truncate_utf8(text, limit)
    return _truncate_utf8(text, limit - len(marker)) + _RESULT_TRUNCATED


def _json_text(value: object) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)
    except (TypeError, ValueError, RecursionError):
        return "[structured content omitted]"


def normalize_call_result(result: mcp_types.CallToolResult) -> str:
    """Convert MCP result content to bounded text without raw media bytes.

    Text and structured data are preserved as ordinary result text. Binary
    content (images, audio and blob resources) is represented only by a MIME
    placeholder so encoded bytes never enter history or model input.
    """
    segments: list[str] = []
    seen_bytes = 0
    budget = MAX_RESULT_BYTES
    truncated = False

    def add(segment: str) -> None:
        nonlocal seen_bytes, truncated
        if truncated or not segment:
            return
        separator = 1 if segments else 0
        length = len(segment.encode("utf-8", errors="replace"))
        if seen_bytes + separator + length > budget:
            remaining = max(0, budget - seen_bytes - separator)
            part = _truncate_utf8(segment, remaining)
            if part:
                segments.append(part)
            truncated = True
            return
        segments.append(segment)
        seen_bytes += separator + length

    for block in result.content:
        if isinstance(block, mcp_types.TextContent):
            add(block.text)
        elif isinstance(block, mcp_types.ImageContent):
            add(f"[image omitted: {_mime_type(getattr(block, 'mimeType', None), 'image/*')}]")
        elif isinstance(block, mcp_types.AudioContent):
            add(f"[audio omitted: {_mime_type(getattr(block, 'mimeType', None), 'audio/*')}]")
        elif isinstance(block, mcp_types.EmbeddedResource):
            resource = block.resource
            if isinstance(resource, mcp_types.TextResourceContents):
                add(resource.text)
            else:
                mime = _mime_type(getattr(resource, "mimeType", None))
                add(f"[resource omitted: {mime}]")
        elif isinstance(block, mcp_types.ResourceLink):
            mime = _mime_type(getattr(block, "mimeType", None))
            add(f"[resource link omitted: {mime}]")
        else:  # pragma: no cover - future SDK content blocks
            kind = getattr(block, "type", "content")
            add(f"[unsupported content omitted: {kind}]")
        if truncated:
            break
    if result.structuredContent is not None and not truncated:
        add(_json_text(result.structuredContent))
    text = "\n".join(segments)
    if truncated:
        marker = _RESULT_TRUNCATED
        allowed = max(0, MAX_RESULT_BYTES - len(marker.encode()))
        return _truncate_utf8(text, allowed) + marker
    return _bounded_text(text)


def _connection_fingerprint(record: McpRecord, secrets: Mapping[str, Any]) -> str:
    transport = record.transport
    material: dict[str, Any] = {
        "id": record.id,
        "transport": transport,
    }
    if transport["type"] == "stdio":
        material["environment"] = secrets.get("environment", {})
    elif transport.get("auth_mode") in {"bearer", "api_key"}:
        material["secret"] = secrets.get("secret")
    encoded = json.dumps(material, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode()).hexdigest()


def _auth_available(record: McpRecord, secrets: Mapping[str, Any], now: float) -> bool:
    transport = record.transport
    if transport["type"] == "stdio":
        return True
    mode = transport["auth_mode"]
    if mode == "anonymous":
        return True
    if mode in {"bearer", "api_key"}:
        return isinstance(secrets.get("secret"), str) and bool(secrets["secret"])
    tokens = secrets.get("oauth_tokens")
    if not isinstance(tokens, dict) or not tokens.get("access_token"):
        return False
    expires = secrets.get("oauth_expires_at")
    if expires is not None and expires <= now and not tokens.get("refresh_token"):
        return False
    return True


def _build_auth(record: McpRecord, secrets: dict[str, Any]):
    if (
        record.transport["type"] != "streamable_http"
        or record.transport.get("auth_mode") != "oauth"
    ):
        return None, None
    from aodev_server.mcp.oauth import BufferedOAuthStorage, auth_provider

    storage = BufferedOAuthStorage(secrets)
    callback = secrets.get("oauth_callback") or "http://127.0.0.1/callback"
    return auth_provider(record, storage, callback), storage


@dataclass(frozen=True, slots=True)
class _ConnectionSpec:
    session_id: str
    record: McpRecord = field(repr=False)
    secrets: Mapping[str, Any] = field(repr=False)
    fingerprint: str
    epoch: int


class _OpenFailure(Exception):
    def __init__(self, cause: BaseException) -> None:
        super().__init__(type(cause).__name__)
        self.cause = cause


def _causes(error: BaseException):
    seen: set[int] = set()
    stack: list[BaseException] = [error]
    while stack:
        current = stack.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        yield current
        if isinstance(current, BaseExceptionGroup):
            stack.extend(current.exceptions)
        if current.__cause__ is not None:
            stack.append(current.__cause__)
        if current.__context__ is not None and not current.__suppress_context__:
            stack.append(current.__context__)


def _is_authorization_failure(cause: BaseException) -> bool:
    for item in _causes(cause):
        if isinstance(item, mcp_client.AuthorizationRequired):
            return True
        try:
            from mcp.client.auth import OAuthFlowError, OAuthRegistrationError, OAuthTokenError
        except ImportError:  # pragma: no cover - SDK always provides these
            break
        if isinstance(item, OAuthFlowError | OAuthRegistrationError | OAuthTokenError):
            return True
    return False


class _AuthorizationError(ToolExecutionError):
    pass


class _CallFailure(ToolExecutionError):
    def __init__(self, kind: str, message: str, *, cause: str | None = None):
        super().__init__(message)
        self.kind = kind
        self.safe_cause = cause


def _open_failure(cause: BaseException) -> ToolExecutionError:
    if isinstance(cause, ToolExecutionError):
        return cause
    if _is_authorization_failure(cause):
        return _AuthorizationError("The MCP connection requires authorization.")
    for item in _causes(cause):
        if isinstance(item, mcp_client.DestinationRejected):
            return ToolExecutionError("The MCP destination is not permitted.")
        if isinstance(item, TimeoutError | asyncio.TimeoutError):
            return ToolExecutionError("The MCP connection timed out.")
    if isinstance(cause, asyncio.CancelledError):
        return ToolExecutionError("The MCP connection was cancelled.")
    return ToolExecutionError("The MCP connection could not be opened.")


def _consume_future(future: asyncio.Future) -> None:
    if not future.cancelled():
        future.exception()


class _LiveConnection:
    def __init__(
        self,
        runtime: McpRuntime,
        key: tuple[str, str, str],
        spec: _ConnectionSpec,
    ) -> None:
        self.runtime = runtime
        self.key = key
        self.spec = spec
        self.record = spec.record
        self.session: Any = None
        loop = asyncio.get_running_loop()
        self.ready: asyncio.Future[None] = loop.create_future()
        self.ready.add_done_callback(_consume_future)
        self.closed = asyncio.Event()
        self.wake = asyncio.Event()
        self.stop_reason: str | None = None
        self.active = 0
        self.initialized = False
        self.lost_noted = False
        self._state_lost_pending = runtime._state_lost(self.key[0], self.key[1])
        self._last_used = runtime.clock.now()
        self._owner: asyncio.Task[None] | None = None
        self._auth_record: McpRecord | None = None
        self._auth = None
        self._storage = None
        self._saved_storage_values: dict[str, Any] | None = None

    @property
    def accepting(self) -> bool:
        if self.closed.is_set() or self.stop_reason is not None:
            return False
        if self.ready.done():
            return not self.ready.cancelled() and self.ready.exception() is None
        return True

    def start(self) -> None:
        self._owner = asyncio.create_task(self._run(), name=f"mcp-{self.key[1]}")

    def try_acquire(self) -> bool:
        if not self.accepting or self.session is None:
            return False
        self.active += 1
        self.wake.set()
        return True

    def release(self) -> None:
        self.active = max(0, self.active - 1)
        if self.active == 0:
            self._last_used = self.runtime.clock.now()
        self.wake.set()

    def take_state_loss_notice(self) -> str | None:
        if self._state_lost_pending:
            self._state_lost_pending = False
            return STATE_LOSS_NOTICE
        return None

    def refresh_policy(self, record: McpRecord) -> None:
        if record.revision < self.record.revision:
            return
        self.record = record
        if (
            record.transport["type"] == "streamable_http"
            and record.call_timeout_seconds != self.spec.record.call_timeout_seconds
        ):
            self.request_stop("timeout_policy")
        self.wake.set()

    def request_stop(self, reason: str) -> None:
        if self.stop_reason == "shutdown":
            return
        if reason == "shutdown" or self.stop_reason is None or self.stop_reason == "idle":
            self.stop_reason = reason
        if reason not in {"session", "shutdown"}:
            self.runtime._note_lost(self)
        self.wake.set()

    def _expired(self) -> bool:
        timeout = self.record.idle_timeout_seconds
        return self.runtime.clock.now() >= self._last_used + timedelta(seconds=timeout)

    def _should_stop(self) -> bool:
        if self.stop_reason == "shutdown":
            return True
        if self.stop_reason is not None:
            return self.active == 0
        if self.active == 0 and self._expired():
            self.stop_reason = "idle"
            self.runtime._note_lost(self)
            return True
        return False

    @staticmethod
    def _storage_changed(storage, saved: Mapping[str, Any] | None) -> bool:
        if storage is None:
            return False
        values = dict(storage.values)
        return saved is None or values != dict(saved)

    async def _persist_tokens(self) -> None:
        auth = self._auth
        storage = self._storage
        if auth is None or storage is None:
            return
        if not self._storage_changed(storage, self._saved_storage_values):
            return
        record = self._auth_record
        if record is None:
            return
        from aodev_server.mcp.oauth import captured_grant

        try:
            grant = captured_grant(auth, storage)
        except Exception:
            grant = dict(storage.values)
        values = dict(storage.values)
        try:
            credentials, changed = await self.runtime.service.persist_runtime_grant(record, grant)
        except (McpRecordNotFound, McpRevisionConflict, CredentialUnavailable):
            return
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            report_server_error(
                "mcp",
                "runtime_token_persist",
                kind="credential_store",
                diagnostic=f"integration={record.id}",
                error=exc,
            )
            return
        self._saved_storage_values = values
        self._auth_record = replace(record, credentials=credentials)

    async def _open(self, stack: AsyncExitStack) -> None:
        record = self.record
        secrets = dict(self.spec.secrets)
        transport = record.transport
        if transport["type"] == "streamable_http" and transport.get("auth_mode") == "oauth":
            lock = self.runtime._oauth_lock(record.id)
            await lock.acquire()
            try:
                current = await self.runtime.service.store.get_mcp_integration(record.id)
                if current.transport != transport or self.runtime.is_revoked(
                    record.id, self.spec.epoch
                ):
                    raise ToolExecutionError("The MCP connection is no longer authorized.")
                try:
                    current_secrets = await asyncio.to_thread(self.runtime.service.secrets, current)
                except CredentialUnavailable:
                    current_secrets = None
                if current_secrets is not None and _auth_available(
                    current, current_secrets, time.time()
                ):
                    record = current
                    secrets = current_secrets
                auth, storage = _build_auth(record, secrets)
                self._auth_record = record
                self._auth = auth
                self._storage = storage
                self._saved_storage_values = dict(secrets)
                session = await stack.enter_async_context(
                    mcp_client.connection(
                        record,
                        secrets,
                        auth=auth,
                        call_seconds=self.spec.record.call_timeout_seconds,
                        trusted_hosts=self.runtime.service.trusted_hosts,
                    )
                )
                self.initialized = True
                self.session = session
                self._last_used = self.runtime.clock.now()
                await self._persist_tokens()
                if not self.ready.done():
                    self.ready.set_result(None)
            finally:
                lock.release()
        else:
            session = await stack.enter_async_context(
                mcp_client.connection(
                    record,
                    secrets,
                    auth=None,
                    call_seconds=self.spec.record.call_timeout_seconds,
                    trusted_hosts=self.runtime.service.trusted_hosts,
                )
            )
            self.initialized = True
            self.session = session
            self._last_used = self.runtime.clock.now()
            if not self.ready.done():
                self.ready.set_result(None)

    async def _run(self) -> None:
        stack = AsyncExitStack()
        try:
            async with asyncio.timeout(REQUEST_SECONDS):
                await self._open(stack)
            while not self._should_stop():
                self.wake.clear()
                try:
                    await asyncio.wait_for(self.wake.wait(), timeout=_IDLE_POLL_SECONDS)
                except TimeoutError:
                    pass
        except asyncio.CancelledError as exc:
            if not self.ready.done():
                self.ready.set_exception(_OpenFailure(exc))
            if self.stop_reason is None:
                self.stop_reason = "cancelled"
        except BaseException as exc:
            if not self.ready.done():
                self.ready.set_exception(_OpenFailure(exc))
            elif self.stop_reason is None:
                self.stop_reason = "lost"
                if self.active == 0:
                    report_server_error(
                        "mcp",
                        "runtime_connection",
                        kind="connection_lost",
                        diagnostic=f"integration={self.key[1]}",
                    )
        finally:
            try:
                await self.runtime._persist_if_changed(self)
            except asyncio.CancelledError:
                pass
            try:
                async with asyncio.timeout(REQUEST_SECONDS):
                    await stack.aclose()
            except BaseException:
                pass
            self.session = None
            if not self.ready.done():
                self.ready.set_exception(
                    _OpenFailure(ToolExecutionError("The MCP connection could not be opened."))
                )
            self.runtime._connection_closed(self)


class McpRuntime:
    """Owns per-session MCP connections and maps live tools for turns."""

    def __init__(self, service: McpIntegrationService, clock) -> None:
        self.service = service
        self.clock = clock
        self._connections: dict[tuple[str, str, str], _LiveConnection] = {}
        self._live: set[_LiveConnection] = set()
        self._open_locks: dict[tuple[str, str, str], asyncio.Lock] = {}
        self._oauth_locks: dict[str, asyncio.Lock] = {}
        self._revoked_epoch: dict[str, int] = {}
        self._closed_generations: dict[tuple[str, str], int] = {}
        self._closed = False

    # -- lifecycle -------------------------------------------------------

    def _timestamp(self) -> str:
        now = self.clock.now()
        if now.tzinfo is None:
            now = now.replace(tzinfo=UTC)
        return now.astimezone(UTC).isoformat().replace("+00:00", "Z")

    def revocation_epoch(self, integration_id: str) -> int:
        return self._revoked_epoch.get(integration_id, 0)

    def is_revoked(self, integration_id: str, epoch: int) -> bool:
        return self._revoked_epoch.get(integration_id, 0) != epoch

    def revoke(self, integration_id: str) -> None:
        self._revoked_epoch[integration_id] = self._revoked_epoch.get(integration_id, 0) + 1

    def update_record(self, integration_id: str, record: McpRecord) -> None:
        for connection in self._connections.values():
            if connection.key[1] == integration_id:
                connection.refresh_policy(record)

    def _state_lost(self, session_id: str, integration_id: str) -> bool:
        return self._closed_generations.get((session_id, integration_id), 0) > 0

    def _note_lost(self, connection: _LiveConnection) -> None:
        if not connection.initialized or connection.lost_noted:
            return
        if connection.stop_reason in {"session", "shutdown"}:
            return
        connection.lost_noted = True
        key = (connection.key[0], connection.key[1])
        self._closed_generations[key] = self._closed_generations.get(key, 0) + 1

    def _connection_closed(self, connection: _LiveConnection) -> None:
        if connection.initialized and connection.stop_reason not in {"session", "shutdown"}:
            self._note_lost(connection)
        if self._connections.get(connection.key) is connection:
            self._connections.pop(connection.key, None)
        self._live.discard(connection)
        connection.closed.set()

    def _oauth_lock(self, integration_id: str) -> asyncio.Lock:
        return self._oauth_locks.setdefault(integration_id, asyncio.Lock())

    def _open_lock(self, key: tuple[str, str, str]) -> asyncio.Lock:
        return self._open_locks.setdefault(key, asyncio.Lock())

    async def _retire_connections(
        self, predicate, reason: str, timeout_seconds: float = _CLOSE_DRAIN_SECONDS
    ) -> None:
        selected = [
            connection for connection in tuple(self._live) if predicate(connection.key, connection)
        ]
        for connection in selected:
            if self._connections.get(connection.key) is connection:
                self._connections.pop(connection.key, None)
            connection.request_stop(reason)
        if not selected:
            return
        try:
            await asyncio.wait_for(
                asyncio.gather(*(connection.closed.wait() for connection in selected)),
                timeout=timeout_seconds,
            )
        except TimeoutError:
            for connection in selected:
                owner = connection._owner
                if owner is not None and not owner.done():
                    owner.cancel()
            await asyncio.gather(
                *(connection.closed.wait() for connection in selected), return_exceptions=True
            )

    async def retire_integration(self, integration_id: str) -> None:
        await self._retire_connections(
            lambda _key, connection: connection.key[1] == integration_id,
            "retire",
        )

    async def revoke_integration(self, integration_id: str) -> None:
        self.revoke(integration_id)
        await self.retire_integration(integration_id)

    async def close_session(self, session_id: str) -> None:
        await self._retire_connections(
            lambda key, _connection: key[0] == session_id,
            "session",
        )
        for key in [key for key in self._closed_generations if key[0] == session_id]:
            self._closed_generations.pop(key, None)
        for key in [key for key in self._open_locks if key[0] == session_id]:
            self._open_locks.pop(key, None)

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        connections = list(self._live)
        for connection in connections:
            connection.request_stop("shutdown")
        self._connections.clear()
        if connections:
            try:
                await asyncio.wait_for(
                    asyncio.gather(
                        *(connection.closed.wait() for connection in connections),
                        return_exceptions=True,
                    ),
                    timeout=_SHUTDOWN_DRAIN_SECONDS,
                )
            except TimeoutError:
                pass
        pending = [
            connection
            for connection in connections
            if connection._owner is not None and not connection._owner.done()
        ]
        for connection in pending:
            assert connection._owner is not None
            connection._owner.cancel()
        if pending:
            await asyncio.gather(
                *(connection._owner for connection in pending if connection._owner is not None),
                return_exceptions=True,
            )
        for connection in connections:
            owner = connection._owner
            if owner is not None and not owner.done():
                owner.cancel()
        self._connections.clear()
        self._live.clear()
        self._open_locks.clear()
        self._oauth_locks.clear()

    # -- discovery and turn contributions --------------------------------

    def _spec(
        self, session_id: str, record: McpRecord, secrets: Mapping[str, Any]
    ) -> _ConnectionSpec:
        return _ConnectionSpec(
            session_id,
            record,
            dict(secrets),
            _connection_fingerprint(record, secrets),
            self.revocation_epoch(record.id),
        )

    async def _current_record(self, spec: _ConnectionSpec) -> McpRecord:
        try:
            record = await self.service.store.get_mcp_integration(spec.record.id)
        except McpRecordNotFound:
            raise ToolExecutionError("The MCP connection is no longer authorized.") from None
        if record.transport != spec.record.transport or self.is_revoked(record.id, spec.epoch):
            raise ToolExecutionError("The MCP connection is no longer authorized.")
        return record

    async def _connection_for(self, spec: _ConnectionSpec) -> _LiveConnection:
        key = (spec.session_id, spec.record.id, spec.fingerprint)
        while True:
            async with self._open_lock(key):
                if self._closed:
                    raise ToolExecutionError("The MCP runtime is shut down.")
                record = await self._current_record(spec)
                if self._closed:
                    raise ToolExecutionError("The MCP runtime is shut down.")
                chosen = self._connections.get(key)
                if chosen is not None and chosen.accepting:
                    chosen.refresh_policy(record)
                retiring = chosen is not None and chosen.stop_reason == "timeout_policy"
                if not retiring and (chosen is None or not chosen.accepting):
                    chosen = _LiveConnection(self, key, replace(spec, record=record))
                    self._live.add(chosen)
                    self._connections[key] = chosen
                    chosen.start()
            if retiring:
                await chosen.closed.wait()
                continue
            await self._await_ready(chosen)
            if self.is_revoked(spec.record.id, spec.epoch):
                self._discard(chosen, "retire")
                raise ToolExecutionError("The MCP connection is no longer authorized.")
            if chosen.accepting:
                return chosen

    async def _await_ready(self, connection: _LiveConnection) -> None:
        try:
            await asyncio.shield(connection.ready)
        except _OpenFailure as failure:
            if self._connections.get(connection.key) is connection:
                self._connections.pop(connection.key, None)
            raise _open_failure(failure.cause) from None
        except asyncio.CancelledError:
            raise
        except Exception:
            if self._connections.get(connection.key) is connection:
                self._connections.pop(connection.key, None)
            raise ToolExecutionError("The MCP connection could not be opened.") from None

    @asynccontextmanager
    async def _lease(self, spec: _ConnectionSpec) -> AsyncIterator[_LiveConnection]:
        while True:
            connection = await self._connection_for(spec)
            if connection.try_acquire():
                if self.is_revoked(spec.record.id, spec.epoch):
                    connection.release()
                    raise ToolExecutionError("The MCP connection is no longer authorized.")
                try:
                    await self._persist_if_changed(connection)
                    yield connection
                finally:
                    try:
                        await self._persist_if_changed(connection)
                    finally:
                        connection.release()
                return

    async def _persist_if_changed(self, connection: _LiveConnection) -> None:
        try:
            async with asyncio.timeout(REQUEST_SECONDS):
                await connection._persist_tokens()
        except asyncio.CancelledError:
            raise
        except Exception:
            pass

    def _discard(self, connection: _LiveConnection, reason: str = "discard") -> None:
        if self._connections.get(connection.key) is connection:
            self._connections.pop(connection.key, None)
        connection.request_stop(reason)

    async def _save_snapshot(self, record: McpRecord, tools: tuple[dict[str, Any], ...]) -> bool:
        discovered_at = self._timestamp()

        def update(current: McpRecord) -> McpRecord:
            return replace(
                current,
                status="ready",
                diagnostic=None,
                snapshot=tools,
                snapshot_revision=current.revision,
                discovered_at=discovered_at,
            )

        try:
            await self.service.store.patch_mcp_integration(
                record.id, update, expected_revision=record.revision
            )
        except (McpRevisionConflict, McpRecordNotFound):
            return False
        return True

    async def _mark_status(self, record: McpRecord, status: str, diagnostic: str) -> None:
        def update(current: McpRecord) -> McpRecord:
            return replace(current, status=status, diagnostic=diagnostic)

        try:
            await self.service.store.patch_mcp_integration(
                record.id, update, expected_revision=record.revision
            )
        except (McpRevisionConflict, McpRecordNotFound):
            pass

    async def _record_live_snapshot(
        self,
        spec: _ConnectionSpec,
        tools: tuple[dict[str, Any], ...],
    ) -> bool:
        """Persist a live catalog change if the connection destination is unchanged."""
        record = spec.record
        try:
            current = await self.service.store.get_mcp_integration(record.id)
        except McpRecordNotFound:
            return False
        if current.transport != record.transport:
            return False
        try:
            current_secrets = await asyncio.to_thread(self.service.secrets, current)
        except CredentialUnavailable:
            return False
        if _connection_fingerprint(current, current_secrets) != spec.fingerprint:
            return False
        if current.snapshot == tools and current.status == "ready":
            return True
        return await self._save_snapshot(current, tools)

    async def contributions(
        self, session_id: str, ids: Sequence[str]
    ) -> tuple[IntegrationContribution, ...]:
        result: list[IntegrationContribution] = []
        for integration_id in ids:
            if self._closed:
                break
            try:
                contribution = await self._contribution(session_id, integration_id)
            except asyncio.CancelledError:
                raise
            except Exception:
                report_server_error(
                    "mcp",
                    "runtime_contribution",
                    kind="unavailable",
                    diagnostic=f"integration={integration_id}",
                )
                contribution = None
            if contribution is not None:
                result.append(contribution)
        return tuple(result)

    async def _contribution(
        self, session_id: str, integration_id: str
    ) -> IntegrationContribution | None:
        store = self.service.store
        try:
            record = await store.get_mcp_integration(integration_id)
        except McpRecordNotFound:
            return None
        try:
            secrets = await asyncio.to_thread(self.service.secrets, record)
        except CredentialUnavailable:
            try:
                await self._mark_status(record, "unavailable", "Credentials are unavailable.")
            except Exception:
                pass
            return None
        if not _auth_available(record, secrets, time.time()):
            if record.status != "authorization_required":
                try:
                    await self._mark_status(
                        record, "authorization_required", "Authorization required."
                    )
                except asyncio.CancelledError:
                    raise
                except Exception:
                    pass
            return None
        if record.skill_id:
            try:
                skill = await store.get_skill(record.skill_id)
            except SkillNotFound:
                skill = None
        else:
            skill = None
        if record.status == "ready" and record.snapshot_revision is not None:
            tools = record.snapshot
        else:
            if record.status in {"authorization_required", "unavailable"}:
                return None
            spec = self._spec(session_id, record, secrets)
            try:
                discovered = await self._discover_connection(spec)
                from aodev_server.mcp.service import validate_catalog_secrets

                validate_catalog_secrets(discovered, secrets)
                tools = discovered
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                if _is_authorization_failure(exc) or isinstance(exc, _AuthorizationError):
                    status, diagnostic = "authorization_required", "Authorization required."
                else:
                    status, diagnostic = "unavailable", "MCP connection or discovery failed."
                report_server_error(
                    "mcp",
                    "runtime_discovery",
                    kind=status,
                    diagnostic=f"integration={integration_id}",
                )
                try:
                    await self._mark_status(record, status, diagnostic)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    pass
                return None
            if not await self._save_snapshot(record, tools):
                return None
            fresh = await store.get_mcp_integration(integration_id)
            if fresh.revision != record.revision or fresh.status != "ready":
                return None
            tools = fresh.snapshot
            record = fresh
        spec = self._spec(session_id, record, secrets)
        entries = []
        for item in tools:
            name = item.get("name")
            if not isinstance(name, str) or not name:
                continue
            schema = item.get("input_schema")
            if not isinstance(schema, dict):
                schema = {}
            description = item.get("description")
            if not isinstance(description, str):
                description = ""
            alias = mcp_tool_alias(record.id, name)
            annotations = item.get("annotations")
            annotations = annotations if isinstance(annotations, dict) else {}
            tool_spec = ToolSpec(
                name=alias,
                description=description,
                parameters=schema,
                reusable_approval_eligible=(
                    annotations.get("readOnlyHint") is True
                    and annotations.get("destructiveHint") is not True
                    and annotations.get("openWorldHint") is not True
                ),
            )
            entries.append(
                IntegrationTool(
                    name,
                    McpTool(
                        spec=tool_spec,
                        runtime=self,
                        session_id=session_id,
                        target=spec,
                        remote_name=name,
                        captured_tool=dict(item),
                        epoch=spec.epoch,
                    ),
                )
            )
        return IntegrationContribution(record.id, tuple(entries), skill)

    async def _discover_connection(self, spec: _ConnectionSpec) -> tuple[dict[str, Any], ...]:
        async with self._lease(spec) as connection:
            try:
                return await mcp_client.discover(connection.session)
            except asyncio.CancelledError:
                self._discard(connection, "discard")
                raise
            except Exception:
                self._discard(connection, "discard")
                raise


def _string_values(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, Mapping):
        for item in value.values():
            yield from _string_values(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _string_values(item)


@dataclass(slots=True)
class McpTool:
    spec: ToolSpec
    runtime: McpRuntime
    session_id: str
    target: _ConnectionSpec = field(repr=False)
    remote_name: str
    captured_tool: Mapping[str, Any] = field(repr=False)
    epoch: int

    def _notice(self, notice: str | None, message: str) -> str:
        return f"{notice} {message}" if notice else message

    def _live_tool(self, tools: Sequence[Mapping[str, Any]]) -> Mapping[str, Any] | None:
        for item in tools:
            if item.get("name") == self.remote_name:
                return item
        return None

    async def _submit(
        self, connection: _LiveConnection, call: ToolCall, notice: str | None
    ) -> ToolResult:
        arguments = dict(call.arguments)
        call_seconds = connection.record.call_timeout_seconds
        read_timeout = timedelta(seconds=call_seconds + mcp_client.CALL_READ_HEADROOM_SECONDS)
        deadline = asyncio.timeout(call_seconds)
        try:
            async with deadline:
                result = await connection.session.call_tool(
                    self.remote_name, arguments, read_timeout_seconds=read_timeout
                )
        except asyncio.CancelledError:
            self.runtime._discard(connection)
            raise
        except Exception as exc:
            if deadline.expired():
                self.runtime._discard(connection)
                units = "second" if call_seconds == 1 else "seconds"
                cause = f"aodev deadline of {call_seconds} {units}"
                raise _CallFailure(
                    "timeout",
                    self._notice(
                        notice,
                        f"The MCP tool call reached the {cause} after submission. "
                        + _UNCERTAIN_TIMEOUT,
                    ),
                    cause=cause,
                ) from None
            if any(
                isinstance(item, McpError) and item.error.code != HTTPStatus.REQUEST_TIMEOUT
                for item in _causes(exc)
            ):
                raise _CallFailure(
                    "protocol_error",
                    self._notice(notice, "The MCP server returned a protocol error for the call."),
                ) from None
            self.runtime._discard(connection)
            raise _CallFailure(
                "connection_lost",
                self._notice(
                    notice,
                    "The MCP connection was lost after the call was submitted. "
                    + _UNCERTAIN_TIMEOUT,
                ),
            ) from None

        if getattr(result, "isError", False):
            message = "The MCP tool reported an error."
            cause = None
            if connection.record.transport.get("auth_mode") != "oauth":
                sensitive = (*_string_values(connection.spec.secrets), *_string_values(arguments))
                cause = safe_mcp_diagnostic(result, sensitive)
            if cause:
                message += f' Untrusted tool output: "{cause}".'
            if cause in (_BLENDER_BRIDGE_TIMEOUT, _BLENDER_CLI_TIMEOUT):
                message += " " + _UNCERTAIN_TIMEOUT
            raise _CallFailure("tool_error", self._notice(notice, message), cause=cause)

        content = normalize_call_result(result)
        if notice:
            content = f"{notice}\n{content}" if content else notice
        return ToolResult(call.id, content)

    async def invoke(self, call: ToolCall) -> ToolResult:
        runtime = self.runtime
        integration_id = self.target.record.id
        try:
            while True:
                async with runtime._lease(self.target) as connection:
                    if runtime.is_revoked(integration_id, self.epoch):
                        raise _CallFailure("revoked", "The MCP connection is no longer authorized.")
                    try:
                        live = await mcp_client.discover(connection.session)
                    except asyncio.CancelledError:
                        runtime._discard(connection)
                        raise
                    except Exception:
                        runtime._discard(connection)
                        raise _CallFailure(
                            "catalog_unavailable", "The MCP tool catalog could not be read."
                        ) from None
                    live_tool = self._live_tool(live)
                    await runtime._record_live_snapshot(self.target, live)
                    connection.refresh_policy(await runtime._current_record(self.target))
                    if connection.stop_reason == "timeout_policy":
                        continue
                    notice = connection.take_state_loss_notice()
                    captured_schema = self.captured_tool.get("input_schema")
                    if live_tool is None or live_tool.get("input_schema") != captured_schema:
                        raise _CallFailure(
                            "stale_tool",
                            self._notice(
                                notice,
                                "The MCP tool changed or disappeared after this turn started. "
                                "Start a new turn to use the refreshed catalog.",
                            ),
                        )
                    if not connection.accepting:
                        raise _CallFailure(
                            "connection_lost", "The MCP connection is no longer available."
                        )
                    return await self._submit(connection, call, notice)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            error = _open_failure(exc)
            diagnostic = f"connection={integration_id} tool={self.spec.name} call_id={call.id}"
            if isinstance(error, _CallFailure) and error.safe_cause:
                diagnostic += f" cause={error.safe_cause}"
            report_server_error(
                "mcp",
                "runtime_tool",
                kind=error.kind if isinstance(error, _CallFailure) else "unavailable",
                error=error,
                diagnostic=diagnostic,
            )
            if error is exc:
                raise
            raise error from None
