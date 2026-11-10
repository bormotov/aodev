import pytest
from loguru import logger


@pytest.fixture(autouse=True)
def _silence_logging():
    logger.remove()
    yield
    logger.remove()
