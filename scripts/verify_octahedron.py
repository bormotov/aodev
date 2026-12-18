#!/usr/bin/env python3
"""Verify octahedron geometry evidence produced by local MCP application checks.

Input is JSON with ``vertices`` (an array of six ``[x, y, z]`` coordinates) and
``faces`` (eight oriented triangles given as three vertex indices). The model
must be a centered regular octahedron with vertices at radius 50, edge length
50 * sqrt(2), eight closed triangular faces and volume 500000 / 3. Geometry is
checked with rotation-invariant measurements; pass ``--rotation-z`` to also
match the vertices against the reference rotated about Z by that many degrees.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from typing import Any

RADIUS = 50.0
SIDE = RADIUS * math.sqrt(2.0)
EXPECTED_VOLUME = 500000.0 / 3.0
REFERENCE_VERTICES = (
    (RADIUS, 0.0, 0.0),
    (-RADIUS, 0.0, 0.0),
    (0.0, RADIUS, 0.0),
    (0.0, -RADIUS, 0.0),
    (0.0, 0.0, RADIUS),
    (0.0, 0.0, -RADIUS),
)


def _finite_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _distance(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b, strict=True)))


def _sub(a: tuple[float, ...], b: tuple[float, ...]) -> tuple[float, ...]:
    return tuple(x - y for x, y in zip(a, b, strict=True))


def _cross(a: tuple[float, ...], b: tuple[float, ...]) -> tuple[float, float, float]:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _dot(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def _rotate_z(vertex: tuple[float, ...], degrees: float) -> tuple[float, float, float]:
    angle = math.radians(degrees)
    cosine, sine = math.cos(angle), math.sin(angle)
    x, y, z = vertex
    return (x * cosine - y * sine, x * sine + y * cosine, z)


def _match_vertices(
    vertices: list[tuple[float, float, float]],
    expected: tuple[tuple[float, float, float], ...],
    tolerance: float,
) -> bool:
    remaining = list(vertices)
    for target in expected:
        match = next(
            (
                index
                for index, vertex in enumerate(remaining)
                if _distance(vertex, target) <= tolerance
            ),
            None,
        )
        if match is None:
            return False
        remaining.pop(match)
    return not remaining


def verify(
    data: Any,
    *,
    tolerance: float = 0.01,
    volume_relative_tolerance: float = 0.001,
    rotation_z: float | None = None,
) -> dict[str, Any]:
    errors: list[str] = []
    if not isinstance(data, dict):
        return {"ok": False, "errors": ["evidence must be a JSON object"]}

    raw_vertices = data.get("vertices")
    raw_faces = data.get("faces")
    if not isinstance(raw_vertices, list) or len(raw_vertices) != 6:
        errors.append("expected exactly six vertices")
        raw_vertices = raw_vertices if isinstance(raw_vertices, list) else []
    vertices: list[tuple[float, float, float]] = []
    for index, vertex in enumerate(raw_vertices):
        if (
            not isinstance(vertex, (list, tuple))
            or len(vertex) != 3
            or not all(_finite_number(value) for value in vertex)
        ):
            errors.append(f"vertex {index} must contain three finite numbers")
            continue
        vertices.append((float(vertex[0]), float(vertex[1]), float(vertex[2])))
    if (
        len({tuple(round(value, 9) for value in vertex) for vertex in vertices}) != 6
        and len(vertices) == 6
    ):
        errors.append("expected six distinct vertex positions")

    if not isinstance(raw_faces, list) or not raw_faces:
        errors.append("faces are required; a wireframe or outline is not a solid")
        raw_faces = []
    faces: list[tuple[int, int, int]] = []
    for index, face in enumerate(raw_faces):
        if not isinstance(face, (list, tuple)) or len(face) != 3:
            errors.append(f"face {index} must be a triangle")
            continue
        if any(type(item) is not int for item in face) or len(set(face)) != 3:
            errors.append(f"face {index} must reference three distinct integer vertices")
            continue
        if any(item < 0 or item >= len(vertices) for item in face):
            errors.append(f"face {index} references an unknown vertex")
            continue
        faces.append((face[0], face[1], face[2]))

    edge_use: Counter[tuple[int, int]] = Counter()
    directed: Counter[tuple[int, int]] = Counter()
    valid_faces: list[tuple[int, int, int]] = []
    for face in faces:
        a, b, c = face
        if len({a, b, c}) != 3:
            continue
        valid_faces.append(face)
        for start, end in ((a, b), (b, c), (c, a)):
            edge_use[tuple(sorted((start, end)))] += 1
            directed[(start, end)] += 1

    if len(valid_faces) != 8:
        errors.append(f"expected 8 triangular faces, found {len(valid_faces)}")
    if len(edge_use) != 12:
        errors.append(f"expected 12 edges derived from faces, found {len(edge_use)}")
    if any(count != 2 for count in edge_use.values()):
        errors.append("every edge must belong to exactly two faces")
    if any(directed[(a, b)] != 1 or directed[(b, a)] != 1 for a, b in edge_use):
        errors.append("faces must be consistently oriented around every edge")

    edge_lengths = [
        _distance(vertices[a], vertices[b])
        for a, b in sorted(edge_use)
        if a < len(vertices) and b < len(vertices)
    ]
    if edge_lengths:
        min_edge, max_edge = min(edge_lengths), max(edge_lengths)
        if any(abs(length - SIDE) > tolerance for length in edge_lengths):
            errors.append(
                f"every edge must have length 50*sqrt(2) ~= {SIDE:.6f} within {tolerance:g}"
            )
    else:
        min_edge = max_edge = 0.0

    if len(vertices) == 6:
        center = tuple(sum(vertex[axis] for vertex in vertices) / 6.0 for axis in range(3))
        if _distance(center, (0.0, 0.0, 0.0)) > tolerance:
            errors.append("the octahedron must be centered at the origin")
        radii = [_distance(vertex, (0.0, 0.0, 0.0)) for vertex in vertices]
        if any(abs(radius - RADIUS) > tolerance for radius in radii):
            errors.append(
                f"every vertex must be at radius {RADIUS:g} from the origin within {tolerance:g}"
            )

    volume = 0.0
    if len(valid_faces) == 8 and len(vertices) == 6:
        signed = 0.0
        for a, b, c in valid_faces:
            signed += _dot(vertices[a], _cross(vertices[b], vertices[c])) / 6.0
        volume = abs(signed)
        if abs(volume - EXPECTED_VOLUME) > volume_relative_tolerance * EXPECTED_VOLUME:
            errors.append(
                f"volume must be 500000/3 ~= {EXPECTED_VOLUME:.6f} within "
                f"{volume_relative_tolerance:.6g} relative"
            )

    if rotation_z is not None and len(vertices) == 6:
        expected = tuple(_rotate_z(vertex, rotation_z) for vertex in REFERENCE_VERTICES)
        if not _match_vertices(vertices, expected, tolerance):
            errors.append(
                "vertices do not match the reference octahedron rotated "
                f"{rotation_z:g} degrees around Z"
            )

    return {
        "ok": not errors,
        "errors": errors,
        "vertex_count": len(vertices),
        "face_count": len(valid_faces),
        "edge_count": len(edge_use),
        "edge_length": {"expected": SIDE, "min": min_edge, "max": max_edge},
        "volume": volume,
        "expected_volume": EXPECTED_VOLUME,
        "tolerance": tolerance,
        "volume_relative_tolerance": volume_relative_tolerance,
        "rotation_z": rotation_z,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", nargs="?", help="JSON evidence file; omit to read stdin")
    parser.add_argument("--tolerance", type=float, default=0.01)
    parser.add_argument("--volume-relative-tolerance", type=float, default=0.001)
    parser.add_argument("--rotation-z", type=float)
    args = parser.parse_args(argv)
    if args.tolerance < 0 or args.volume_relative_tolerance < 0:
        parser.error("tolerances must be non-negative")
    try:
        if args.evidence:
            with open(args.evidence, encoding="utf-8") as stream:
                data = json.load(stream)
        else:
            data = json.load(sys.stdin)
    except (OSError, json.JSONDecodeError) as error:
        print(json.dumps({"ok": False, "errors": [f"invalid evidence: {error}"]}, indent=2))
        return 2
    result = verify(
        data,
        tolerance=args.tolerance,
        volume_relative_tolerance=args.volume_relative_tolerance,
        rotation_z=args.rotation_z,
    )
    print(json.dumps(result, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
