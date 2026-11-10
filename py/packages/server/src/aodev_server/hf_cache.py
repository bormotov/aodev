"""List Hugging Face Hub cache models, mirroring `hf cache list` output.

Reads the HF cache directory (default ~/.cache/huggingface/hub) and lists
cached models with their model ID, total size, and path. No network access
and no huggingface_hub dependency required — directory scanning only.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

DEFAULT_CACHE_DIR = Path.home() / ".cache" / "huggingface" / "hub"


@dataclass(frozen=True, slots=True)
class CachedModel:
    """A model cached in the Hugging Face Hub cache."""

    model_id: str
    path: str
    size_bytes: int


def list_cache(cache_dir: Path | str | None = None) -> list[CachedModel]:
    """List models in the Hugging Face Hub cache.

    Scans the cache directory for ``models--*`` entries and resolves each to a
    model ID (``author/model-name``), total size in bytes, and path.
    """
    cache_dir = Path(cache_dir or DEFAULT_CACHE_DIR)
    models: list[CachedModel] = []
    if not cache_dir.exists() or not cache_dir.is_dir():
        return models
    for entry in sorted(cache_dir.iterdir()):
        if entry.is_dir() and entry.name.startswith("models--"):
            model_id = entry.name[len("models--") :].replace("--", "/")
            size = _dir_size(entry)
            models.append(CachedModel(model_id=model_id, path=str(entry), size_bytes=size))
    return models


def _dir_size(path: Path) -> int:
    """Return total size in bytes of all files under path."""
    total = 0
    for f in path.rglob("*"):
        if f.is_file():
            try:
                total += f.stat().st_size
            except OSError:
                pass
    return total


def format_size(size_bytes: int) -> str:
    """Format byte count as human-readable string (e.g. 12.3 GB)."""
    units = ["B", "KB", "MB", "GB", "TB", "PB"]
    size = float(size_bytes)
    unit_index = 0
    while size >= 1024 and unit_index < len(units) - 1:
        size /= 1024
        unit_index += 1
    if unit_index == 0:
        return f"{int(size)} {units[unit_index]}"
    return f"{size:.1f} {units[unit_index]}"


def format_cache_list(models: list[CachedModel], cache_dir: Path | str | None = None) -> str:
    """Format a list of cached models as human-readable text (mirrors `hf cache list`)."""
    lines: list[str] = []
    lines.append(str(cache_dir or DEFAULT_CACHE_DIR))
    lines.append("")
    lines.append("Models:")
    if not models:
        lines.append("(empty)")
    for model in models:
        lines.append(f"{model.model_id} ({format_size(model.size_bytes)})")
    lines.append("")
    return "\n".join(lines)
