#!/usr/bin/env python3
"""Exercise the streamed repetition detector on representative model output.

Run from the repository root (the workspace virtualenv provides aodev-core):

    uv run python scripts/bench_repetition.py

Feeds deterministic samples through :class:`aodev_core.repetition.RepetitionDetector`
in 64-code-point deltas and reports, per sample and per threshold profile, the
detected end position (or none), elapsed time, throughput and peak traced
memory. The results feed the tuning notes in
``openspec/changes/detect-streamed-response-repetition/benchmarks.md``.
"""

from __future__ import annotations

import random
import time
import tracemalloc

from aodev_core.repetition import (
    DEFAULT_MIN_FRAGMENT_LENGTH,
    DEFAULT_REPEAT_COUNT,
    FRAGMENT_LENGTH_MAX,
    REPEAT_COUNT_MAX,
    RepetitionDetection,
    RepetitionDetector,
)

CHUNK = 64

PROFILES = {
    "default": (DEFAULT_MIN_FRAGMENT_LENGTH, DEFAULT_REPEAT_COUNT),
    "maximum": (FRAGMENT_LENGTH_MAX, REPEAT_COUNT_MAX),
}


def _table(rows: int) -> str:
    header = "| id | component | status | owner | updated |\n| --- | --- | --- | --- | --- |\n"
    body = "".join(
        f"| {index} | service-{index % 97:02d} | {'ok' if index % 3 else 'degraded'} "
        f"| team-{index % 13:02d} | 2026-11-{index % 28 + 1:02d}T0{index % 10}:00:00Z |\n"
        for index in range(rows)
    )
    return header + body


def _code(lines: int) -> str:
    body = "".join(
        f"def handler_{index}(payload, *, retry={index % 4}):\n"
        f"    value = payload.get('field-{index % 23}', 0)\n"
        f"    return value * {index % 7 + 1} + retry  # step {index}\n\n"
        for index in range(lines)
    )
    return body


def _list(items: int) -> str:
    return "".join(
        f"- item {index}: resolve dependency {index % 41} and rebuild cache {index % 17}\n"
        for index in range(items)
    )


def _prose(words: int, seed: int = 20261128) -> str:
    rng = random.Random(seed)
    vocabulary = (
        "the service caches rebuilt results before the scheduler retries the "
        "request while operators inspect the trace".split()
    )
    return " ".join(rng.choice(vocabulary) for _ in range(words)) + "."


def _paragraph() -> str:
    return (
        "First the operator inspects the failing trace and notes the retry counter, "
        "then the scheduler rebuilds the cache entry from the recorded snapshot, "
        "and finally the service replays the request against the warm replica. "
    )


def _looped(block: str, copies: int) -> str:
    return block * copies


SAMPLES: dict[str, str] = {
    # Ordinary structured output that must complete normally.
    "table 4k rows": _table(4000),
    "code 4k lines": _code(4000),
    "list 4k items": _list(4000),
    "prose 40k words": _prose(40_000),
    # Highly periodic short output: rejected by design at both profiles.
    "short period '* '": "* " * 50_000,
    "short period 'the '": "the " * 40_000,
    # Recorded-style model loops: exact duplicates of a long passage. The long
    # unit is exactly 4096 code points, the largest supported period, so it
    # trips the maximum profile as well as the default one.
    "loop paragraph x40": _looped(_paragraph(), 40),
    "loop list block x40": _looped(_list(16), 40),
    "loop code block x40": _looped(_code(8), 40),
    "loop long unit x40": _looped(_prose(700, seed=99)[:4096], 40),
}


def run(
    text: str, *, min_fragment_length: int, repeat_count: int, measure_memory: bool = True
) -> tuple[RepetitionDetection | None, float, float, int]:
    """Feed ``text`` in fixed deltas; return detection, seconds, peak KiB, window."""

    def pass_through() -> RepetitionDetection | None:
        detector = RepetitionDetector(
            min_fragment_length=min_fragment_length, repeat_count=repeat_count
        )
        detection = None
        for index in range(0, len(text), CHUNK):
            detection = detector.feed("text", text[index : index + CHUNK])
            if detection is not None:
                break
        return detection

    started = time.perf_counter()
    detection = pass_through()
    elapsed = time.perf_counter() - started

    peak = 0.0
    window = repeat_count * FRAGMENT_LENGTH_MAX
    if measure_memory:
        tracemalloc.start()
        detector = RepetitionDetector(
            min_fragment_length=min_fragment_length, repeat_count=repeat_count
        )
        for index in range(0, len(text), CHUNK):
            if detector.feed("text", text[index : index + CHUNK]) is not None:
                break
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        peak /= 1024
        window = detector.window
    return detection, elapsed, peak, window


def main() -> None:
    print(
        "| sample | chars | profile | detection end | seconds | kchars/s | peak KiB | window KiB |"
    )
    print("| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |")
    for name, text in SAMPLES.items():
        for profile, (min_fragment_length, repeat_count) in PROFILES.items():
            detection, elapsed, peak, window = run(
                text,
                min_fragment_length=min_fragment_length,
                repeat_count=repeat_count,
                measure_memory=profile == "default",
            )
            throughput = len(text) / elapsed / 1000 if elapsed else float("inf")
            outcome = str(detection.end) if detection is not None else "none"
            peak_text = f"{peak:.1f}" if peak else "-"
            print(
                f"| {name} | {len(text)} | {profile} | {outcome} "
                f"| {elapsed:.3f} | {throughput:.0f} | {peak_text} | {window // 1024} |"
            )


if __name__ == "__main__":
    main()
