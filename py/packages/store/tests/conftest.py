import pytest
from aodev_core.error_reporting import disable_server_error_reporting


@pytest.fixture(autouse=True)
def _reset_server_error_reporting():
    """Storage tests do not run as server reporting boundaries by default."""

    disable_server_error_reporting()
    yield
    disable_server_error_reporting()
