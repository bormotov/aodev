import os

import httpx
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


def settings_write_url(client: httpx.Client, path: str) -> str | httpx.URL:
    """Select the Agent or Role write route using public discovery."""
    response = client.get("/info").raise_for_status()
    if "memory-permissions-v2" not in response.json()["capabilities"]:
        return path
    return v2_url(client, path)


def v2_url(client: httpx.Client, path: str) -> httpx.URL:
    base_path = client.base_url.path.rstrip("/")
    assert base_path.endswith("/v1"), base_path
    return client.base_url.copy_with(path=f"{base_path[:-1]}2{path}")
