import pytest
from aodev_core.errors import BackendError, BackendErrorKind

KINDS = [
    BackendErrorKind.UNAVAILABLE,
    BackendErrorKind.TIMEOUT,
    BackendErrorKind.MODEL_NOT_FOUND,
    BackendErrorKind.REJECTED,
    BackendErrorKind.SERVER_ERROR,
    BackendErrorKind.BAD_RESPONSE,
    BackendErrorKind.LOAD_FAILED,
    BackendErrorKind.CONTEXT_LENGTH_EXCEEDED,
]


@pytest.mark.parametrize("kind", KINDS, ids=lambda kind: kind.value)
def test_every_backend_error_kind_is_a_string_value(kind: BackendErrorKind) -> None:
    assert isinstance(kind, str)
    assert BackendErrorKind(kind.value) is kind


def test_backend_error_keeps_kind_and_detail() -> None:
    error = BackendError(BackendErrorKind.TIMEOUT, "read timeout after 300s")

    assert error.kind is BackendErrorKind.TIMEOUT
    assert error.detail == "read timeout after 300s"
    assert error.status_code is None


def test_backend_error_string_is_the_detail() -> None:
    error = BackendError(BackendErrorKind.REJECTED, "request rejected", status_code=400)

    assert str(error) == "request rejected"
    assert error.status_code == 400
    assert isinstance(error, RuntimeError)
