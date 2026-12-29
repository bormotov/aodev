"""OpenSpec CLI probe outcomes and cache behavior."""

from __future__ import annotations

import json

import pytest
from aodev_server.openspec import (
    OpenSpecCliProbe,
    parse_version_output,
)


def _runner(returncode: int = 0, stdout: str = "", stderr: str = ""):
    calls: list[tuple] = []

    async def run(directory, time_limit, output_cap):
        calls.append((directory, time_limit, output_cap))
        return returncode, stdout.encode(), stderr.encode()

    return run, calls


def _payload(version: str, scope: str = "standalone") -> str:
    return json.dumps(
        {
            "schemaVersion": 1,
            "version": version,
            "install": {
                "location": "/opt/openspec/bin",
                "packageManager": None,
                "scope": scope,
            },
        }
    )


async def test_supported_version_is_reported(tmp_path) -> None:
    runner, _ = _runner(stdout=_payload("2.5.0"))
    probe = OpenSpecCliProbe(runner=runner)
    result = await probe.check(str(tmp_path))
    assert result.available and result.supported
    assert (result.version, result.install_scope) == ("2.5.0", "standalone")
    assert result.supported_range == ">=2.5.0 <2.6.0"
    assert result.detail == ""


async def test_unsupported_version_reports_range(tmp_path) -> None:
    runner, _ = _runner(stdout=_payload("1.16.1"))
    result = await OpenSpecCliProbe(runner=runner).check(str(tmp_path))
    assert result.available and not result.supported
    assert result.version == "1.16.1"
    assert result.supported_range == ">=2.5.0 <2.6.0"
    assert "1.16.1" in result.detail
    assert result.supported_range in result.detail
    assert "/opt/openspec/bin" not in result.detail


@pytest.mark.parametrize(
    "version",
    ["2.5.0", "2.5.1", "2.5.12", "2.5.12+local.1"],
)
def test_parse_version_output_accepts_supported_versions(version: str) -> None:
    result = parse_version_output(_payload(version))
    assert result.available and result.supported
    assert result.version == version
    assert result.install_scope == "standalone"
    assert result.detail == ""


@pytest.mark.parametrize(
    "version",
    ["1.16.1", "2.4.9", "2.6.0", "3.0.0", "2.5.1-rc.1", "2.5", "2.5.0+build..1"],
)
def test_parse_version_output_rejects_unsupported_versions(version: str) -> None:
    result = parse_version_output(_payload(version))
    assert result.available and not result.supported
    assert result.version == version
    assert version in result.detail
    assert ">=2.5.0 <2.6.0" in result.detail


async def test_missing_cli_is_unavailable(tmp_path) -> None:
    async def runner(directory, time_limit, output_cap):
        raise FileNotFoundError("openspec")

    result = await OpenSpecCliProbe(runner=runner).check(str(tmp_path))
    assert not result.available and not result.supported
    assert "could not be launched" in result.detail


async def test_unparseable_output_is_unavailable(tmp_path) -> None:
    runner, _ = _runner(stdout="not-json")
    result = await OpenSpecCliProbe(runner=runner).check(str(tmp_path))
    assert not result.available and not result.supported
    assert "valid JSON" in result.detail


async def test_failed_exit_is_unavailable_and_single_line(tmp_path) -> None:
    runner, _ = _runner(returncode=2, stderr="boom\nexploded")
    result = await OpenSpecCliProbe(runner=runner).check(str(tmp_path))
    assert not result.available
    assert "\n" not in result.detail
    assert "boom exploded" in result.detail


async def test_cache_reuses_and_refresh_bypasses(tmp_path) -> None:
    runner, calls = _runner(stdout=_payload("2.5.0"))
    probe = OpenSpecCliProbe(runner=runner)
    await probe.check(str(tmp_path))
    await probe.check(str(tmp_path))
    assert len(calls) == 1
    await probe.check(str(tmp_path), refresh=True)
    assert len(calls) == 2


def test_parse_version_output_rejects_missing_version() -> None:
    result = parse_version_output("{}")
    assert not result.available
    assert "did not report a version" in result.detail


@pytest.mark.parametrize(
    ("stdout", "detail"),
    [
        ("[]", "not a JSON object"),
        ('{"schemaVersion": 1, "version": "  "}', "did not report a version"),
        ('{"schemaVersion": 1, "version": 25}', "did not report a version"),
    ],
)
def test_parse_version_output_rejects_malformed_shapes(stdout: str, detail: str) -> None:
    result = parse_version_output(stdout)
    assert not result.available and not result.supported
    assert detail in result.detail
