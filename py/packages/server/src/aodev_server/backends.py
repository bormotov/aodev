"""Registry of backend kinds and the factories that build them."""

from __future__ import annotations

import os
from collections.abc import Callable

from aodev_core.domain import BackendConfig
from aodev_core.protocols import InferenceBackend
from aodev_inference import StubInferenceBackend
from aodev_inference.apple_fm import AppleFmBackend
from aodev_inference.apple_fm.config import AppleFmParams, apple_fm_allowed_keys
from aodev_inference.llamacpp import LlamaCppBackend
from aodev_inference.llamacpp.config import LlamaCppParams
from aodev_inference.ollama import OllamaBackend
from aodev_inference.ollama.config import OllamaParams

from aodev_server.errors import ConfigError

BackendFactory = Callable[[BackendConfig], InferenceBackend]

_STUB_KEYS = frozenset({"name"})
_OLLAMA_KEYS = frozenset(
    {
        "base_url",
        "model",
        "connect_timeout",
        "read_timeout",
        "keep_alive",
        "options",
        "api_key_env",
        "think",
    }
)
_LLAMACPP_KEYS = frozenset(
    {
        "model_path",
        "model",
        "n_ctx",
        "n_gpu_layers",
        "n_batch",
        "n_threads",
        "seed",
        "chat_format",
        "supports_tools",
        "verbose",
    }
)
_APPLE_FM_KEYS = frozenset({"model", "max_sessions"})


class BackendRegistry:
    """Maps a backend kind to the factory that builds it."""

    def __init__(self) -> None:
        self._factories: dict[str, BackendFactory] = {}

    def register(self, kind: str, factory: BackendFactory) -> None:
        self._factories[kind] = factory

    def kinds(self) -> tuple[str, ...]:
        return tuple(sorted(self._factories))

    def build(self, config: BackendConfig) -> InferenceBackend:
        try:
            factory = self._factories[config.kind]
        except KeyError:
            known = ", ".join(self.kinds()) or "none"
            raise ConfigError(
                f"backend {config.id!r} has unknown kind {config.kind!r}; known kinds: {known}"
            ) from None
        return factory(config)


def _reject_unknown_keys(config: BackendConfig, allowed: frozenset[str]) -> None:
    unknown = sorted(set(config.params) - allowed)
    if unknown:
        raise ConfigError(
            f"backend {config.id!r} of kind {config.kind!r} has unknown keys: {', '.join(unknown)}"
        )


def stub_factory(config: BackendConfig) -> InferenceBackend:
    """Build the deterministic stub backend."""

    _reject_unknown_keys(config, _STUB_KEYS)
    name = config.params.get("name", config.id)
    if not isinstance(name, str) or not name:
        raise ConfigError(f"backend {config.id!r}: 'name' must be a non-empty string")
    return StubInferenceBackend(name)


def ollama_factory(config: BackendConfig) -> InferenceBackend:
    """Build an Ollama HTTP backend from its configuration."""

    _reject_unknown_keys(config, _OLLAMA_KEYS)

    params = dict(config.params)
    api_key_env = params.pop("api_key_env", None)
    api_key = None
    if api_key_env is not None:
        if not isinstance(api_key_env, str) or not api_key_env:
            raise ConfigError(f"backend {config.id!r}: 'api_key_env' must be a non-empty string")
        api_key = os.environ.get(api_key_env)
        if api_key is None:
            raise ConfigError(
                f"backend {config.id!r}: environment variable {api_key_env!r} is not set"
            )

    try:
        ollama_params = OllamaParams.from_mapping(params)
    except ValueError as exc:
        raise ConfigError(f"backend {config.id!r}: {exc}") from None

    return OllamaBackend(
        backend_id=config.id,
        base_url=ollama_params.base_url,
        model=ollama_params.model,
        connect_timeout=ollama_params.connect_timeout,
        read_timeout=ollama_params.read_timeout,
        keep_alive=ollama_params.keep_alive,
        options=ollama_params.options,
        think=ollama_params.think,
        api_key=api_key,
    )


def llamacpp_factory(config: BackendConfig) -> InferenceBackend:
    """Build an llama.cpp backend from its configuration."""

    _reject_unknown_keys(config, _LLAMACPP_KEYS)

    params = dict(config.params)
    model_path = params.get("model_path")
    model = params.get("model")
    try:
        llamacpp_params = LlamaCppParams.from_mapping(params)
    except ValueError as exc:
        raise ConfigError(f"backend {config.id!r}: {exc}") from None

    return LlamaCppBackend(
        backend_id=config.id,
        model_path=model_path,
        model=model,
        n_ctx=llamacpp_params.n_ctx,
        n_gpu_layers=llamacpp_params.n_gpu_layers,
        n_batch=llamacpp_params.n_batch,
        n_threads=llamacpp_params.n_threads,
        seed=llamacpp_params.seed,
        chat_format=llamacpp_params.chat_format,
        supports_tools=llamacpp_params.supports_tools,
        verbose=llamacpp_params.verbose,
    )


def apple_fm_factory(
    config: BackendConfig,
    *,
    platform_eligible: bool | None = None,
    sdk_loader=None,
) -> InferenceBackend:
    """Build an Apple Foundation Models backend from its configuration."""

    _reject_unknown_keys(config, apple_fm_allowed_keys())

    params = dict(config.params)
    model = params.get("model")
    max_sessions = params.get("max_sessions", 16)

    try:
        apple_params = AppleFmParams(model=model, max_sessions=max_sessions)
    except ValueError as exc:
        raise ConfigError(f"backend {config.id!r}: {exc}") from None

    backend = AppleFmBackend(
        backend_id=config.id,
        model=apple_params.model,
        max_sessions=apple_params.max_sessions,
    )
    backend.check_startup_eligibility(
        platform_eligible=platform_eligible,
        sdk_loader=sdk_loader,
    )
    return backend


def default_registry() -> BackendRegistry:
    """Return a registry with every built-in backend kind."""

    registry = BackendRegistry()
    registry.register("stub", stub_factory)
    registry.register("ollama", ollama_factory)
    registry.register("llamacpp", llamacpp_factory)
    registry.register("apple-fm", apple_fm_factory)
    return registry
