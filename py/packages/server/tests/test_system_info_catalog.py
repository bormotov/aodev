import asyncio

import pytest
from aodev_core.domain import AgentConfig, BackendConfig
from aodev_core.errors import BackendError, BackendErrorKind
from aodev_server.integrations import IntegrationView
from aodev_server.system_info import BackendProjection, SystemCatalogReader

pytestmark = pytest.mark.asyncio


class FakeCatalogBackend:
    def __init__(self, models=(), *, delay=0.0, error=None):
        self.models = tuple(models)
        self.delay = delay
        self.error = error
        self.calls = 0

    async def list_models(self):
        self.calls += 1
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error is not None:
            raise self.error
        return self.models


class FakeIntegrations:
    def __init__(self, views):
        self.views = list(views)
        self.calls = 0

    async def list(self):
        self.calls += 1
        return self.views


def _reader(backends, configs, integrations=None, agent=None):
    return SystemCatalogReader(
        backends=backends,
        configs=configs,
        catalog_backend_ids={backend_id for backend_id in configs if backend_id != "plain"},
        capabilities=("agents", "backends", "agent-system-information"),
        agent=agent,
        integrations=integrations,
    )


async def test_integration_backend_and_capability_projections_are_safe():
    integrations = FakeIntegrations(
        [
            IntegrationView(
                "exa",
                "Exa",
                "https://secret.example/v1?token=abc",
                "skill-1",
                "Secret body",
                True,
                "ready",
            ),
            IntegrationView(
                "other", "Other", "https://other.example", None, None, False, "needs_api_key"
            ),
        ]
    )
    reader = _reader(
        {},
        {
            "stub": BackendConfig(id="stub", kind="stub", params={"model": "tiny"}),
            "off": BackendConfig(id="off", kind="ollama", enabled=False),
        },
        integrations=integrations,
        agent=AgentConfig(
            id="agent",
            name="Agent",
            integration_ids=("exa",),
            memory_tools=("memory_read",),
        ),
    )

    assert await reader.list_backends() == (
        BackendProjection(
            id="off", kind="ollama", model=None, enabled=False, supports_model_catalog=True
        ),
        BackendProjection(
            id="stub", kind="stub", model="tiny", enabled=True, supports_model_catalog=True
        ),
    )
    projected = await reader.list_integrations()
    assert [(item.id, item.status, item.has_api_key) for item in projected] == [
        ("exa", "ready", True),
        ("other", "needs_api_key", False),
    ]
    assert not hasattr(projected[0], "endpoint")
    assert not hasattr(projected[0], "skill_body")

    capabilities = reader.capabilities()
    assert capabilities.server == ("agents", "backends", "agent-system-information")
    assert capabilities.agent_integrations == ("exa",)
    assert capabilities.agent_memory_tools == ("memory_read",)
    assert integrations.calls == 1


async def test_model_catalog_statuses_and_safe_exact_ids():
    backend = FakeCatalogBackend(("z", "a", "a", "m:exact"))
    empty = FakeCatalogBackend(())
    slow = FakeCatalogBackend(("late",), delay=0.05)
    broken = FakeCatalogBackend(error=BackendError(BackendErrorKind.UNAVAILABLE, "secret detail"))
    off = FakeCatalogBackend(("off",))
    reader = _reader(
        {
            "catalog": backend,
            "empty": empty,
            "slow": slow,
            "broken": broken,
            "off": off,
            "plain": FakeCatalogBackend(("plain",)),
        },
        {
            "catalog": BackendConfig(id="catalog", kind="ollama", params={"model": "bound"}),
            "empty": BackendConfig(id="empty", kind="ollama"),
            "slow": BackendConfig(id="slow", kind="ollama"),
            "broken": BackendConfig(id="broken", kind="ollama"),
            "off": BackendConfig(id="off", kind="ollama", enabled=False),
            "plain": BackendConfig(id="plain", kind="stub"),
            "missing": BackendConfig(id="missing", kind="ollama"),
        },
    )

    result = await reader.list_models("catalog")
    assert (result.status, result.models, result.configured_model) == (
        "ok",
        ("a", "m:exact", "z"),
        "bound",
    )
    assert (await reader.list_models("empty")).status == "empty"
    assert (await reader.list_models("plain")).status == "unsupported"
    assert (await reader.list_models("missing")).status == "unavailable"
    assert (await reader.list_models("off")).status == "disabled"
    assert (await reader.list_models("slow", deadline_seconds=0.001)).status == "unavailable"
    assert (await reader.list_models("broken")).status == "unavailable"
    assert backend.calls == 1
    assert empty.calls == 1
    assert slow.calls == 1
    assert broken.calls == 1
    assert off.calls == 0


async def test_metadata_projection_makes_no_provider_calls():
    backend = FakeCatalogBackend(("model",))
    integrations = FakeIntegrations([])
    reader = _reader(
        {"catalog": backend},
        {"catalog": BackendConfig(id="catalog", kind="ollama")},
        integrations=integrations,
    )
    await reader.list_backends()
    await reader.list_integrations()
    reader.capabilities()
    await reader.get_backend("catalog")
    await reader.get_integration("missing")
    assert backend.calls == 0
