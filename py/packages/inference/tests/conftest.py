import pytest
from aodev_core.error_reporting import disable_server_error_reporting


@pytest.fixture(autouse=True)
def _reset_server_error_reporting():
    """Backend adapter tests exercise the CLI warning path by default."""

    disable_server_error_reporting()
    yield
    disable_server_error_reporting()
