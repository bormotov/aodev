import os

import pytest


@pytest.fixture(scope="session")
def base_url() -> str:
    url = os.environ.get("CONFORMANCE_BASE_URL")
    if not url:
        pytest.skip("set CONFORMANCE_BASE_URL to run conformance tests")
    return url.rstrip("/")
