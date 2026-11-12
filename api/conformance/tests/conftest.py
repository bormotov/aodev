import os

import pytest


def auth_headers() -> dict[str, str]:
    """Return ``Authorization: Bearer <token>`` when ``CONFORMANCE_TOKEN`` is set."""
    token = os.environ.get("CONFORMANCE_TOKEN")
    if token:
        return {"Authorization": f"Bearer {token}"}
    return {}


@pytest.fixture(scope="session")
def base_url() -> str:
    url = os.environ.get("CONFORMANCE_BASE_URL")
    if not url:
        pytest.skip("set CONFORMANCE_BASE_URL to run conformance tests")
    return url.rstrip("/")
