"""MCP configuration and protected credential bindings."""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
from dataclasses import replace
from datetime import UTC
from typing import Any
from urllib.parse import urlsplit

import httpx
from aodev_core.error_reporting import report_server_error
from aodev_core.protocols import IdGenerator
from aodev_core.runtime import SystemClock
from aodev_store.mcp import (
    DEFAULT_CALL_TIMEOUT_SECONDS,
    McpRecord,
    McpRecordNotFound,
    McpRevisionConflict,
)
from aodev_store.sqlite import SqliteSessionStore

from aodev_server.integrations import CredentialUnavailable, IntegrationCredentials
from aodev_server.integrations import IntegrationValidationError as Invalid


def origin(url: str) -> tuple[str, int]:
    try:
        parts = urlsplit(url)
        if (
            parts.scheme != "https"
            or not parts.hostname
            or parts.username is not None
            or parts.password is not None
            or parts.fragment
            or any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in url)
            or "\\" in url
            or "%" in parts.netloc
            or parts.netloc.endswith(":")
            or parts.port == 0
        ):
            raise ValueError
        return httpx.URL(url).raw_host.decode("ascii"), parts.port or 443
    except (ValueError, httpx.InvalidURL):
        raise Invalid("transport.url") from None


def destination(transport: dict[str, Any]) -> tuple[Any, ...]:
    if transport["type"] == "stdio":
        return ("stdio", transport["command"], tuple(transport["args"]))
    mode = transport["auth_mode"]
    target = transport["url"] if mode == "oauth" else origin(transport["url"])
    return ("streamable_http", target, mode, transport.get("header_name"))


def binding(record: McpRecord) -> bytes:
    return json.dumps([record.id, destination(record.transport)], separators=(",", ":")).encode()


def normalize_transport(raw: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    public = dict(raw)
    if raw["type"] == "stdio":
        additions = public.pop("environment", {})
        if additions is None or any(
            "\x00" in key or (value is not None and "\x00" in value)
            for key, value in additions.items()
        ):
            raise Invalid("transport.environment")
        if not raw["command"].strip() or any(
            "\x00" in arg for arg in (raw["command"], *raw["args"])
        ):
            raise Invalid("transport.command")
        return public, {"environment": additions} if "environment" in raw else {}
    origin(raw["url"])
    secret = public.pop("secret", None)
    mode = raw["auth_mode"]
    header = raw.get("header_name")
    if mode == "api_key":
        if (
            not header
            or not re.fullmatch(r"[A-Za-z0-9_-]+", header)
            or header.lower()
            in {
                "authorization",
                "cookie",
                "host",
                "content-length",
                "content-type",
                "content-encoding",
                "accept",
                "accept-encoding",
                "user-agent",
                "expect",
                "forwarded",
                "via",
                "keep-alive",
                "connection",
                "transfer-encoding",
                "mcp-session-id",
                "mcp-protocol-version",
                "proxy-authorization",
                "origin",
                "referer",
                "upgrade",
                "te",
                "trailer",
            }
            or header.lower().startswith(
                ("proxy-", "sec-", "mcp-", "x-forwarded-", "access-control-")
            )
        ):
            raise Invalid("transport.header_name")
    elif header is not None:
        raise Invalid("transport.header_name")
    if secret is not None and (
        mode not in {"bearer", "api_key"} or re.fullmatch(r"[!-~]+", secret) is None
    ):
        raise Invalid("transport.secret")
    public["header_name"] = header
    return public, {"secret": secret} if "secret" in raw else {}


def validate_catalog_secrets(tools: tuple[dict[str, Any], ...], secrets: dict[str, Any]) -> None:
    """Reject an advertised catalog that contains a known credential."""
    values = [
        *secrets.get("environment", {}).values(),
        secrets.get("secret"),
        secrets.get("oauth_tokens", {}).get("access_token"),
        secrets.get("oauth_tokens", {}).get("refresh_token"),
        secrets.get("oauth_client", {}).get("client_secret"),
    ]
    serialized = json.dumps(tools)
    if any(value and json.dumps(value)[1:-1] in serialized for value in values):
        raise Invalid("catalog")


class McpIntegrationService:
    def __init__(
        self,
        store: SqliteSessionStore,
        credentials: IntegrationCredentials,
        ids: IdGenerator,
        *,
        clock=None,
    ):
        self.store = store
        self.credentials = credentials
        self.ids = ids
        self.clock = clock if clock is not None else SystemClock()
        from aodev_server.mcp.oauth import OAuthFlows
        from aodev_server.mcp.runtime import McpRuntime

        self.oauth = OAuthFlows(self)
        self.runtime = McpRuntime(self, self.clock)
        self.trusted_hosts = frozenset(
            host.strip().lower()
            for host in os.environ.get("AODEV_MCP_TRUSTED_HOSTS", "").split(",")
            if host.strip()
        )
        self._probe_locks: dict[str, asyncio.Lock] = {}
        self._probes: dict[str, asyncio.Task] = {}

    def _timestamp(self) -> str:
        now = self.clock.now()
        if now.tzinfo is None:
            now = now.replace(tzinfo=UTC)
        return now.astimezone(UTC).isoformat().replace("+00:00", "Z")

    async def contributions_for_session(self, session_id: str, ids: tuple[str, ...]) -> tuple:
        return await self.runtime.contributions(session_id, ids)

    def secrets(self, record: McpRecord) -> dict[str, Any]:
        if record.credentials is None:
            return {}
        raw = self.credentials.decrypt_bound(record.credentials, binding(record), record.id)
        return json.loads(raw)

    def _edit(self, current: McpRecord | None, changes: dict[str, Any]) -> McpRecord:
        name = changes.get("name", current.name if current else None)
        idle = changes.get("idle_timeout_seconds", current.idle_timeout_seconds if current else 900)
        if not isinstance(name, str) or not name.strip():
            raise Invalid("name")
        if type(idle) is not int or not 1 <= idle <= 86400:
            raise Invalid("idle_timeout_seconds")
        call_timeout = changes.get(
            "call_timeout_seconds",
            current.call_timeout_seconds if current else DEFAULT_CALL_TIMEOUT_SECONDS,
        )
        if type(call_timeout) is not int or not 1 <= call_timeout <= 86400:
            raise Invalid("call_timeout_seconds")
        if "skill_body" in changes and "skill_id" in changes:
            raise Invalid("skill_body")
        if "transport" in changes:
            raw = changes["transport"]
            if not isinstance(raw, dict):
                raise Invalid("transport")
            transport, secret_changes = normalize_transport(raw)
        elif current is not None:
            transport, secret_changes = current.transport, {}
        else:
            raise Invalid("transport")
        identifier = current.id if current else self.ids.new_id()
        same_target = current is not None and destination(current.transport) == destination(
            transport
        )
        if same_target and not secret_changes:
            encrypted = current.credentials
        else:
            secrets = (
                self.secrets(current) if same_target and "secret" not in secret_changes else {}
            )
            if "environment" in secret_changes:
                environment = dict(secrets.get("environment", {}))
                for key, value in secret_changes["environment"].items():
                    if value is None:
                        environment.pop(key, None)
                    else:
                        environment[key] = value
                if environment:
                    secrets["environment"] = environment
                else:
                    secrets.pop("environment", None)
            if "secret" in secret_changes:
                if secret_changes["secret"] is None:
                    secrets.pop("secret", None)
                else:
                    secrets["secret"] = secret_changes["secret"]
            encrypted = None
            if secrets:
                record = McpRecord(identifier, name.strip(), transport)
                encrypted = self.credentials.encrypt_bound(
                    json.dumps(secrets),
                    binding(record),
                    create=current is None or current.credentials is None,
                )
        if current is None:
            return McpRecord(
                identifier,
                name.strip(),
                transport,
                idle_timeout_seconds=idle,
                skill_id=changes.get("skill_id"),
                credentials=encrypted,
                call_timeout_seconds=call_timeout,
            )
        changed = transport != current.transport or encrypted != current.credentials
        return replace(
            current,
            name=name.strip(),
            transport=transport,
            idle_timeout_seconds=idle,
            call_timeout_seconds=call_timeout,
            skill_id=changes.get("skill_id", current.skill_id),
            credentials=encrypted,
            revision=current.revision + 1,
            status="untested" if changed else current.status,
            diagnostic=None if changed else current.diagnostic,
        )

    async def create(self, changes: dict[str, Any]) -> dict[str, Any]:
        record = await asyncio.to_thread(self._edit, None, changes)
        return await self.view(
            await self.store.create_mcp_integration(record, body=changes.get("skill_body"))
        )

    async def patch(self, integration_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        previous: list[McpRecord] = []

        def edit(current: McpRecord) -> McpRecord:
            previous.append(current)
            return self._edit(current, changes)

        record = await self.store.patch_mcp_integration(
            integration_id,
            edit,
            edit_body="skill_body" in changes,
            body=changes.get("skill_body"),
        )
        old = previous[0] if previous else None
        if old is not None and (
            old.transport != record.transport or old.credentials != record.credentials
        ):
            await self.runtime.revoke_integration(integration_id)
        else:
            self.runtime.update_record(integration_id, record)
        await self.oauth.cancel(integration_id)
        await self._cancel_probe(integration_id)
        return await self.view(record)

    async def delete(self, integration_id: str) -> None:
        await self.store.delete_mcp_integration(integration_id)
        await self.runtime.revoke_integration(integration_id)
        await self.oauth.cancel(integration_id)
        await self._cancel_probe(integration_id)
        self._probe_locks.pop(integration_id, None)

    async def list(self) -> list[dict[str, Any]]:
        return [await self.view(record) for record in await self.store.list_mcp_integrations()]

    async def get(self, integration_id: str) -> dict[str, Any]:
        return await self.view(await self.store.get_mcp_integration(integration_id))

    async def view(self, record: McpRecord) -> dict[str, Any]:
        transport = dict(record.transport)
        status = record.status
        try:
            secrets = await asyncio.to_thread(self.secrets, record)
        except CredentialUnavailable:
            secrets = {}
            status = "unavailable"
        if transport["type"] == "stdio":
            transport["environment_names"] = sorted(secrets.get("environment", {}))
        else:
            mode = transport["auth_mode"]
            transport["has_secret"] = "secret" in secrets
            transport["authorization_status"] = (
                (
                    "expired"
                    if secrets.get("oauth_expires_at") is not None
                    and secrets["oauth_expires_at"] <= time.time()
                    else "authorized"
                    if secrets.get("oauth_tokens")
                    else "unauthorized"
                )
                if mode == "oauth"
                else "not_required"
            )
        skill = await self.store.get_skill(record.skill_id) if record.skill_id else None
        return {
            "id": record.id,
            "name": record.name,
            "transport": transport,
            "idle_timeout_seconds": record.idle_timeout_seconds,
            "call_timeout_seconds": record.call_timeout_seconds,
            "skill_id": record.skill_id,
            "skill_body": skill.body if skill else None,
            "revision": record.revision,
            "status": status,
            "diagnostic": record.diagnostic,
            "discovered_at": record.discovered_at,
        }

    async def tools(self, integration_id: str) -> dict[str, Any]:
        record = await self.store.get_mcp_integration(integration_id)
        return {
            "revision": record.snapshot_revision,
            "discovered_at": record.discovered_at,
            "items": list(record.snapshot),
        }

    async def probe(self, integration_id: str) -> dict[str, Any]:
        lock = self._probe_locks.setdefault(integration_id, asyncio.Lock())
        async with lock:
            task = asyncio.create_task(self._probe(integration_id))
            self._probes[integration_id] = task
            try:
                return await task
            except asyncio.CancelledError:
                if asyncio.current_task().cancelling():
                    raise
                raise McpRevisionConflict(integration_id) from None
            finally:
                if self._probes.get(integration_id) is task:
                    self._probes.pop(integration_id, None)

    async def _cancel_probe(self, integration_id: str) -> None:
        task = self._probes.get(integration_id)
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def _probe(self, integration_id: str) -> dict[str, Any]:
        from aodev_server.mcp.client import AuthorizationRequired, connection, discover
        from aodev_server.mcp.oauth import BufferedOAuthStorage, auth_provider, captured_grant

        record = await self.store.get_mcp_integration(integration_id)
        grant = None
        auth = None
        try:
            secrets = await asyncio.to_thread(self.secrets, record)
            if record.transport.get("auth_mode") == "oauth":
                tokens = secrets.get("oauth_tokens")
                expires = secrets.get("oauth_expires_at")
                if not tokens or (
                    expires is not None
                    and expires <= time.time()
                    and not tokens.get("refresh_token")
                ):
                    raise AuthorizationRequired()
                storage = BufferedOAuthStorage(secrets)
                auth = auth_provider(record, storage, secrets["oauth_callback"])
            async with connection(
                record, secrets, auth=auth, trusted_hosts=self.trusted_hosts
            ) as session:
                tools = await discover(session)
            if auth is not None:
                grant = captured_grant(auth, storage)
            validate_catalog_secrets(tools, grant if grant is not None else secrets)
        except AuthorizationRequired:
            status, diagnostic = "authorization_required", "Authorization required."
        except Exception:
            if auth is not None and not auth.context.is_token_valid():
                status, diagnostic = "authorization_required", "Authorization required."
            else:
                status, diagnostic = "unavailable", "MCP connection or discovery failed."
        else:
            if grant is not None:
                return await self.view(await self.publish_grant(record, grant, tools))
            updated = await self.store.patch_mcp_integration(
                integration_id,
                lambda current: replace(
                    current,
                    status="ready",
                    diagnostic=None,
                    snapshot=tools,
                    snapshot_revision=current.revision,
                    discovered_at=self._timestamp(),
                ),
                expected_revision=record.revision,
            )
            return await self.view(updated)
        report_server_error("mcp", "probe", kind=status, diagnostic=f"integration={integration_id}")
        updated = await self.store.patch_mcp_integration(
            integration_id,
            lambda current: replace(current, status=status, diagnostic=diagnostic),
            expected_revision=record.revision,
        )
        return await self.view(updated)

    async def publish_grant(
        self, record: McpRecord, grant: dict[str, Any], tools: tuple[dict[str, Any], ...]
    ) -> McpRecord:
        validate_catalog_secrets(tools, grant)

        def update(current: McpRecord) -> McpRecord:
            previous = self.secrets(current)
            changed = grant != previous
            credentials = (
                self.credentials.encrypt_bound(
                    json.dumps(grant), binding(current), create=current.credentials is None
                )
                if changed
                else current.credentials
            )
            revision = current.revision + int(changed)
            return replace(
                current,
                credentials=credentials,
                revision=revision,
                status="ready",
                diagnostic=None,
                snapshot=tools,
                snapshot_revision=revision,
                discovered_at=self._timestamp(),
            )

        return await self.store.patch_mcp_integration(
            record.id, update, expected_revision=record.revision
        )

    async def disconnect(self, integration_id: str) -> dict[str, Any]:
        await self.oauth.cancel(integration_id)

        def update(current: McpRecord) -> McpRecord:
            if current.transport.get("auth_mode") != "oauth":
                raise Invalid("transport.auth_mode")
            return replace(
                current,
                credentials=None,
                revision=current.revision + 1,
                status="authorization_required",
                diagnostic=None,
            )

        record = await self.store.patch_mcp_integration(integration_id, update)
        await self.runtime.revoke_integration(integration_id)
        await self._cancel_probe(integration_id)
        return await self.view(record)

    async def persist_runtime_grant(
        self, record: McpRecord, grant: dict[str, Any]
    ) -> tuple[bytes | None, bool]:
        """Persist tokens refreshed during an active session without bumping revision."""
        if (
            record.transport.get("type") != "streamable_http"
            or record.transport.get("auth_mode") != "oauth"
        ):
            return record.credentials, False
        try:
            current = await self.store.get_mcp_integration(record.id)
        except McpRecordNotFound:
            raise
        if current.transport != record.transport:
            raise McpRevisionConflict(record.id)
        if current.credentials != record.credentials:
            return current.credentials, False
        previous = await asyncio.to_thread(self.secrets, current)
        if previous == grant:
            return current.credentials, False
        validate_catalog_secrets(current.snapshot, grant)
        encrypted = await asyncio.to_thread(
            self.credentials.encrypt_bound,
            json.dumps(grant),
            binding(current),
            create=current.credentials is None,
        )

        def update(latest: McpRecord) -> McpRecord:
            if latest.transport != current.transport or latest.credentials != current.credentials:
                raise McpRevisionConflict(record.id)
            return replace(latest, credentials=encrypted)

        updated = await self.store.patch_mcp_integration(
            record.id, update, expected_revision=current.revision
        )
        return updated.credentials, True

    async def close(self) -> None:
        try:
            await self.runtime.close()
            for integration_id in tuple(self._probes):
                await self._cancel_probe(integration_id)
        finally:
            await self.oauth.close()
