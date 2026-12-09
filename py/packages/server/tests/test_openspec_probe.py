"""OpenSpec CLI probe outcomes and cache behavior."""

from __future__ import annotations

import json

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


def _payload(version: str, scope: str = "global") -> str:
    return json.dumps({"schemaVersion": 1, "version": version, "install": {"scope": scope}})


async def test_supported_version_is_reported(tmp_path) -> None:
    runner, _ = _runner(stdout=_payload("1.16.1", "global"))
    probe = OpenSpecCliProbe(runner=runner)
    result = await probe.check(str(tmp_path))
    assert result.available and result.supported
    assert (result.version, result.install_scope) == ("1.16.1", "global")


async def test_unsupported_version_reports_range(tmp_path) -> None:
    runner, _ = _runner(stdout=_payload("2.0.0"))
    result = await OpenSpecCliProbe(runner=runner).check(str(tmp_path))
    assert result.available and not result.supported
    assert result.version == "2.0.0"
    assert result.supported_range in result.detail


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
    runner, calls = _runner(stdout=_payload("1.16.1"))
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
