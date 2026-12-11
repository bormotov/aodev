"""Parsing and validation of llama.cpp backend parameters."""

from __future__ import annotations

from typing import Any

DEFAULT_N_CTX = 0  # 0 lets llama.cpp use the context length declared by the model
DEFAULT_N_GPU_LAYERS = -1  # -1 means offload everything to GPU
DEFAULT_N_BATCH = 512
DEFAULT_N_THREADS = None  # None means let llama.cpp decide
DEFAULT_SEED = -1  # -1 means random seed


class LlamaCppParams:
    """Validated parameters for a llama.cpp backend."""

    def __init__(
        self,
        model_path: str | None = None,
        model: str | None = None,
        n_ctx: int = DEFAULT_N_CTX,
        n_gpu_layers: int = DEFAULT_N_GPU_LAYERS,
        n_batch: int = DEFAULT_N_BATCH,
        n_threads: int | None = DEFAULT_N_THREADS,
        seed: int = DEFAULT_SEED,
        chat_format: str | None = None,
        supports_tools: bool = False,
        verbose: bool = False,
    ) -> None:
        if model_path is not None and (not isinstance(model_path, str) or not model_path):
            raise ValueError("'model_path' must be a non-empty string or unset")
        if model is not None and (not isinstance(model, str) or not model):
            raise ValueError("'model' must be a non-empty string or unset")
        if model_path and model:
            # model_path takes precedence; model is ignored
            pass
        self.model_path = model_path
        self.model = model
        self.n_ctx = n_ctx
        self.n_gpu_layers = n_gpu_layers
        self.n_batch = n_batch
        self.n_threads = n_threads
        self.seed = seed
        self.chat_format = chat_format
        self.supports_tools = supports_tools
        self.verbose = verbose

    @classmethod
    def from_mapping(cls, mapping: dict[str, Any]) -> LlamaCppParams:
        model_path = mapping.get("model_path")
        model = mapping.get("model")

        n_ctx = _nonnegative_int(mapping.get("n_ctx", DEFAULT_N_CTX), "n_ctx")
        n_gpu_layers = _int(mapping.get("n_gpu_layers", DEFAULT_N_GPU_LAYERS), "n_gpu_layers")
        n_batch = _positive_int(mapping.get("n_batch", DEFAULT_N_BATCH), "n_batch")
        n_threads_val = mapping.get("n_threads", DEFAULT_N_THREADS)
        n_threads = None if n_threads_val is None else _positive_int(n_threads_val, "n_threads")
        seed = _int(mapping.get("seed", DEFAULT_SEED), "seed")
        chat_format = mapping.get("chat_format")
        if chat_format is not None and not isinstance(chat_format, str):
            raise ValueError("'chat_format' must be a string or unset")
        supports_tools = mapping.get("supports_tools", False)
        if not isinstance(supports_tools, bool):
            raise ValueError("'supports_tools' must be a boolean")
        verbose = mapping.get("verbose", False)
        if not isinstance(verbose, bool):
            raise ValueError("'verbose' must be a boolean")

        return cls(
            model_path=model_path,
            model=model,
            n_ctx=n_ctx,
            n_gpu_layers=n_gpu_layers,
            n_batch=n_batch,
            n_threads=n_threads,
            seed=seed,
            chat_format=chat_format,
            supports_tools=supports_tools,
            verbose=verbose,
        )


def _int(value: Any, name: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"'{name}' must be an integer")
    return value


def _positive_int(value: Any, name: str) -> int:
    result = _int(value, name)
    if result <= 0:
        raise ValueError(f"'{name}' must be greater than zero")
    return result


def _nonnegative_int(value: Any, name: str) -> int:
    result = _int(value, name)
    if result < 0:
        raise ValueError(f"'{name}' must be zero or greater")
    return result
