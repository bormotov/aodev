"""Tests for the live llama.cpp context fixture."""

import pytest


@pytest.mark.parametrize(("value", "expected"), [(None, 16384), ("8192", 8192), ("0", 0)])
def test_context_values(request, monkeypatch, value: str | None, expected: int) -> None:
    if value is None:
        monkeypatch.delenv("AODEV_TEST_LLAMACPP_N_CTX", raising=False)
    else:
        monkeypatch.setenv("AODEV_TEST_LLAMACPP_N_CTX", value)
    assert request.getfixturevalue("llamacpp_n_ctx") == expected


@pytest.mark.parametrize("value", ["-1", "invalid", ""])
def test_invalid_context(request, monkeypatch, value: str) -> None:
    monkeypatch.setenv("AODEV_TEST_LLAMACPP_N_CTX", value)
    with pytest.raises(ValueError, match="AODEV_TEST_LLAMACPP_N_CTX"):
        request.getfixturevalue("llamacpp_n_ctx")
