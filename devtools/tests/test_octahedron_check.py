"""Checks for the local octahedron interoperability verifier."""

from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "verify_octahedron.py"
FACES = [
    [0, 2, 4],
    [2, 1, 4],
    [1, 3, 4],
    [3, 0, 4],
    [2, 0, 5],
    [1, 2, 5],
    [3, 1, 5],
    [0, 3, 5],
]


def rotated_vertices(degrees: float = 30.0) -> list[list[float]]:
    angle = math.radians(degrees)
    cosine, sine = math.cos(angle), math.sin(angle)
    reference = [
        [50.0, 0.0, 0.0],
        [-50.0, 0.0, 0.0],
        [0.0, 50.0, 0.0],
        [0.0, -50.0, 0.0],
        [0.0, 0.0, 50.0],
        [0.0, 0.0, -50.0],
    ]
    return [[x * cosine - y * sine, x * sine + y * cosine, z] for x, y, z in reference]


def run_check(evidence: dict, *args: str) -> tuple[int, dict]:
    result = subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        input=json.dumps(evidence),
        text=True,
        capture_output=True,
        check=False,
    )
    return result.returncode, json.loads(result.stdout)


def test_accepts_rotated_reference_octahedron():
    code, result = run_check(
        {"vertices": rotated_vertices(30), "faces": FACES}, "--rotation-z", "30"
    )
    assert code == 0, result
    assert result["ok"] is True
    assert result["vertex_count"] == 6
    assert result["face_count"] == 8
    assert result["edge_count"] == 12
    assert abs(result["volume"] - 500000 / 3) < 1e-6


def test_accepts_rotated_geometry_without_declaring_rotation():
    code, result = run_check({"vertices": rotated_vertices(17), "faces": FACES})
    assert code == 0, result
    assert result["rotation_z"] is None


def test_rejects_wireframe_without_faces():
    code, result = run_check(
        {"vertices": rotated_vertices(), "faces": [], "edges": [[0, 2], [2, 4]]}
    )
    assert code == 1
    assert not result["ok"]
    assert any("faces are required" in error for error in result["errors"])


def test_rejects_missing_face():
    code, result = run_check(
        {"vertices": rotated_vertices(), "faces": FACES[:-1]}, "--rotation-z", "30"
    )
    assert code == 1
    assert not result["ok"]
    assert any("expected 8 triangular faces, found 7" in error for error in result["errors"])
    assert any("every edge must belong to exactly two faces" in error for error in result["errors"])


def test_rejects_unequal_edge():
    vertices = rotated_vertices()
    vertices[0] = [0.0, 0.0, 50.0]
    # Shift one top vertex inward so its edges are shorter than the rest.
    angle = math.radians(30)
    cosine, sine = math.cos(angle), math.sin(angle)
    vertices[0] = [(50 + 10) * cosine, (50 + 10) * sine, 0.0]
    code, result = run_check({"vertices": vertices, "faces": FACES}, "--rotation-z", "30")
    assert code == 1
    assert not result["ok"]
    assert any("every edge must have length" in error for error in result["errors"])


def test_rejects_wrong_rotation_when_declared():
    code, result = run_check(
        {"vertices": rotated_vertices(0), "faces": FACES}, "--rotation-z", "30"
    )
    assert code == 1
    assert not result["ok"]
    assert any("rotated 30 degrees" in error for error in result["errors"])
