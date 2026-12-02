import pytest
from aodev_core.error_reporting import disable_server_error_reporting
from loguru import logger


@pytest.fixture(autouse=True)
def _reset_server_error_reporting():
    """Keep server-scoped reporting from leaking between tests."""

    disable_server_error_reporting()
    logger.remove()
    yield
    disable_server_error_reporting()
    logger.remove()
