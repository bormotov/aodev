"""Bounded exact matching of streamed repetition (task 2.1).

Covers the configured minimum and repeat count, the maximum period,
Unicode code-point counting, rechunking and within-chunk cutoff, rejection
of regrouped short periods and near matches, resets across part, tool-call
and completion boundaries, and the retained-state bound.
"""

from __future__ import annotations

import random

import pytest
from aodev_core.repetition import (
    FRAGMENT_LENGTH_MAX,
    MAX_SAMPLE_CODE_POINTS,
    RepetitionDetection,
    RepetitionDetector,
    validate_repetition_settings,
)

ALPHABET = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 .,;:"


def make_unit(length: int, seed: int = 20261127) -> str:
    """A random-looking fragment; deterministic across runs."""
    rng = random.Random(seed)
    return "".join(rng.choice(ALPHABET) for _ in range(length))


def feed_all(
    detector: RepetitionDetector, part: str, chunks: list[str]
) -> RepetitionDetection | None:
    for chunk in chunks:
        detection = detector.feed(part, chunk)
        if detection is not None:
            return detection
    return None


def chunked(text: str, size: int) -> list[str]:
    return [text[index : index + size] for index in range(0, len(text), size)]


# -- configured thresholds -------------------------------------------------


def test_detects_the_configured_run() -> None:
    unit = make_unit(128)
    detection = RepetitionDetector().feed("text", unit * 8)

    assert detection is not None
    assert detection.part == "text"
    assert detection.end == 128 * 8
    assert detection.unit_length == 128
    assert detection.sample == unit[:MAX_SAMPLE_CODE_POINTS]
    assert len(detection.sample) == MAX_SAMPLE_CODE_POINTS


def test_one_copy_short_is_not_detected() -> None:
    unit = make_unit(128)
    detector = RepetitionDetector()

    assert detector.feed("text", unit * 7) is None
    detection = detector.feed("text", unit)
    assert detection is not None
    assert detection.end == 128 * 8


def test_unit_below_the_minimum_never_qualifies() -> None:
    assert RepetitionDetector().feed("text", make_unit(127) * 20) is None


def test_repeat_count_boundary() -> None:
    unit = make_unit(64, seed=11)
    detector = RepetitionDetector(min_fragment_length=8, repeat_count=3)

    assert detector.feed("text", unit) is None
    assert detector.feed("text", unit) is None
    detection = detector.feed("text", unit)
    assert detection is not None
    assert detection.end == 64 * 3
    assert detection.unit_length == 64


def test_configured_minimum_and_count_are_used() -> None:
    unit = "abcd"
    detector = RepetitionDetector(min_fragment_length=4, repeat_count=5)

    assert feed_all(detector, "text", [unit * 4]) is None
    detection = detector.feed("text", unit)
    assert detection is not None
    assert detection.end == 20
    assert detection.unit_length == 4
    assert detection.sample == "abcd"


# -- maximum period --------------------------------------------------------


def test_period_at_the_maximum_is_supported() -> None:
    unit = make_unit(FRAGMENT_LENGTH_MAX, seed=1)
    detection = RepetitionDetector().feed("text", unit * 8)

    assert detection is not None
    assert detection.end == FRAGMENT_LENGTH_MAX * 8
    assert detection.unit_length == FRAGMENT_LENGTH_MAX


def test_period_above_the_maximum_is_ignored() -> None:
    unit = make_unit(FRAGMENT_LENGTH_MAX + 1, seed=2)
    assert RepetitionDetector().feed("text", unit * 8) is None


# -- Unicode ---------------------------------------------------------------


def test_detection_counts_unicode_code_points() -> None:
    unit = "".join(chr(0x1F300 + offset) for offset in range(128))
    detection = RepetitionDetector().feed("text", unit * 8)

    assert detection is not None
    assert detection.end == 128 * 8
    assert detection.sample == unit[:MAX_SAMPLE_CODE_POINTS]
    assert len(detection.sample) == MAX_SAMPLE_CODE_POINTS


def test_case_and_whitespace_are_significant() -> None:
    unit = make_unit(128, seed=9)
    case_flipped = unit[:50] + unit[50].swapcase() + unit[51:]
    spaced = unit[:10] + " " + unit[11:]

    assert RepetitionDetector().feed("text", unit * 5 + case_flipped + unit * 5) is None
    assert RepetitionDetector().feed("text", unit * 5 + spaced + unit * 5) is None


# -- chunking --------------------------------------------------------------


def test_rechunking_yields_the_same_detection() -> None:
    unit = make_unit(128, seed=3)
    text = unit * 8 + "text after the run"
    whole = RepetitionDetector().feed("text", text)
    character_by_character = feed_all(RepetitionDetector(), "text", list(text))
    by_sevens = feed_all(RepetitionDetector(), "text", chunked(text, 7))

    rng = random.Random(5)
    pieces: list[str] = []
    index = 0
    while index < len(text):
        size = rng.randint(1, 50)
        pieces.append(text[index : index + size])
        index += size
    random_chunks = feed_all(RepetitionDetector(), "text", pieces)

    assert whole is not None
    assert whole == character_by_character == by_sevens == random_chunks
    assert whole.end == 128 * 8


def test_detection_ends_at_the_closing_character_inside_one_chunk() -> None:
    unit = make_unit(128, seed=4)
    text = unit * 8 + "trailing text after the cutoff"
    detection = RepetitionDetector().feed("text", text)

    assert detection is not None
    assert detection.end == 128 * 8
    assert text[: detection.end] == unit * 8


def test_only_the_first_run_is_reported() -> None:
    unit = make_unit(128, seed=6)
    detection = RepetitionDetector().feed("text", unit * 16)

    assert detection is not None
    assert detection.end == 128 * 8


# -- rejected runs ---------------------------------------------------------


def test_short_period_cannot_be_grouped_to_qualify() -> None:
    assert RepetitionDetector().feed("text", make_unit(32) * 64) is None
    assert RepetitionDetector().feed("text", make_unit(100, seed=5) * 64) is None


def test_near_match_does_not_complete_the_run() -> None:
    unit = make_unit(128, seed=8)
    corrupted = unit[:64] + ("a" if unit[64] != "a" else "b") + unit[65:]

    assert RepetitionDetector().feed("text", unit * 5 + corrupted + unit * 5) is None


def test_separating_text_ends_the_run() -> None:
    unit = make_unit(128, seed=9)
    assert RepetitionDetector().feed("text", unit * 4 + "###" + unit * 4) is None


def test_structured_output_completes_normally() -> None:
    table = "".join(f"| row {i:04d} | value {i * 7:06d} |\n" for i in range(200))
    listing = "".join(f"- item {i:05d}: description {i * 13:06d}\n" for i in range(300))
    code = "".join(f"    value_{i:04d} = compute({i * 3})\n" for i in range(300))

    assert RepetitionDetector().feed("text", table) is None
    assert RepetitionDetector().feed("reasoning", listing) is None
    assert RepetitionDetector().feed("text", code) is None


def test_completed_response_is_skipped_by_the_caller() -> None:
    """Adapters expose no incremental flag for completed output; the caller
    simply never feeds it. The detector therefore sees nothing."""
    detector = RepetitionDetector()
    assert detector.consumed == 0
    assert detector.feed("text", "") is None


# -- boundaries ------------------------------------------------------------


def test_part_switch_ends_the_run() -> None:
    unit = make_unit(128, seed=10)
    detector = RepetitionDetector()

    assert detector.feed("text", unit * 6) is None
    assert detector.feed("reasoning", unit * 6) is None
    assert detector.part == "reasoning"
    assert detector.consumed == 128 * 6

    detection = detector.feed("reasoning", unit * 2)
    assert detection is not None
    assert detection.end == 128 * 8


def test_reset_ends_the_run_like_a_tool_call_boundary() -> None:
    unit = make_unit(128, seed=12)
    detector = RepetitionDetector()

    assert detector.feed("text", unit * 6) is None
    detector.reset()
    assert detector.part is None
    assert detector.consumed == 0

    assert detector.feed("text", unit * 6) is None
    detection = detector.feed("text", unit * 2)
    assert detection is not None
    assert detection.end == 128 * 8


def test_reset_between_completions_does_not_combine_copies() -> None:
    unit = make_unit(128, seed=13)
    detector = RepetitionDetector()

    assert detector.feed("text", unit * 4) is None
    detector.reset()  # a new model request starts a fresh completion
    assert detector.feed("text", unit * 4) is None


def test_empty_delta_is_a_no_op() -> None:
    detector = RepetitionDetector()
    assert detector.feed("text", "") is None
    assert detector.part == "text"
    assert detector.consumed == 0


def test_invalid_feed_arguments_raise() -> None:
    detector = RepetitionDetector()
    with pytest.raises(ValueError):
        detector.feed("", "text")
    with pytest.raises(ValueError):
        detector.feed("text", None)  # type: ignore[arg-type]


# -- validation and bounds -------------------------------------------------


@pytest.mark.parametrize(
    "kwargs",
    [
        {"min_fragment_length": 0},
        {"min_fragment_length": FRAGMENT_LENGTH_MAX + 1},
        {"min_fragment_length": True},
        {"min_fragment_length": "128"},
        {"repeat_count": 1},
        {"repeat_count": 33},
        {"repeat_count": 8.0},
        {"max_fragment_length": FRAGMENT_LENGTH_MAX + 1},
        {"min_fragment_length": 2048, "max_fragment_length": 1024},
    ],
)
def test_invalid_settings_raise_value_error(kwargs: dict) -> None:
    with pytest.raises(ValueError):
        RepetitionDetector(**kwargs)
    with pytest.raises(ValueError):
        validate_repetition_settings(
            kwargs.get("min_fragment_length", 128),
            kwargs.get("repeat_count", 8),
            kwargs.get("max_fragment_length", FRAGMENT_LENGTH_MAX),
        )


def test_retained_state_stays_bounded() -> None:
    detector = RepetitionDetector()
    text = "".join(make_unit(500, seed=seed) for seed in range(60))

    assert feed_all(detector, "text", chunked(text, 97)) is None
    assert detector.consumed == len(text)
    assert detector.buffered <= detector.window
    assert detector.window == 8 * FRAGMENT_LENGTH_MAX


def test_detection_result_rejects_empty_fields() -> None:
    with pytest.raises(ValueError):
        RepetitionDetection(part="", end=1, sample="x", unit_length=1)
    with pytest.raises(ValueError):
        RepetitionDetection(part="text", end=0, sample="x", unit_length=1)
    with pytest.raises(ValueError):
        RepetitionDetection(part="text", end=1, sample="", unit_length=1)
    with pytest.raises(ValueError):
        RepetitionDetection(part="text", end=1, sample="x", unit_length=0)
