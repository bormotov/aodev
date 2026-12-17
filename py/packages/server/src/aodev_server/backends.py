"""Registry of backend kinds and the factories that build them."""

from __future__ import annotations

import os
from collections.abc import Callable

from aodev_core.domain import BackendConfig
from aodev_core.protocols import InferenceBackend
from aodev_inference import StubInferenceBackend
from aodev_inference.apple_fm import AppleFmBackend
from aodev_inference.apple_fm.config import AppleFmParams, apple_fm_allowed_keys
from aodev_inference.chat_completions_config import HOSTED_CHAT_KEYS, HostedChatParams
from aodev_inference.llamacpp import LlamaCppBackend
from aodev_inference.llamacpp.config import LlamaCppParams
from aodev_inference.ollama import OllamaBackend
from aodev_inference.ollama.config import OllamaParams
from aodev_inference.opencode import OpenCodeBackend
from aodev_inference.opencode.config import OPENCODE_KEYS, OpenCodeParams
from aodev_inference.openrouter import OpenRouterBackend
from aodev_inference.reflection import ReflectionBackend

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


def reflection_factory(config: BackendConfig) -> InferenceBackend:
    """Build a Reflection HTTP backend from its configuration."""
    return _hosted_chat_factory(config, ReflectionBackend)


def openrouter_factory(config: BackendConfig) -> InferenceBackend:
    """Build an OpenRouter HTTP backend from its configuration."""
    return _hosted_chat_factory(config, OpenRouterBackend)


def opencode_factory(config: BackendConfig) -> InferenceBackend:
    """Build an OpenCode inference gateway backend from its configuration."""
    _reject_unknown_keys(config, OPENCODE_KEYS)
    params = dict(config.params)
    api_key = _hosted_api_key(config, params)
    try:
        opencode_params = OpenCodeParams.from_mapping(params)
    except ValueError as exc:
        raise ConfigError(f"backend {config.id!r}: {exc}") from None
    return OpenCodeBackend(
        backend_id=config.id,
        api_key=api_key,
        model=opencode_params.model,
        base_url=opencode_params.base_url,
        connect_timeout=opencode_params.connect_timeout,
        read_timeout=opencode_params.read_timeout,
    )


def _hosted_api_key(config: BackendConfig, params: dict[str, object]) -> str:
    """Resolve the direct or environment-backed credential of a hosted backend."""

    direct_api_key = params.pop("api_key", None)
    api_key_env = params.pop("api_key_env", None)
    if direct_api_key is not None and (
        not isinstance(direct_api_key, str) or not direct_api_key.strip()
    ):
        raise ConfigError(f"backend {config.id!r}: 'api_key' must be a non-blank string")
    if api_key_env is not None and (not isinstance(api_key_env, str) or not api_key_env):
        raise ConfigError(f"backend {config.id!r}: 'api_key_env' must be a non-empty string")
    env_api_key = os.environ.get(api_key_env) if api_key_env is not None else None
    api_key = direct_api_key if direct_api_key is not None else env_api_key
    if not isinstance(api_key, str) or not api_key.strip():
        if api_key_env is None:
            raise ConfigError(
                f"backend {config.id!r}: 'api_key' or 'api_key_env' must provide a credential"
            )
        raise ConfigError(
            f"backend {config.id!r}: environment variable {api_key_env!r} is not set or blank"
        )
    return api_key


def _hosted_chat_factory(
    config: BackendConfig, backend: type[ReflectionBackend] | type[OpenRouterBackend]
) -> InferenceBackend:
    _reject_unknown_keys(config, HOSTED_CHAT_KEYS)
    params = dict(config.params)
    api_key = _hosted_api_key(config, params)

    try:
        chat_params = HostedChatParams.from_mapping(params)
    except ValueError as exc:
        raise ConfigError(f"backend {config.id!r}: {exc}") from None

    return backend(
        backend_id=config.id,
        model=chat_params.model,
        connect_timeout=chat_params.connect_timeout,
        read_timeout=chat_params.read_timeout,
        api_key=api_key,
    )


def default_registry() -> BackendRegistry:
    """Return a registry with every built-in backend kind."""

    registry = BackendRegistry()
    registry.register("stub", stub_factory)
    registry.register("ollama", ollama_factory)
    registry.register("llamacpp", llamacpp_factory)
    registry.register("apple-fm", apple_fm_factory)
    registry.register("reflection", reflection_factory)
    registry.register("openrouter", openrouter_factory)
    registry.register("opencode", opencode_factory)
    return registry
