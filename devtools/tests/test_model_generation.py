import json
import runpy
import subprocess
from pathlib import Path

from aodev_devtools import ROOT, _generate_model


def test_model_generation_preserves_long_description_and_is_reproducible(tmp_path: Path) -> None:
    description = 'A long "quoted" description with spaces. ' * 6
    schema = tmp_path / "example.json"
    schema.write_text(
        json.dumps(
            {
                "title": "Example",
                "type": "object",
                "properties": {"value": {"type": "string", "description": description}},
            }
        )
    )
    first = tmp_path / "first.py"
    second = tmp_path / "second.py"
    _generate_model(schema, first)
    _generate_model(schema, second)
    assert first.read_text() == second.read_text()
    assert runpy.run_path(str(first))["Example"].model_fields["value"].description == description
    subprocess.run(
        ["ruff", "check", "--config", str(ROOT / "pyproject.toml"), str(first)], check=True
    )
