"""Lazy injectable boundary to the Apple Foundation Models SDK.

The ``apple-foundation-models`` SDK is a platform-marked optional dependency:
it is only available on supported macOS / Apple Silicon systems and is never
imported at module load time.  All access to the SDK goes through the
:func:`load_sdk` function, which can be monkeypatched in tests to inject a
fake SDK.

This module also hosts the small SDK interop helpers the backend needs.  They
are duck-typed against the ``applefoundationmodels`` 0.2.x surface and kept
here so the pinned SDK internals do not leak into the backend:

- :func:`synthesize_tool_callable` builds tool callables the SDK can register
  (tools are plain Python callables; the SDK derives their JSON schema from
  the function signature and docstring),
- :func:`capture_stream_push` captures the SDK stream queue's ``push`` so tool
  callbacks can inject their call marker at the exact stream position (tool
  callbacks run on the SDK stream thread between chunk pushes),
- :func:`classify_error` maps SDK exceptions to backend error kinds by class
  name, with a conservative message fallback.
"""

from __future__ import annotations

import inspect
import json
from collections.abc import Callable, Mapping
from typing import Any
from uuid import uuid4

from aodev_core.domain import ToolCall, ToolSpec
from aodev_core.errors import BackendErrorKind

# Imported lazily inside load_sdk(); never at module load time so that
# aodev-inference can be imported on any platform without the SDK installed.


def load_sdk() -> Any:
    """Import and return the Apple Foundation Models SDK module.

    Raises :class:`ImportError` with installation guidance when the SDK is not
    available on this platform.
    """

    try:
        import applefoundationmodels as sdk  # noqa: F401
    except ImportError as exc:
        raise ImportError(
            "apple-foundation-models SDK is not installed. "
            "Install the optional extra: "
            "uv sync --all-packages --extra apple-fm"
        ) from exc
    return sdk


def is_available() -> bool:
    """Return True when the Apple SDK can be imported on this platform."""
    try:
        load_sdk()
    except ImportError:
        return False
    return True


class SdkNotAvailable(RuntimeError):
    """Raised when the Apple SDK is required but not installed."""

    def __init__(self, detail: str) -> None:
        self.detail = detail
        super().__init__(detail)


# -- tool schema synthesis -------------------------------------------------

#: The documented supported tool schema subset: an object schema whose
#: properties are primitive (string/integer/number/boolean), with optional
#: enum and description annotations.  Anything else is omitted with a warning.
_JSON_TO_PYTHON: dict[str, type] = {
    "string": str,
    "integer": int,
    "number": float,
    "boolean": bool,
}


def is_supported_tool_schema(parameters: Mapping[str, Any]) -> bool:
    """Return True when a tool parameter schema is in the supported subset."""

    if not isinstance(parameters, Mapping):
        return False
    if parameters.get("type", "object") != "object":
        return False
    properties = parameters.get("properties", {})
    if not isinstance(properties, Mapping):
        return False
    required = parameters.get("required", [])
    if not isinstance(required, list) or not set(required) <= set(properties):
        return False
    for prop in properties.values():
        if not isinstance(prop, Mapping):
            return False
        kind = prop.get("type")
        if kind == ["string", "null"]:
            continue
        if not isinstance(kind, str) or kind not in _JSON_TO_PYTHON:
            return False
    return True


def synthesize_tool_callable(
    spec: ToolSpec, on_call: Callable[[ToolCall], str]
) -> Callable[..., str]:
    """Build a Python callable the SDK can register for a tool spec.

    The callable normalizes the SDK calling conventions (a single parameter
    dict or keyword arguments) into a :class:`ToolCall` and hands it to
    ``on_call``, which returns the result text for the model.  A faithful
    ``__signature__``, ``__annotations__`` and ``__doc__`` make the SDK's
    signature-based schema extraction yield the tool's name, description,
    parameter types and required list; per-property descriptions and enums are
    folded into the single-line description.
    """

    properties: dict[str, Any] = {}
    required: set[str] = set()
    if isinstance(spec.parameters, Mapping):
        raw_properties = spec.parameters.get("properties", {})
        if isinstance(raw_properties, Mapping):
            properties = dict(raw_properties)
        raw_required = spec.parameters.get("required", [])
        if isinstance(raw_required, list):
            required = set(raw_required)

    parameters: list[inspect.Parameter] = []
    annotations: dict[str, Any] = {}
    notes: list[str] = []
    nullable_text: set[str] = set()
    for name, prop in properties.items():
        prop = prop if isinstance(prop, Mapping) else {}
        kind = prop.get("type")
        detail = str(prop.get("description", "")).strip()
        if kind == ["string", "null"]:
            nullable_text.add(name)
            python_type = str
            detail = (
                f"{detail} Encode this value as a JSON string literal, or use the text null."
            ).strip()
        else:
            python_type = _JSON_TO_PYTHON.get(kind, str)
        annotations[name] = python_type
        if "enum" in prop:
            enum_text = "|".join(str(value) for value in prop["enum"])
            detail = f"{detail}; one of: {enum_text}" if detail else f"one of: {enum_text}"
        if detail:
            notes.append(f"{name}: {detail}")
        default = inspect.Parameter.empty if name in required else None
        parameters.append(
            inspect.Parameter(
                name,
                inspect.Parameter.KEYWORD_ONLY,
                default=default,
                annotation=python_type,
            )
        )

    description = spec.description or spec.name
    if notes:
        description = f"{description} (parameters - {'; '.join(notes)})"

    def fn(*args: Any, **kwargs: Any) -> str:
        if len(args) == 1 and not kwargs and isinstance(args[0], Mapping):
            arguments = dict(args[0])
        else:
            arguments = dict(kwargs)
        for name in nullable_text & arguments.keys():
            if isinstance(arguments[name], str):
                try:
                    decoded = json.loads(arguments[name])
                except ValueError:
                    return f"[tool error] {name} must be a JSON string literal or null."
                if decoded is not None and not isinstance(decoded, str):
                    return f"[tool error] {name} must be a JSON string literal or null."
                arguments[name] = decoded
        call = ToolCall(id=f"call-{uuid4().hex[:12]}", name=spec.name, arguments=arguments)
        return on_call(call)

    fn.__name__ = spec.name
    fn.__qualname__ = spec.name
    fn.__doc__ = description
    fn.__annotations__ = annotations
    fn.__signature__ = inspect.Signature(parameters)
    return fn


# -- stream queue interop --------------------------------------------------


def capture_stream_push(session: Any) -> Callable[[Any], bool] | None:
    """Return a sink injecting items into the session's next generation stream.

    The SDK streams chunks through a queue adapter created when generation
    starts, and tool callbacks run on the SDK stream thread between chunk
    pushes.  Injecting the tool-call marker through that same queue keeps the
    marker ordered with the streamed deltas.  Returns ``None`` when the session
    exposes no stream queue adapter; the sink returns ``False`` when no
    generation is active.
    """

    factory = getattr(session, "_create_stream_queue_adapter", None)
    if factory is None:
        return None
    captured: dict[str, Callable[[Any], None]] = {}

    def wrapped() -> Any:
        adapter = factory()
        push = getattr(adapter, "push", None)
        if callable(push):
            captured["push"] = push
        return adapter

    session._create_stream_queue_adapter = wrapped

    def sink(item: Any) -> bool:
        push = captured.get("push")
        if push is None:
            return False
        push(item)
        return True

    return sink


# -- error classification --------------------------------------------------

_ERROR_KINDS: dict[str, BackendErrorKind] = {
    "RateLimitedError": BackendErrorKind.RATE_LIMITED,
    "RefusalError": BackendErrorKind.REFUSED,
    "GuardrailViolationError": BackendErrorKind.REFUSED,
    "UnsupportedLanguageError": BackendErrorKind.UNSUPPORTED_LANGUAGE,
    "ContextWindowExceededError": BackendErrorKind.CONTEXT_LENGTH_EXCEEDED,
    "TimeoutError": BackendErrorKind.TIMEOUT,
    "NotAvailableError": BackendErrorKind.UNAVAILABLE,
    "AssetsUnavailableError": BackendErrorKind.UNAVAILABLE,
    "SessionNotFoundError": BackendErrorKind.LOAD_FAILED,
    "InitializationError": BackendErrorKind.LOAD_FAILED,
    "JSONParseError": BackendErrorKind.BAD_RESPONSE,
    "DecodingFailureError": BackendErrorKind.BAD_RESPONSE,
    "InvalidParametersError": BackendErrorKind.BAD_RESPONSE,
}

_MESSAGE_HINTS: tuple[tuple[str, BackendErrorKind], ...] = (
    ("rate limit", BackendErrorKind.RATE_LIMITED),
    ("too many requests", BackendErrorKind.RATE_LIMITED),
    ("refus", BackendErrorKind.REFUSED),
    ("guardrail", BackendErrorKind.REFUSED),
    ("unsupported language", BackendErrorKind.UNSUPPORTED_LANGUAGE),
    ("not available", BackendErrorKind.UNAVAILABLE),
    ("context length", BackendErrorKind.CONTEXT_LENGTH_EXCEEDED),
    ("context window", BackendErrorKind.CONTEXT_LENGTH_EXCEEDED),
    ("timed out", BackendErrorKind.TIMEOUT),
)


def classify_error(exc: BaseException) -> BackendErrorKind:
    """Map an SDK exception to a backend error kind.

    Classification is by exception class name (the SDK error hierarchy is
    generated from its error codes), with a conservative message fallback for
    unrecognized wrappers; unknown errors map to ``server_error``.
    """

    kind = _ERROR_KINDS.get(type(exc).__name__)
    if kind is not None:
        return kind
    message = str(exc).lower()
    for hint, hint_kind in _MESSAGE_HINTS:
        if hint in message:
            return hint_kind
    return BackendErrorKind.SERVER_ERROR


def tool_parameters_schema(spec: ToolSpec) -> dict[str, Any]:
    """Return a tool's parameter schema in the shape the SDK attaches."""

    if isinstance(spec.parameters, Mapping) and spec.parameters:
        return dict(spec.parameters)
    return {"type": "object", "properties": {}}


def attach_exact_schema(func: Callable[..., Any], spec: ToolSpec) -> None:
    """Attach the tool's exact schema metadata to a synthesized callable.

    The SDK derives ``_tool_name``/``_tool_description``/``_tool_parameters``
    from the function signature at session creation; re-attaching the exact
    schema afterwards preserves per-property descriptions and enums when the
    SDK reads the metadata at generation time.  Harmless when it does not.
    """

    func._tool_name = spec.name  # type: ignore[attr-defined]
    func._tool_description = spec.description or spec.name  # type: ignore[attr-defined]
    func._tool_parameters = tool_parameters_schema(spec)  # type: ignore[attr-defined]


def json_arguments(arguments: Mapping[str, Any]) -> str:
    """Render tool call arguments deterministically for fingerprints."""

    return json.dumps(dict(arguments), sort_keys=True, ensure_ascii=False, default=str)
