"""Server-side catalog, credentials, and contributions for external integrations."""

from __future__ import annotations

import asyncio
import os
import re
import stat
import tempfile
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal, Protocol
from urllib.parse import urlsplit

import httpx
from aodev_core.domain import Skill
from aodev_core.error_reporting import report_server_error
from aodev_core.integrations import IntegrationContribution, IntegrationSettings, IntegrationTool
from aodev_store.sqlite import SqliteSessionStore
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_KEY_LENGTH = 32
_NONCE_LENGTH = 12
_AUTH_TAG_LENGTH = 16


class IntegrationNotFound(LookupError):
    pass


class IntegrationValidationError(ValueError):
    def __init__(self, field: str) -> None:
        super().__init__(f"Invalid integration {field}.")
        self.field = field


class CredentialUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Integration credential storage is unavailable.")


class IntegrationStore(Protocol):
    async def get_integrations(
        self, ids: tuple[str, ...], *, include_skills: bool = False
    ) -> dict[str, tuple[IntegrationSettings, Skill | None]]: ...

    async def patch_integration(
        self,
        integration_id: str,
        update: Callable[[IntegrationSettings | None], IntegrationSettings],
    ) -> IntegrationSettings: ...

    async def patch_integration_body(
        self,
        integration_id: str,
        update: Callable[[IntegrationSettings | None], IntegrationSettings],
        body: str | None,
        skill_name: str,
    ) -> tuple[IntegrationSettings, Skill | None]: ...


@dataclass(frozen=True, slots=True)
class IntegrationDefinition:
    id: str
    name: str
    default_endpoint: str
    tools: Callable[[str, str], tuple[IntegrationTool, ...]]


@dataclass(frozen=True, slots=True)
class IntegrationView:
    id: str
    name: str
    endpoint: str
    skill_id: str | None
    skill_body: str | None
    has_api_key: bool
    status: Literal["needs_api_key", "ready", "credential_unavailable"]


class IntegrationMetadata(Protocol):
    """Provider-neutral metadata for a configured connection."""

    @property
    def id(self) -> str: ...

    @property
    def name(self) -> str: ...

    @property
    def skill_id(self) -> str | None: ...

    @property
    def status(self) -> str: ...


class IntegrationProvider(Protocol):
    """Server-side catalog and captured contributions, independent of transport."""

    @property
    def ids(self) -> tuple[str, ...]: ...

    async def list(self) -> Sequence[IntegrationMetadata]: ...

    async def get(self, integration_id: str) -> IntegrationMetadata: ...

    async def contributions(self, ids: tuple[str, ...]) -> tuple[IntegrationContribution, ...]: ...


class SessionContributions(Protocol):
    async def contributions_for_session(
        self, session_id: str, ids: tuple[str, ...]
    ) -> tuple[IntegrationContribution, ...]: ...


class CombinedIntegrationProvider:
    """Resolve native and MCP selections in one turn, preserving selection order."""

    supports_sessions = True

    def __init__(self, native: IntegrationProvider, mcp: SessionContributions) -> None:
        self._native = native
        self._mcp = mcp

    @property
    def ids(self) -> tuple[str, ...]:
        return self._native.ids

    async def list(self) -> Sequence[IntegrationMetadata]:
        return await self._native.list()

    async def get(self, integration_id: str) -> IntegrationMetadata:
        return await self._native.get(integration_id)

    async def contributions(
        self, ids: tuple[str, ...], *, session_id: str | None = None
    ) -> tuple[IntegrationContribution, ...]:
        unique = tuple(dict.fromkeys(ids))
        native_ids = set(self._native.ids)
        native_order = tuple(item for item in unique if item in native_ids)
        other_order = tuple(item for item in unique if item not in native_ids)
        by_id: dict[str, IntegrationContribution] = {}
        if native_order:
            for contribution in await self._native.contributions(native_order):
                by_id[contribution.id] = contribution
        if session_id is not None and other_order:
            for contribution in await self._mcp.contributions_for_session(session_id, other_order):
                by_id[contribution.id] = contribution
        return tuple(by_id[item] for item in unique if item in by_id)


def _origin(endpoint: str) -> tuple[str, int]:
    try:
        url = urlsplit(endpoint)
        if (
            len(endpoint) > 2048
            or any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in endpoint)
            or url.scheme != "https"
            or not url.hostname
            or any(char in endpoint for char in "?#\\")
            or any(char in url.netloc for char in "@%")
            or url.netloc.endswith(":")
            or url.port == 0
        ):
            raise ValueError
        host = httpx.URL(endpoint).raw_host.decode("ascii")
        if re.fullmatch(r"[a-zA-Z0-9.:-]+", host) is None:
            raise ValueError
        return host.lower(), url.port or 443
    except (ValueError, httpx.InvalidURL):
        raise IntegrationValidationError("endpoint") from None


class IntegrationCredentials:
    """Authenticated encryption with a private key file, or an in-memory key for conformance."""

    def __init__(self, key_file: Path | None) -> None:
        self._key_file = key_file
        self._memory_key = AESGCM.generate_key(bit_length=256) if key_file is None else None

    @staticmethod
    def _read_key(path: Path) -> bytes:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_uid != os.geteuid()
                or info.st_mode & 0o077
                or info.st_size != _KEY_LENGTH
            ):
                raise CredentialUnavailable()
            key = stream.read(_KEY_LENGTH + 1)
        if len(key) != _KEY_LENGTH:
            raise CredentialUnavailable()
        return key

    def _key(self, *, create: bool) -> bytes:
        if self._key_file is None:
            assert self._memory_key is not None
            return self._memory_key
        path = self._key_file
        try:
            try:
                return self._read_key(path)
            except FileNotFoundError:
                if not create:
                    raise CredentialUnavailable() from None
            with tempfile.NamedTemporaryFile(dir=path.parent) as staged:
                staged.write(AESGCM.generate_key(bit_length=256))
                staged.flush()
                os.fsync(staged.fileno())
                try:
                    os.link(staged.name, path)
                except FileExistsError:
                    pass
            return self._read_key(path)
        except OSError as exc:
            report_server_error("integrations", "key_file", error=exc)
            raise CredentialUnavailable() from None

    @staticmethod
    def _associated_data(integration_id: str, endpoint: str) -> bytes:
        hostname, port = _origin(endpoint)
        return f"{integration_id}\x00{hostname}\x00{port}".encode()

    def encrypt(self, integration_id: str, endpoint: str, key: str, *, create: bool) -> bytes:
        return self.encrypt_bound(
            key, self._associated_data(integration_id, endpoint), create=create
        )

    def encrypt_bound(self, value: str, binding: bytes, *, create: bool) -> bytes:
        nonce = os.urandom(_NONCE_LENGTH)
        cipher = AESGCM(self._key(create=create))
        return nonce + cipher.encrypt(nonce, value.encode(), binding)

    def decrypt(self, integration_id: str, settings: IntegrationSettings) -> str:
        return self.decrypt_bound(
            settings.credential,
            self._associated_data(integration_id, settings.endpoint),
            integration_id,
        )

    def decrypt_bound(self, data: bytes | None, binding: bytes, integration_id: str) -> str:
        if data is None or len(data) <= _NONCE_LENGTH + _AUTH_TAG_LENGTH:
            report_server_error(
                "integrations",
                "credential_decrypt",
                kind="credential_unavailable",
                diagnostic=f"integration={integration_id}",
            )
            raise CredentialUnavailable()
        try:
            cipher = AESGCM(self._key(create=False))
            return cipher.decrypt(
                data[:_NONCE_LENGTH],
                data[_NONCE_LENGTH:],
                binding,
            ).decode()
        except (InvalidTag, UnicodeError):
            report_server_error(
                "integrations",
                "credential_decrypt",
                kind="credential_unavailable",
                diagnostic=f"integration={integration_id}",
            )
            raise CredentialUnavailable() from None


class IntegrationService:
    """Native provider wrapping static factories and encrypted credential settings."""

    def __init__(
        self,
        definitions: Iterable[IntegrationDefinition],
        store: IntegrationStore,
        credentials: IntegrationCredentials,
    ) -> None:
        self._definitions = {definition.id: definition for definition in definitions}
        for definition in self._definitions.values():
            _origin(definition.default_endpoint)
        self._store = store
        self._credentials = credentials

    @property
    def ids(self) -> tuple[str, ...]:
        return tuple(self._definitions)

    def _definition(self, integration_id: str) -> IntegrationDefinition:
        try:
            return self._definitions[integration_id]
        except KeyError:
            raise IntegrationNotFound(integration_id) from None

    def _view(
        self, definition: IntegrationDefinition, settings: IntegrationSettings
    ) -> IntegrationView:
        status: Literal["needs_api_key", "ready", "credential_unavailable"] = "needs_api_key"
        if settings.credential is not None:
            try:
                self._credentials.decrypt(definition.id, settings)
                status = "ready"
            except CredentialUnavailable:
                status = "credential_unavailable"
        return IntegrationView(
            definition.id,
            definition.name,
            settings.endpoint,
            settings.skill_id,
            None,
            settings.credential is not None,
            status,
        )

    async def list(self) -> list[IntegrationView]:
        settings = await self._store.get_integrations(self.ids, include_skills=True)
        return await asyncio.to_thread(
            lambda: [
                replace(
                    self._view(
                        entry,
                        settings.get(entry.id, (IntegrationSettings(entry.default_endpoint), None))[
                            0
                        ],
                    ),
                    skill_body=(
                        settings.get(entry.id, (None, None))[1].body
                        if settings.get(entry.id, (None, None))[1]
                        else None
                    ),
                )
                for entry in self._definitions.values()
            ]
        )

    async def get(self, integration_id: str) -> IntegrationView:
        definition = self._definition(integration_id)
        saved = await self._store.get_integrations((integration_id,), include_skills=True)
        settings = saved.get(
            integration_id, (IntegrationSettings(definition.default_endpoint), None)
        )[0]
        view = await asyncio.to_thread(self._view, definition, settings)
        skill = saved.get(integration_id, (settings, None))[1]
        return replace(view, skill_body=skill.body if skill else None)

    async def patch(
        self, integration_id: str, changes: Mapping[str, str | None]
    ) -> IntegrationView:
        definition = self._definition(integration_id)
        endpoint = changes.get("endpoint")
        if "endpoint" in changes and endpoint is None:
            raise IntegrationValidationError("endpoint")
        origin = _origin(endpoint) if endpoint is not None else None
        key = changes.get("api_key")
        if "skill_body" in changes and "skill_id" in changes:
            raise IntegrationValidationError("skill_body")
        body = changes.get("skill_body")
        if body is not None and len(body) > 1_048_576:
            raise IntegrationValidationError("skill_body")
        if key is not None and (len(key) > 4096 or re.fullmatch(r"[!-~]+", key) is None):
            raise IntegrationValidationError("api_key")

        def update(current: IntegrationSettings | None) -> IntegrationSettings:
            current = current or IntegrationSettings(definition.default_endpoint)
            target = current.endpoint if endpoint is None else endpoint
            credential = current.credential
            if key is not None:
                credential = self._credentials.encrypt(
                    integration_id, target, key, create=current.credential is None
                )
            elif "api_key" in changes or (
                origin is not None and origin != _origin(current.endpoint)
            ):
                credential = None
            return replace(
                current,
                endpoint=target,
                skill_id=changes.get("skill_id", current.skill_id),
                credential=credential,
            )

        if "skill_body" in changes:
            settings, skill = await self._store.patch_integration_body(
                integration_id, update, body, f"{definition.name} Instructions"
            )
            view = await asyncio.to_thread(self._view, definition, settings)
            return replace(view, skill_body=skill.body if skill else None)
        settings = await self._store.patch_integration(integration_id, update)
        return await self.get(integration_id)

    async def contributions(self, ids: tuple[str, ...]) -> tuple[IntegrationContribution, ...]:
        known = tuple(item for item in ids if item in self._definitions)
        if not known:
            return ()
        captured = await self._store.get_integrations(known, include_skills=True)

        def build() -> tuple[IntegrationContribution, ...]:
            result = []
            for integration_id in known:
                entry = captured.get(integration_id)
                if entry is None or entry[0].credential is None:
                    continue
                settings, skill = entry
                try:
                    key = self._credentials.decrypt(integration_id, settings)
                except CredentialUnavailable:
                    continue
                tools = self._definitions[integration_id].tools(settings.endpoint, key)
                result.append(IntegrationContribution(integration_id, tools, skill))
            return tuple(result)

        return await asyncio.to_thread(build)


def _exa_tools(endpoint: str, api_key: str) -> tuple[IntegrationTool, ...]:
    from aodev_server.exa import ExaContentsTool, ExaSearchTool

    return (
        IntegrationTool("search", ExaSearchTool(endpoint, api_key)),
        IntegrationTool("contents", ExaContentsTool(endpoint, api_key)),
    )


def _tavily_tools(endpoint: str, api_key: str) -> tuple[IntegrationTool, ...]:
    from aodev_server.tavily import TavilyExtractTool, TavilyResearchTool, TavilySearchTool

    return (
        IntegrationTool("search", TavilySearchTool(endpoint, api_key)),
        IntegrationTool("extract", TavilyExtractTool(endpoint, api_key)),
        IntegrationTool("research", TavilyResearchTool(endpoint, api_key)),
    )


def _linear_tools(endpoint: str, api_key: str) -> tuple[IntegrationTool, ...]:
    from aodev_server.linear import (
        LinearAddCommentTool,
        LinearCreateIssueTool,
        LinearGetIssueTool,
        LinearListIssuesTool,
        LinearListProjectsTool,
        LinearListTeamsTool,
        LinearListUsersTool,
        LinearUpdateIssueTool,
    )

    return (
        IntegrationTool("list_teams", LinearListTeamsTool(endpoint, api_key)),
        IntegrationTool("list_users", LinearListUsersTool(endpoint, api_key)),
        IntegrationTool("list_issues", LinearListIssuesTool(endpoint, api_key)),
        IntegrationTool("get_issue", LinearGetIssueTool(endpoint, api_key)),
        IntegrationTool("list_projects", LinearListProjectsTool(endpoint, api_key)),
        IntegrationTool("create_issue", LinearCreateIssueTool(endpoint, api_key)),
        IntegrationTool("update_issue", LinearUpdateIssueTool(endpoint, api_key)),
        IntegrationTool("add_comment", LinearAddCommentTool(endpoint, api_key)),
    )


BUILTIN_INTEGRATIONS: tuple[IntegrationDefinition, ...] = (
    IntegrationDefinition("exa", "Exa", "https://api.exa.ai", _exa_tools),
    IntegrationDefinition("tavily", "Tavily", "https://api.tavily.com", _tavily_tools),
    IntegrationDefinition("linear", "Linear", "https://api.linear.app", _linear_tools),
)


def configured_integrations(store: object) -> IntegrationService | None:
    if not BUILTIN_INTEGRATIONS or not isinstance(store, SqliteSessionStore):
        return None
    path = store.db_path
    credentials = IntegrationCredentials(path.with_name(path.name + ".integration-key"))
    return IntegrationService(BUILTIN_INTEGRATIONS, store, credentials)
