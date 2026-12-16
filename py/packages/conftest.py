"""Shared fixtures for Python package tests."""

import asyncio
import os
import sys

import pytest


@pytest.fixture
def llamacpp_n_ctx() -> int:
    """Context size for live llama.cpp tests."""
    value = os.environ.get("AODEV_TEST_LLAMACPP_N_CTX")
    if value is None:
        return 16384
    try:
        n_ctx = int(value)
        if n_ctx < 0:
            raise ValueError
    except ValueError as exc:
        raise ValueError("AODEV_TEST_LLAMACPP_N_CTX must be a nonnegative integer") from exc
    return n_ctx


@pytest.fixture
def run_llamacpp_in_subprocess(request: pytest.FixtureRequest):
    """Run each live test in a fresh process to release native GPU resources."""

    async def run() -> bool:
        if os.environ.get("AODEV_LLAMACPP_TEST_CHILD") == request.node.nodeid:
            return False
        env = os.environ.copy()
        env["AODEV_LLAMACPP_TEST_CHILD"] = request.node.nodeid
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "pytest",
            "-v",
            request.node.nodeid,
            env=env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        output, _ = await process.communicate()
        assert process.returncode == 0, output.decode(errors="replace")
        return True

    return run
