"""Model selection and diagnostics shared by catalog backends."""

from aodev_core.domain import BackendStatus
from aodev_core.error_reporting import safe_diagnostic
from aodev_core.errors import BackendError, BackendErrorKind


def require_catalog_model(selected: str | None, default: str | None) -> str:
    model = selected if selected is not None else default
    if not model:
        raise BackendError(
            BackendErrorKind.MODEL_REQUIRED,
            "A model is required for this turn. Select a catalog model for the agent "
            "or set the backend's default model in configuration (model).",
        )
    return model


def unset_default_status() -> BackendStatus:
    return BackendStatus(
        ok=False,
        detail=(
            "The backend's default model is not configured. This check did not probe the provider. "
            "Select a catalog model for the agent, or set model in the backend configuration "
            "to check the default."
        ),
    )


def model_reference(model: str, *, secret: str | None = None) -> str:
    """Format a local model identifier for a user-facing detail."""
    if "://" in model or "?" in model:
        return "the configured identifier"
    label = safe_diagnostic(model, secrets=(secret,) if secret else (), limit=160)
    return f"{label!r}" if label is not None else "the configured identifier"
