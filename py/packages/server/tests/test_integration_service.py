import os
import sqlite3
import stat
from dataclasses import asdict, replace
from pathlib import Path

import pytest
from aodev_core.domain import Skill, ToolCall, ToolResult, ToolSpec
from aodev_core.errors import SkillNotFound
from aodev_core.integrations import IntegrationTool
from aodev_server.integrations import (
    CredentialUnavailable,
    IntegrationCredentials,
    IntegrationDefinition,
    IntegrationService,
    IntegrationValidationError,
)
from aodev_store.sqlite import SqliteSessionStore
from loguru import logger

pytestmark = pytest.mark.asyncio


class _Tool:
    spec = ToolSpec(name="integration_echo")

    def __init__(self, endpoint: str, api_key: str) -> None:
        self._endpoint = endpoint
        self._key_is_replacement = api_key == "replacement-key"

    async def invoke(self, call: ToolCall) -> ToolResult:
        return ToolResult(call.id, f"{self._endpoint} replacement={self._key_is_replacement}")


def _build(path: Path) -> tuple[SqliteSessionStore, IntegrationService, Path]:
    store = SqliteSessionStore(path)
    private_key = path.with_name(path.name + ".integration-key")
    service = IntegrationService(
        (
            IntegrationDefinition(
                "echo",
                "Echo",
                "https://example.invalid",
                lambda endpoint, key: (IntegrationTool("echo", _Tool(endpoint, key)),),
            ),
        ),
        store,
        IntegrationCredentials(private_key),
    )
    return store, service, private_key


async def test_settings_and_credentials(tmp_path):
    database = tmp_path / "session.db"
    store, service, private_key = _build(database)
    skil = await store.create_skill(Skill("skill", "Skill", "Description", "Body"))
    entries = []
    handler = logger.add(lambda message: entries.append(str(message)), level="DEBUG")
    try:
        assert (await service.list())[0].status == "needs_api_key"
        assert not private_key.exists()
        saved = await service.patch("echo", {"api_key": "first-key", "skill_id": skil.id})
        assert saved.has_api_key and saved.status == "ready"
        assert stat.S_IMODE(private_key.stat().st_mode) == 0o600
        first_capture = (await service.contributions(("echo",)))[0]
        assert first_capture.skill == skil

        with pytest.raises(IntegrationValidationError, match="endpoint"):
            await service.patch("echo", {"endpoint": "https://user:secret@example.invalid"})
        with pytest.raises(SkillNotFound):
            await service.patch("echo", {"skill_id": "missing", "api_key": "bad-patch-key"})

        await service.patch("echo", {"api_key": "replacement-key"})
        same_origin = await service.patch("echo", {"endpoint": "https://EXAMPLE.invalid:443/v2"})
        assert same_origin.status == "ready"
        await store.aclose()
        reopened_store, reopened, _ = _build(database)
        assert await reopened.get("echo") == same_origin
        current = (await reopened.contributions(("echo",)))[0]
        call = ToolCall("call", "integration_echo", {})
        assert (await current.tools[0].tool.invoke(call)).content.endswith("replacement=True")
        assert (await first_capture.tools[0].tool.invoke(call)).content.endswith(
            "replacement=False"
        )

        with sqlite3.connect(database) as conn:
            (ciphertext,) = conn.execute("SELECT credential FROM integration_settings").fetchone()
        assert isinstance(ciphertext, bytes)
        assert b"replacement-key" not in ciphertext
        assert "replacement-key" not in repr(asdict((await reopened.list())[0]))

        cleared = await reopened.patch("echo", {"endpoint": "https://other.invalid"})
        assert cleared.status == "needs_api_key"
        assert cleared.skill_id == skil.id
        assert await reopened.contributions(("echo",)) == ()
        explicit = await reopened.patch("echo", {"api_key": "replacement-key"})
        assert explicit.status == "ready"
        assert (await reopened.patch("echo", {"api_key": None})).has_api_key is False
        await reopened_store.aclose()
    finally:
        logger.remove(handler)
    for secret in ("first-key", "bad-patch-key", "replacement-key"):
        assert secret not in "".join(entries)


async def test_inline_skill_create_edit_detach_and_atomic_rollback(tmp_path):
    database = tmp_path / "session.db"
    store, service, _ = _build(database)
    first = await service.patch("echo", {"skill_body": "First body"})
    skill_id = first.skill_id
    assert skill_id and first.skill_body == "First body"

    edited = await service.patch("echo", {"skill_body": "Updated body"})
    assert edited.skill_id == skill_id and edited.skill_body == "Updated body"
    assert (await store.get_skill(skill_id)).body == "Updated body"
    await store.patch_skill(skill_id, lambda current: replace(current, body="Edited in Skills"))
    assert (await service.get("echo")).skill_body == "Edited in Skills"
    edited = await service.get("echo")
    with pytest.raises(IntegrationValidationError, match="endpoint"):
        await service.patch("echo", {"endpoint": "http://bad.invalid", "skill_body": "Bad"})
    assert await service.get("echo") == edited

    await store.aclose()
    reopened_store, reopened, _ = _build(database)
    assert await reopened.get("echo") == edited
    detached = await reopened.patch("echo", {"skill_body": "  "})
    assert detached.skill_id is None and detached.skill_body is None
    assert (await reopened_store.get_skill(skill_id)).body == "Edited in Skills"
    await reopened_store.delete_skill(skill_id)
    await reopened_store.aclose()


async def test_unavailable_master_key_preserves_existing_ciphertext(tmp_path):
    store, service, private_key = _build(tmp_path / "session.db")
    await service.patch("echo", {"api_key": "example-key"})
    settings = await store.get_integrations(("echo",))
    backup_key = private_key.with_suffix(".backup")
    private_key.rename(backup_key)
    detail = await service.get("echo")
    assert detail.has_api_key and detail.status == "credential_unavailable"
    assert await service.contributions(("echo",)) == ()
    with pytest.raises(CredentialUnavailable):
        await service.patch("echo", {"api_key": "replacement-key"})
    assert await store.get_integrations(("echo",)) == settings
    backup_key.rename(private_key)
    assert (await service.get("echo")).status == "ready"
    os.chmod(private_key, 0o644)
    assert (await service.get("echo")).status == "credential_unavailable"
    await store.aclose()


@pytest.mark.parametrize(
    "endpoint",
    [
        None,
        "http://example.invalid",
        "https://example.invalid?",
        "https://example.invalid#",
        "https://example.invalid:99999",
        "https://example.invalid:0",
        "https://example.invalid:",
        "https://user@example.invalid",
        "https://exa%6dple.invalid",
        "https://exam ple.invalid",
    ],
)
async def test_endpoint_validation(tmp_path, endpoint):
    store, service, private_key = _build(tmp_path / "session.db")
    with pytest.raises(IntegrationValidationError, match="endpoint"):
        await service.patch("echo", {"endpoint": endpoint, "api_key": "example-key"})
    assert not private_key.exists()
    await store.aclose()
