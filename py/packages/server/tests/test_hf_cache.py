"""Tests for the Hugging Face Hub cache listing module."""

from __future__ import annotations

from pathlib import Path

from aodev_server.hf_cache import CachedModel, format_cache_list, list_cache


def _make_model(cache_dir: Path, model_id: str, files: dict[str, int]) -> Path:
    """Create a fake cached model directory under cache_dir.

    files maps relative path -> size in bytes.
    """
    safe_id = model_id.replace("/", "--")
    model_dir = cache_dir / f"models--{safe_id}"
    model_dir.mkdir(parents=True, exist_ok=True)
    for rel_path, size in files.items():
        f = model_dir / rel_path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"\x00" * size)
    return model_dir


def test_list_cache_empty(tmp_path: Path) -> None:
    """Empty cache directory returns no models."""
    cache_dir = tmp_path / "hub"
    cache_dir.mkdir(parents=True, exist_ok=True)
    assert list_cache(cache_dir) == []


def test_list_cache_single_model(tmp_path: Path) -> None:
    """Single cached model is listed with correct ID, size, and path."""
    cache_dir = tmp_path / "hub"
    cache_dir.mkdir(parents=True, exist_ok=True)
    model_dir = _make_model(cache_dir, "meta-llama/Llama-2-7b-chat-hf", {"model.bin": 1000})

    models = list_cache(cache_dir)

    assert len(models) == 1
    m = models[0]
    assert m.model_id == "meta-llama/Llama-2-7b-chat-hf"
    assert m.path == str(model_dir)
    assert m.size_bytes == 1000


def test_list_cache_multiple_models(tmp_path: Path) -> None:
    """Multiple cached models are listed sorted by directory name."""
    cache_dir = tmp_path / "hub"
    cache_dir.mkdir(parents=True, exist_ok=True)
    _make_model(cache_dir, "meta-llama/Llama-2-7b-chat-hf", {"model.bin": 1000})
    _make_model(cache_dir, "mistralai/Mistral-7B-v0.1", {"model.safetensors": 2000})

    models = list_cache(cache_dir)

    assert len(models) == 2
    assert models[0].model_id == "meta-llama/Llama-2-7b-chat-hf"
    assert models[1].model_id == "mistralai/Mistral-7B-v0.1"


def test_list_cache_ignores_non_model_dirs(tmp_path: Path) -> None:
    """Non-models-- directories are ignored."""
    cache_dir = tmp_path / "hub"
    cache_dir.mkdir(parents=True, exist_ok=True)
    (cache_dir / "blobs").mkdir()
    (cache_dir / "downloads").mkdir()
    _make_model(cache_dir, "meta-llama/Llama-2-7b-chat-hf", {"model.bin": 1000})

    models = list_cache(cache_dir)

    assert len(models) == 1
    assert models[0].model_id == "meta-llama/Llama-2-7b-chat-hf"


def test_list_cache_nonexistent_dir() -> None:
    """Nonexistent cache directory returns empty list without error."""
    assert list_cache(Path("/nonexistent/hf/cache")) == []


def test_format_cache_list_empty() -> None:
    """Empty model list produces an empty cache listing."""
    result = format_cache_list([])
    assert "Models:" in result
    assert "(empty)" in result


def test_format_cache_list_with_models() -> None:
    """Model list is formatted with model ID and size."""
    models = [
        CachedModel(
            model_id="meta-llama/Llama-2-7b-chat-hf",
            path="/cache/models--meta-llama--Llama-2-7b-chat-hf",
            size_bytes=1024,
        ),
    ]
    result = format_cache_list(models)
    assert "meta-llama/Llama-2-7b-chat-hf" in result
    assert "1.0 KB" in result


def test_format_size() -> None:
    from aodev_server.hf_cache import format_size

    assert format_size(0) == "0 B"
    assert format_size(500) == "500 B"
    assert format_size(1024) == "1.0 KB"
    assert format_size(1536) == "1.5 KB"
    assert format_size(1024 * 1024) == "1.0 MB"
    assert format_size(1024 * 1024 * 1024) == "1.0 GB"


def test_format_size_large() -> None:
    from aodev_server.hf_cache import format_size

    assert format_size(1024**4) == "1.0 TB"
    assert format_size(1024**5) == "1.0 PB"
