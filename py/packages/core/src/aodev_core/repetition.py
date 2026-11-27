"""Bounded exact matching of consecutive repetition in streamed generation.

The detector watches one content part of an incremental model response and
finds the earliest position where a run of ``repeat_count`` adjacent exact
copies completes. Matching is character-exact (case, whitespace and Unicode
code points included), independent of how the caller splits the stream into
deltas, and rejects runs whose shortest repeating unit is shorter than the
configured minimum even when several copies are grouped into a longer period.

State is bounded: at most ``repeat_count * max_fragment_length`` code points
are retained plus index structures over the same span, so a stream of any
length costs bounded memory.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

DEFAULT_MIN_FRAGMENT_LENGTH = 128
DEFAULT_REPEAT_COUNT = 8
FRAGMENT_LENGTH_MIN = 1
FRAGMENT_LENGTH_MAX = 4096
REPEAT_COUNT_MIN = 2
REPEAT_COUNT_MAX = 32
MAX_SAMPLE_CODE_POINTS = 80


def validate_repetition_settings(
    min_fragment_length: object,
    repeat_count: object,
    max_fragment_length: object = FRAGMENT_LENGTH_MAX,
) -> None:
    """Validate detector thresholds, raising ``ValueError`` when out of range."""
    for name, value in (
        ("min_fragment_length", min_fragment_length),
        ("repeat_count", repeat_count),
        ("max_fragment_length", max_fragment_length),
    ):
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"{name} must be an integer")
    if not FRAGMENT_LENGTH_MIN <= int(min_fragment_length) <= FRAGMENT_LENGTH_MAX:
        raise ValueError(
            f"min_fragment_length must be within {FRAGMENT_LENGTH_MIN}..{FRAGMENT_LENGTH_MAX}"
        )
    if not FRAGMENT_LENGTH_MIN <= int(max_fragment_length) <= FRAGMENT_LENGTH_MAX:
        raise ValueError(
            f"max_fragment_length must be within {FRAGMENT_LENGTH_MIN}..{FRAGMENT_LENGTH_MAX}"
        )
    if int(min_fragment_length) > int(max_fragment_length):
        raise ValueError("min_fragment_length must not exceed max_fragment_length")
    if not REPEAT_COUNT_MIN <= int(repeat_count) <= REPEAT_COUNT_MAX:
        raise ValueError(f"repeat_count must be within {REPEAT_COUNT_MIN}..{REPEAT_COUNT_MAX}")


@dataclass(frozen=True, slots=True)
class RepetitionDetection:
    """A completed run of exact copies.

    ``end`` is the exclusive end of the retained text in code points,
    counted from the start of the current part (it restarts after every
    :meth:`RepetitionDetector.reset`). ``sample`` holds at most
    ``MAX_SAMPLE_CODE_POINTS`` code points of one verified copy.
    """

    part: str
    end: int
    sample: str
    unit_length: int

    def __post_init__(self) -> None:
        if not self.part:
            raise ValueError("part is required")
        if self.end < 1:
            raise ValueError("end must be positive")
        if not self.sample:
            raise ValueError("sample is required")
        if self.unit_length < 1:
            raise ValueError("unit_length must be positive")


def _divisors_ascending(value: int) -> list[int]:
    """All positive divisors of ``value`` in ascending order."""
    lower: list[int] = []
    upper: list[int] = []
    divisor = 1
    while divisor * divisor <= value:
        if value % divisor == 0:
            lower.append(divisor)
            paired = value // divisor
            if paired != divisor:
                upper.append(paired)
        divisor += 1
    return lower + sorted(upper)


class RepetitionDetector:
    """Incrementally detects exact repetition in one content part.

    ``feed`` appends an incremental delta for ``part`` and returns the first
    detection, whose ``end`` points at the last code point needed to confirm
    the run: text after that point must be discarded by the caller. A part
    switch, a tool-call chunk, a new completion, or any other boundary ends
    the current run: call :meth:`reset` (or feed a different part name) so
    copies across that boundary never combine.
    """

    def __init__(
        self,
        *,
        min_fragment_length: int = DEFAULT_MIN_FRAGMENT_LENGTH,
        repeat_count: int = DEFAULT_REPEAT_COUNT,
        max_fragment_length: int = FRAGMENT_LENGTH_MAX,
    ) -> None:
        validate_repetition_settings(min_fragment_length, repeat_count, max_fragment_length)
        self._min = int(min_fragment_length)
        self._count = int(repeat_count)
        self._max = int(max_fragment_length)
        self._window = self._count * self._max
        self._part: str | None = None
        self._buffer = ""
        self._start = 0
        self._consumed = 0
        # Per-character positions of recently seen code points, newest last.
        self._positions: dict[str, deque[int]] = {}
        self._position_count = 0
        self._last_index = -1
        # Short distance -> [last index, consecutive matches ending there].
        self._short: dict[int, list[int]] = {}
        # Period -> [last index, consecutive matches ending there].
        self._runs: dict[int, list[int]] = {}
        # Short period whose matches currently cover every reachable candidate.
        self._fast: int | None = None

    # -- public API --------------------------------------------------------

    @property
    def part(self) -> str | None:
        """The part currently watched, or ``None`` before the first feed."""
        return self._part

    @property
    def consumed(self) -> int:
        """Code points fed for the current part since construction or reset."""
        return self._consumed

    @property
    def buffered(self) -> int:
        """Code points of the current part retained for matching."""
        return len(self._buffer)

    @property
    def window(self) -> int:
        """Maximum retained code points (``repeat_count * max_fragment_length``)."""
        return self._window

    def reset(self) -> None:
        """Drop all state: copies across a tool call or new completion never combine."""
        self._begin(None)

    def feed(self, part: str, delta: str) -> RepetitionDetection | None:
        """Append ``delta`` to ``part`` and return the first completed run."""
        if not isinstance(part, str) or not part:
            raise ValueError("part must be a nonempty string")
        if not isinstance(delta, str):
            raise ValueError("delta must be a string")
        if part != self._part:
            self._begin(part)
        if not delta:
            return None

        base = self._consumed
        self._buffer += delta
        for offset, character in enumerate(delta):
            found = self._consume(character, base + offset)
            if found is not None:
                sample, unit_length = found
                return RepetitionDetection(
                    part=part,
                    end=base + offset + 1,
                    sample=sample,
                    unit_length=unit_length,
                )

        self._consumed = base + len(delta)
        if len(self._buffer) > self._window:
            cut = len(self._buffer) - self._window
            self._buffer = self._buffer[cut:]
            self._start += cut
        return None

    # -- internals ---------------------------------------------------------

    def _begin(self, part: str | None) -> None:
        self._part = part
        self._buffer = ""
        self._start = 0
        self._consumed = 0
        self._positions = {}
        self._position_count = 0
        self._last_index = -1
        self._short = {}
        self._runs = {}
        self._fast = None

    def _bucket(self, character: str, index: int, span: int) -> deque[int]:
        """Return the pruned bucket of earlier positions of ``character``."""
        bucket = self._positions.get(character)
        if bucket is None:
            bucket = deque()
            self._positions[character] = bucket
            return bucket
        stale = index - span
        while bucket and bucket[0] < stale:
            self._position_count -= 1
            bucket.popleft()
        if self._position_count > 2 * self._max:
            self._prune_positions(index, span)
        return bucket

    def _prune_positions(self, index: int, span: int) -> None:
        stale = index - span
        for character, bucket in list(self._positions.items()):
            while bucket and bucket[0] < stale:
                bucket.popleft()
            if not bucket:
                del self._positions[character]
        self._position_count = sum(len(bucket) for bucket in self._positions.values())

    def _consume(self, character: str, index: int) -> tuple[str, int] | None:
        """Account for one code point and test every reachable period."""
        min_length = self._min
        count = self._count
        upper = min(self._max, (index + 1) // count)
        span = max(upper, min_length - 1)
        buffer = self._buffer
        relative = index - self._start
        reconstruct = False

        # Fast path: one short period whose match run still covers every
        # candidate period, so no run can qualify until that changes.
        fast = self._fast
        if fast is not None:
            entry = self._short.get(fast)
            if entry is not None and entry[0] == index - 1 and buffer[relative - fast] == character:
                if entry[1] + 1 + fast >= count * upper:
                    entry[0] = index
                    entry[1] = min(entry[1] + 1, self._window)
                    bucket = self._bucket(character, index, span)
                    bucket.append(index)
                    self._position_count += 1
                    self._last_index = index
                    return None
            # The coverage ended: run state kept only for rejections is stale,
            # so candidates are reconstructed once instead of restarted.
            self._fast = None
            reconstruct = True

        bucket = self._bucket(character, index, span)
        best_value = 0
        best_distance = 0
        skip_below = 0
        short = self._short
        runs = self._runs
        # Distances ascend in reverse, so short periods (the fast-path inputs)
        # resolve before the first candidate and the skip threshold is final.
        for previous in reversed(bucket):
            distance = index - previous
            if distance < min_length:
                entry = short.get(distance)
                if entry is not None and entry[0] == index - 1:
                    entry[1] = min(entry[1] + 1, self._window)
                else:
                    entry = [index, 1]
                    short[distance] = entry
                entry[0] = index
                value = entry[1] + distance
                if value > best_value:
                    best_value = value
                    best_distance = distance
                continue
            if not skip_below:
                skip_below = best_value // count + 1
            run = runs.get(distance)
            if run is not None and run[0] == index - 1:
                matches = run[1] + 1
            elif reconstruct or distance > index // count:
                # Either the fast path just lifted or this distance only
                # became trackable now: rebuild the exact count from the
                # retained window instead of assuming a fresh run.
                matches = self._walk(index, distance)
            elif buffer[relative - 1 - distance] != character:
                # Isolated match: a run of one, reconstructed by the walk if
                # a chain ever forms at this distance.
                continue
            else:
                matches = 2
            needed = (count - 1) * distance
            runs[distance] = [index, min(matches, needed)]
            # A run whose period fits under the short-period match can only
            # repeat a shorter unit, so it can never qualify.
            if matches < needed or distance < skip_below:
                continue
            verified = self._verify(index + 1, distance)
            if verified is not None:
                return verified

        bucket.append(index)
        self._position_count += 1
        self._last_index = index

        if best_distance and best_value >= count * upper:
            self._fast = best_distance
        return None

    def _walk(self, index: int, period: int) -> int:
        """Count consecutive matches ending at ``index`` for ``period``."""
        limit = (self._count - 1) * period
        buffer = self._buffer
        start = self._start
        matches = 0
        while matches < limit:
            position = index - matches
            source = position - period
            if source < start or buffer[position - start] != buffer[source - start]:
                break
            matches += 1
        return matches

    def _verify(self, end: int, period: int) -> tuple[str, int] | None:
        """Confirm ``count`` adjacent copies of ``period`` code points."""
        relative_end = end - self._start
        region_start = relative_end - self._count * period
        if region_start < 0:
            return None
        # The run counter guarantees periodicity; re-check the adjacent blocks
        # at C speed so a stale counter can never produce a false detection.
        tail = self._buffer[relative_end - (self._count - 1) * period : relative_end]
        head = self._buffer[region_start : relative_end - period]
        if tail != head:
            return None
        unit = self._buffer[relative_end - period : relative_end]
        for divisor in _divisors_ascending(period):
            if divisor >= self._min:
                break
            if unit[divisor:] == unit[:-divisor]:
                return None
        return unit[:MAX_SAMPLE_CODE_POINTS], period
