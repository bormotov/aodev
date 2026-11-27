# Detector exercise: outcomes, time and memory

Recorded for task 5.2 to support tuning the two thresholds. Reproduce with:

```sh
uv run python scripts/bench_repetition.py
```

## Method

- Samples are deterministic (seeded) and cover the representative categories:
  a long markdown table, generated code, a long list, prose, highly periodic
  short output, and recorded-style exact loops of a paragraph, a list block, a
  code block, and a 4096-code-point unit.
- Two threshold profiles: **default** (`min_fragment_length = 128`,
  `repeat_count = 8`) and **maximum** (`4096`, `32`).
- Text is fed through `aodev_core.repetition.RepetitionDetector` in
  64-code-point deltas on one content part.
- Time is wall-clock around the whole feed; peak memory is a second pass under
  `tracemalloc` (default profile only; the input text exists before tracing
  starts, so peaks reflect detector state and per-feed temporaries).
- Absolute numbers are indicative (CPython 3.12, Apple Silicon); the relative
  outcomes and ratios are what inform tuning.

## Results

| sample | chars | profile | detection end | seconds | kchars/s | peak KiB | window KiB |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| table 4k rows | 246972 | default | none | 6.342 | 39 | 837.5 | 32 |
| table 4k rows | 246972 | maximum | none | 7.504 | 33 | - | 128 |
| code 4k lines | 480040 | default | none | 13.081 | 37 | 833.1 | 32 |
| code 4k lines | 480040 | maximum | none | 13.025 | 37 | - | 128 |
| list 4k items | 219555 | default | none | 5.133 | 43 | 874.5 | 32 |
| list 4k items | 219555 | maximum | none | 6.484 | 34 | - | 128 |
| prose 40k words | 275318 | default | none | 7.770 | 35 | 326.3 | 32 |
| prose 40k words | 275318 | maximum | none | 11.435 | 24 | - | 128 |
| short period '* ' | 100000 | default | none | 0.042 | 2375 | 227.4 | 32 |
| short period '* ' | 100000 | maximum | none | 0.044 | 2282 | - | 128 |
| short period 'the ' | 160000 | default | none | 0.069 | 2333 | 228.9 | 32 |
| short period 'the ' | 160000 | maximum | none | 0.070 | 2299 | - | 128 |
| loop paragraph x40 | 8680 | default | 1736 | 0.002 | 4103 | 51.3 | 32 |
| loop paragraph x40 | 8680 | maximum | none | 0.003 | 2513 | - | 128 |
| loop list block x40 | 33360 | default | 6672 | 0.019 | 1731 | 111.3 | 32 |
| loop list block x40 | 33360 | maximum | none | 0.015 | 2201 | - | 128 |
| loop code block x40 | 36480 | default | 7296 | 0.030 | 1234 | 190.7 | 32 |
| loop code block x40 | 36480 | maximum | none | 0.018 | 1999 | - | 128 |
| loop long unit x40 | 163840 | default | 32768 | 0.517 | 317 | 357.8 | 32 |
| loop long unit x40 | 163840 | maximum | 131072 | 5.423 | 30 | - | 128 |

`detection end` is the exclusive code-point offset where the stream was cut;
`none` means the sample ran to completion normally.

## Outcomes

1. **Ordinary structured output completes.** Long tables, generated code,
   lists, and prose produced no detection under either profile. The proposed
   defaults did not misfire on any representative long output.
2. **Short-period output is rejected by design.** Runs of `* ` (period 2) and
   `the ` (period 4) never qualify under either profile, because grouping
   copies of a sub-minimum unit does not make a run eligible. They are also
   the cheapest case (~2300 kchars/s): the short-period fast path covers them.
3. **Exact loops stop at the configured point.** The paragraph, list-block, and
   code-block loops were cut at exactly eight copies under defaults (offsets
   1736, 6672, 7296). The 4096-code-point unit tripped both profiles: 8 copies
   under defaults (32768) and 32 under maximums (131072).
4. **Units shorter than the profile minimum are not stopped.** Under maximum
   settings the 217-912-code-point loop units are below `min_fragment_length =
   4096`, so they run to completion. That is the intended trade: raising the
   minimum reduces false positives and loses sensitivity to shorter loops.
5. **Throughput.** After the single-pass rewrite (short periods resolved before
   candidates, isolated matches kept out of run state, one reversed bucket
   pass), aperiodic streams run at 35-43 kchars/s under defaults and 24-37
   under maximums; the previous implementation managed 8-13 kchars/s under
   defaults. A typical 4K-character turn therefore costs roughly 100 ms of
   detector time spread across its deltas, and a 32K-character stream about
   0.9 s — small next to generation time, and per-delta cost scales with delta
   size rather than stream length. Short-period streams stay ~2300 kchars/s.
6. **Memory is bounded.** Peak traced memory stayed between 0.3 and 0.9 MiB
   with a 32 KiB retention window under defaults. Retained state is bounded by
   `repeat_count * max_fragment_length` code points plus indexes over the same
   span, independent of stream length.

## Tuning notes

- The proposed defaults (128 / 8) stopped every constructed exact loop of a
  unit of at least 128 code points while leaving all representative
  structured output untouched — they remain a sound starting point.
- Maximum settings (4096 / 32) only stop loops of very long units; they are
  appropriate for installations that observe intentional long repeats.
- Token-level loops whose repeated unit is shorter than 128 code points (for
  example a short phrase repeated verbatim) are intentionally not stopped by
  either profile. If field data shows those dominate, the lever is lowering
  `min_fragment_length` (range 1-4096) rather than the repeat count; these
  samples do not justify moving the default yet.
- Detector cost grows with the number of same-character positions inside the
  retained span, so `min_fragment_length` also affects speed at the extremes:
  the maximum profile's larger short-period span is why it is not faster than
  defaults on aperiodic text.
