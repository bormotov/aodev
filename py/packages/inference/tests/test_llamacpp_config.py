import pytest
from aodev_inference.llamacpp.config import (
    DEFAULT_N_BATCH,
    DEFAULT_N_CTX,
    DEFAULT_N_GPU_LAYERS,
    DEFAULT_N_THREADS,
    DEFAULT_SEED,
    LlamaCppParams,
)


def test_defaults() -> None:
    params = LlamaCppParams.from_mapping({"model_path": "/models/llama.gguf"})

    assert params.model_path == "/models/llama.gguf"
    assert params.n_ctx == DEFAULT_N_CTX
    assert params.n_gpu_layers == DEFAULT_N_GPU_LAYERS
    assert params.n_batch == DEFAULT_N_BATCH
    assert params.n_threads == DEFAULT_N_THREADS
    assert params.seed == DEFAULT_SEED
    assert params.chat_format is None
    assert params.supports_tools is False
    assert params.verbose is False


def test_accepted_values() -> None:
    params = LlamaCppParams.from_mapping(
        {
            "model_path": "/models/llama.gguf",
            "n_ctx": 2048,
            "n_gpu_layers": 32,
            "n_batch": 256,
            "n_threads": 8,
            "seed": 42,
            "chat_format": "chatml",
            "supports_tools": True,
            "verbose": True,
        }
    )

    assert params.n_ctx == 2048
    assert params.n_gpu_layers == 32
    assert params.n_batch == 256
    assert params.n_threads == 8
    assert params.seed == 42
    assert params.chat_format == "chatml"
    assert params.supports_tools is True
    assert params.verbose is True


def test_missing_model_path_is_allowed_for_a_configured_backend() -> None:
    params = LlamaCppParams.from_mapping({})
    assert params.model_path is None
    assert params.model is None


def test_empty_model_path_is_rejected() -> None:
    with pytest.raises(ValueError, match="model_path"):
        LlamaCppParams.from_mapping({"model_path": ""})


def test_n_ctx_must_be_nonnegative_integer() -> None:
    with pytest.raises(ValueError, match="n_ctx"):
        LlamaCppParams.from_mapping({"model_path": "/models/llama.gguf", "n_ctx": -1})


def test_n_ctx_zero_selects_model_metadata() -> None:
    params = LlamaCppParams.from_mapping({"model_path": "/models/llama.gguf", "n_ctx": 0})
    assert params.n_ctx == 0


def test_n_ctx_must_not_be_bool() -> None:
    with pytest.raises(ValueError, match="n_ctx"):
        LlamaCppParams.from_mapping({"model_path": "/models/llama.gguf", "n_ctx": True})


def test_n_gpu_layers_must_be_integer() -> None:
    with pytest.raises(ValueError, match="n_gpu_layers"):
        LlamaCppParams.from_mapping({"model_path": "/models/llama.gguf", "n_gpu_layers": "all"})


def test_n_batch_must_be_positive_integer() -> None:
    with pytest.raises(ValueError, match="n_batch"):
        LlamaCppParams.from_mapping({"model_path": "/models/llama.gguf", "n_batch": 0})


def test_n_threads_must_be_positive_integer() -> None:
    with pytest.raises(ValueError, match="n_threads"):
        LlamaCppParams.from_mapping({"model_path": "/models/llama.gguf", "n_threads": -5})


def test_seed_must_be_integer() -> None:
    with pytest.raises(ValueError, match="seed"):
        LlamaCppParams.from_mapping({"model_path": "/models/llama.gguf", "seed": "random"})


def test_chat_format_must_be_string() -> None:
    with pytest.raises(ValueError, match="chat_format"):
        LlamaCppParams.from_mapping({"model_path": "/models/llama.gguf", "chat_format": 123})


def test_supports_tools_must_be_bool() -> None:
    with pytest.raises(ValueError, match="supports_tools"):
        LlamaCppParams.from_mapping({"model_path": "/models/llama.gguf", "supports_tools": "yes"})


def test_verbose_must_be_bool() -> None:
    with pytest.raises(ValueError, match="verbose"):
        LlamaCppParams.from_mapping({"model_path": "/models/llama.gguf", "verbose": "yes"})


def test_model_param_is_accepted() -> None:
    params = LlamaCppParams.from_mapping({"model": "meta-llama/Llama-2-7b-chat-hf"})
    assert params.model == "meta-llama/Llama-2-7b-chat-hf"
    assert params.model_path is None


def test_model_path_and_model_both_accepted_model_path_wins() -> None:
    params = LlamaCppParams.from_mapping(
        {"model_path": "/models/local.gguf", "model": "meta-llama/Llama-2-7b-chat-hf"}
    )
    assert params.model_path == "/models/local.gguf"
    assert params.model == "meta-llama/Llama-2-7b-chat-hf"


def test_neither_model_path_nor_model_is_allowed() -> None:
    assert LlamaCppParams.from_mapping({}).model_path is None
