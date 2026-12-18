"""Operator browser authorization using the SDK's OAuth client provider."""

from __future__ import annotations

import asyncio
import hmac
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qs, urlsplit

from aodev_store.mcp import McpRecord
from mcp.client.auth import OAuthClientProvider
from mcp.shared.auth import (
    OAuthClientInformationFull,
    OAuthClientMetadata,
    OAuthMetadata,
    OAuthToken,
    ProtectedResourceMetadata,
)

from aodev_server.mcp.client import AuthorizationRequired, connection, discover
from aodev_server.mcp.service import origin

FLOW_SECONDS = 300


class InvalidOAuthState(ValueError):
    pass


class OAuthDenied(RuntimeError):
    pass


class BufferedOAuthStorage:
    """Keep pending registration and token changes out of durable state until success."""

    def __init__(self, saved: dict[str, Any]):
        self.values = dict(saved)

    async def get_tokens(self) -> OAuthToken | None:
        tokens = self.values.get("oauth_tokens")
        return OAuthToken.model_validate(tokens) if tokens else None

    async def set_tokens(self, tokens: OAuthToken) -> None:
        old = self.values.get("oauth_tokens", {})
        if tokens.refresh_token is None and old.get("refresh_token"):
            tokens = tokens.model_copy(update={"refresh_token": old["refresh_token"]})
        self.values["oauth_tokens"] = tokens.model_dump(mode="json")
        self.values["oauth_expires_at"] = (
            time.time() + tokens.expires_in if tokens.expires_in is not None else None
        )

    async def get_client_info(self) -> OAuthClientInformationFull | None:
        client = self.values.get("oauth_client")
        return OAuthClientInformationFull.model_validate(client) if client else None

    async def set_client_info(self, client_info: OAuthClientInformationFull) -> None:
        self.values["oauth_client"] = client_info.model_dump(mode="json")


def auth_provider(record, storage, callback_url, redirect=None, callback=None):
    provider = OAuthClientProvider(
        record.transport["url"],
        OAuthClientMetadata(
            redirect_uris=[callback_url], token_endpoint_auth_method="none", client_name="aodev"
        ),
        storage,
        redirect_handler=redirect,
        callback_handler=callback,
        timeout=FLOW_SECONDS,
    )
    saved = storage.values
    if saved.get("oauth_metadata"):
        provider.context.oauth_metadata = OAuthMetadata.model_validate(saved["oauth_metadata"])
    if saved.get("oauth_resource"):
        provider.context.protected_resource_metadata = ProtectedResourceMetadata.model_validate(
            saved["oauth_resource"]
        )
    provider.context.auth_server_url = saved.get("oauth_issuer")
    provider.context.token_expiry_time = saved.get("oauth_expires_at")
    return provider


def captured_grant(provider: OAuthClientProvider, storage: BufferedOAuthStorage) -> dict[str, Any]:
    result = dict(storage.values)
    context = provider.context
    if context.oauth_metadata:
        result["oauth_metadata"] = context.oauth_metadata.model_dump(mode="json")
    if context.protected_resource_metadata:
        result["oauth_resource"] = context.protected_resource_metadata.model_dump(mode="json")
    if context.auth_server_url:
        result["oauth_issuer"] = context.auth_server_url
    return result


@dataclass(slots=True)
class PendingFlow:
    connection_id: str
    revision: int
    operator: str
    callback_url: str
    expires_at: float
    redirect: asyncio.Future[str]
    callback: asyncio.Future[tuple[str, str]]
    task: asyncio.Task | None = None
    state: str | None = None


class OAuthFlows:
    def __init__(self, service):
        self.service = service
        self.pending: dict[str, PendingFlow] = {}
        self._transition_lock = asyncio.Lock()

    async def begin(self, record: McpRecord, operator: str, callback_url: str) -> dict[str, str]:
        if record.transport.get("auth_mode") != "oauth":
            raise InvalidOAuthState()
        async with self._transition_lock:
            await self._cancel(record.id)
            loop = asyncio.get_running_loop()
            flow = PendingFlow(
                record.id,
                record.revision,
                operator,
                callback_url,
                loop.time() + FLOW_SECONDS,
                loop.create_future(),
                loop.create_future(),
            )
            self.pending[record.id] = flow
            flow.task = asyncio.create_task(self._run(record, flow))
            flow.task.add_done_callback(
                lambda task: task.exception() if not task.cancelled() else None
            )
        try:
            url = await asyncio.wait_for(asyncio.shield(flow.redirect), 30)
        except asyncio.CancelledError:
            await self.cancel(record.id, expected=flow)
            if asyncio.current_task().cancelling():
                raise
            raise InvalidOAuthState() from None
        except BaseException:
            await self.cancel(record.id, expected=flow)
            raise
        return {
            "authorization_url": url,
            "expires_at": datetime.fromtimestamp(time.time() + FLOW_SECONDS, UTC)
            .isoformat()
            .replace("+00:00", "Z"),
        }

    async def _run(self, record: McpRecord, flow: PendingFlow) -> None:
        async def redirect(url: str):
            origin(url)
            from aodev_server.mcp.client import validate_destination

            await validate_destination(url, self.service.trusted_hosts)
            state = parse_qs(urlsplit(url).query).get("state", [])
            if len(state) != 1 or not state[0]:
                raise InvalidOAuthState()
            flow.state = state[0]
            if not flow.redirect.done():
                flow.redirect.set_result(url)

        async def callback():
            return await flow.callback

        storage = BufferedOAuthStorage({})
        provider = auth_provider(record, storage, flow.callback_url, redirect, callback)
        try:
            async with asyncio.timeout(FLOW_SECONDS):
                async with connection(
                    record,
                    {},
                    auth=provider,
                    trusted_hosts=self.service.trusted_hosts,
                    request_seconds=FLOW_SECONDS,
                ) as session:
                    tools = await discover(session)
                grant = captured_grant(provider, storage)
                if not grant.get("oauth_tokens"):
                    raise AuthorizationRequired()
                grant["oauth_callback"] = flow.callback_url
                await self.service.publish_grant(record, grant, tools)
        except asyncio.CancelledError:
            raise
        except Exception:
            if not flow.redirect.done():
                flow.redirect.set_exception(AuthorizationRequired())
            else:
                raise AuthorizationRequired() from None
        finally:
            if self.pending.get(record.id) is flow:
                self.pending.pop(record.id, None)

    async def finish(
        self,
        integration_id: str,
        callback_url: str,
        state: str,
        code: str | None,
        error: str | None,
    ):
        flow = self.pending.get(integration_id)
        if (
            flow is None
            or flow.state is None
            or flow.callback.done()
            or flow.callback_url != callback_url
            or asyncio.get_running_loop().time() > flow.expires_at
            or not hmac.compare_digest(flow.state.encode(), state.encode())
            or bool(code) == bool(error)
        ):
            raise InvalidOAuthState()
        current = await self.service.store.get_mcp_integration(integration_id)
        if (
            current.revision != flow.revision
            or flow.callback.done()
            or self.pending.get(integration_id) is not flow
        ):
            raise InvalidOAuthState()
        flow.state = None
        if error:
            await self.cancel(integration_id, expected=flow)
            raise OAuthDenied()
        flow.callback.set_result((code, state))
        assert flow.task is not None
        await flow.task

    async def cancel(self, integration_id: str, *, expected: PendingFlow | None = None) -> None:
        async with self._transition_lock:
            if expected is None or self.pending.get(integration_id) is expected:
                await self._cancel(integration_id)

    async def _cancel(self, integration_id: str) -> None:
        flow = self.pending.pop(integration_id, None)
        if flow is not None and flow.task is not None:
            if not flow.redirect.done():
                flow.redirect.cancel()
            flow.task.cancel()
            await asyncio.gather(flow.task, return_exceptions=True)

    async def close(self) -> None:
        for integration_id in tuple(self.pending):
            await self.cancel(integration_id)
