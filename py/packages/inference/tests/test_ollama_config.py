import pytest
from aodev_inference.ollama.config import (
    DEFAULT_CONNECT_TIMEOUT,
    DEFAULT_READ_TIMEOUT,
    OllamaParams,
)


def test_defaults() -> None:
    params = OllamaParams.from_mapping({"base_url": "http://localhost:11434", "model": "llama3"})

    assert params.base_url == "http://localhost:11434"
    assert params.model == "llama3"
    assert params.connect_timeout == DEFAULT_CONNECT_TIMEOUT
    assert params.read_timeout == DEFAULT_READ_TIMEOUT
    assert params.keep_alive is None
    assert params.options == {}


def test_accepted_values() -> None:
    params = OllamaParams.from_mapping(
        {
            "base_url": "http://ollama:11434",
            "model": "llama3:8b",
            "connect_timeout": 10,
            "read_timeout": 60,
            "keep_alive": "5m",
            "options": {"temperature": 0.7, "num_predict": 128},
        }
    )

    assert params.connect_timeout == 10.0
    assert params.read_timeout == 60.0
    assert params.keep_alive == "5m"
    assert params.options == {"temperature": 0.7, "num_predict": 128}


def test_missing_base_url_is_rejected() -> None:
    with pytest.raises(ValueError, match="base_url"):
        OllamaParams.from_mapping({"model": "llama3"})


def test_empty_base_url_is_rejected() -> None:
    with pytest.raises(ValueError, match="base_url"):
        OllamaParams.from_mapping({"base_url": "", "model": "llama3"})


def test_missing_model_is_allowed_for_a_configured_backend() -> None:
    params = OllamaParams.from_mapping({"base_url": "http://localhost:11434"})
    assert params.model is None


def test_empty_model_is_rejected() -> None:
    with pytest.raises(ValueError, match="model"):
        OllamaParams.from_mapping({"base_url": "http://localhost:11434", "model": ""})


def test_connect_timeout_must_be_positive_number() -> None:
    with pytest.raises(ValueError, match="connect_timeout"):
        OllamaParams.from_mapping(
            {"base_url": "http://localhost:11434", "model": "llama3", "connect_timeout": -1}
        )


def test_connect_timeout_must_not_be_bool() -> None:
    with pytest.raises(ValueError, match="connect_timeout"):
        OllamaParams.from_mapping(
            {"base_url": "http://localhost:11434", "model": "llama3", "connect_timeout": True}
        )


def test_read_timeout_must_be_positive_number() -> None:
    with pytest.raises(ValueError, match="read_timeout"):
        OllamaParams.from_mapping(
            {"base_url": "http://localhost:11434", "model": "llama3", "read_timeout": 0}
        )


def test_keep_alive_must_be_a_string() -> None:
    with pytest.raises(ValueError, match="keep_alive"):
        OllamaParams.from_mapping(
            {"base_url": "http://localhost:11434", "model": "llama3", "keep_alive": 123}
        )


def test_options_must_be_a_table() -> None:
    with pytest.raises(ValueError, match="options"):
        OllamaParams.from_mapping(
            {"base_url": "http://localhost:11434", "model": "llama3", "options": "not a table"}
        )
