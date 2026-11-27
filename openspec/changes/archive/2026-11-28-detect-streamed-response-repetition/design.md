# Design

## Context

See [proposal.md](proposal.md) for the motivation. The Python `AgentLoop` consumes backend chunks in two places. Client mode and tool-free mode use `CompletionAccumulator`, which requires a final `Done`. Native mode separately flushes assistant segments around inline tool callbacks and aborts outstanding callbacks before closing the iterator. Ollama, llama.cpp, and Apple Foundation Models already use streaming adapters. The chunk interface can also represent synthetic deltas emitted after output is available.

The HTTP runner currently appends ordinary assistant messages through the loop and finalizes turns separately. Its SSE log is temporary. Both stores already retain typed assistant generation metadata, and SQLite encodes it in `generation_json`.

## Goals / Non-Goals

- Keep detection in the shared turn loop so CLI and HTTP turns use the same matching and stopping behavior.
- Reuse the current terminal status vocabulary, stream cleanup paths, and message history APIs.
- Keep detection state local to one generation. Lifecycle memory-save completions, prior history, and auxiliary model calls are outside the detector's scope.

## Decisions

### Check the stream where the loop still controls consumption

Mark genuinely incremental text and reasoning deltas at the adapter boundary with an internal flag. Completed-response wrappers and the stub leave the flag unset. This also lets only the `/repeat` conformance fixture opt in while existing deterministic echoes behave as before. A single detector implementation serves both core paths. It resets on a part switch, tool-call chunk, non-incremental output, and new model request. Earlier native segments already committed around tool calls remain available.

Process qualifying chunks in character order and compare consecutive suffix copies over the configured fragment range up to 4096 code points. Use a bounded rolling window of at most `4096 × repeat_count` code points, with a rolling fingerprint or equivalent prefilter for candidate lengths and exact verification of matches. Reject composite units whose primitive period is below the minimum. Check shorter candidates first and verify the earliest matching position within a delta. The full response accumulator remains responsible for the transcript. Scanning whole messages after generation would miss the opportunity to stop the backend, and scanning only chunk ends would make the outcome depend on chunk size.

### Use the normal iterator cleanup and keep the accepted prefix

Retain and publish the portion of the triggering chunk through the last character needed for detection, then exit the chunk loop through its existing `aclosing` scope without consuming `Done`. The native path releases blocked callbacks before iterator shutdown. Confirm that early close releases the Ollama response, stops the llama.cpp worker at a token boundary, and discards an unfinished Apple Foundation Models conversation. Preserve earlier committed tool records and drop pending calls from the incomplete segment. Finalize a partial message directly from accumulated typed parts. The normal completion path continues to require a valid final chunk. Leave unknown final provider metadata unset.

### Commit history and outcome before publication

Use a dedicated core interruption result containing the partial message, trigger step, and guarded append position. Standalone loop use and the CLI persist the message through the ordinary guarded append. For HTTP, hand the result to the runner before appending. The runner uses one store operation to guard the active turn and expected history position, append the message, and record the turn as failed. SQLite should reuse the existing transaction-level append and row encoding logic or extract it if needed. The in-memory store applies both mutations within one non-yielding operation.

Keep `generation.finish_reason` set to `interrupted`, with the structured `generation.interruption` as the durable record. Use the first 80 Unicode code points of a verified fragment at most, preserving its original text. HTTP embeds its turn ID in that record. Once the store commit wins, the runner publishes the same data with the stored message ID in `model.interrupted`, immediately followed by `turn.failed` with reason `repetition_detected` and the agent as the failure source. Finish the post-commit publication as part of terminal handling even if explicit cancellation arrives. The pair uses the terminal notification path, so a previous event-limit failure can still win before the commit. The existing user cancellation path continues to apply when it wins the guarded transition. An append conflict or storage failure uses the existing failure classification. The transcript remains readable even if the process stops after commit and before SSE publication.

The stored interruption lives in generation metadata because that history already has retention and access controls. A separate durable event table would require another history read path and a second record to reconcile. Encoding the outcome solely in a transient SSE event would lose the kind and sample after retention expires.

### Resolve thresholds once at startup

Add `[repetition_detection]` to managed configuration with `min_fragment_length = 128` and `repeat_count = 8`. Thread validated values through server wiring and CLI composition. Use code defaults, normal source precedence, a startup snapshot, managed PATCH with restart semantics, and the existing configuration error reporting. A single installation-level policy provides a tuning point without changing agent requests or persisted agent configuration.

## Risks / Trade-offs

- Exact duplicate long passages can be intentional → Start with eight copies of a 128-code-point unit, reject regrouped short periods, and exercise tables, generated code, lists, and known loops before interpreting the defaults as settled.
- Long normal responses and highly periodic short output can stress candidate checks → Benchmark both with default and maximum settings. Verify that retained detector state is bounded and avoid repeated full comparisons of equivalent short periods.
- Samples can contain generated reasoning or sensitive text → Apply the same access controls as transcript content. Keep samples out of logs and terminal error details.
- Some adapters may delay or buffer output → Exercise actual early-close paths and keep eligibility tied to incremental chunks.

## Migration Plan

Ship the additive v1 schema and regenerate API bindings. Optional interruption data fits the existing SQLite generation JSON and uses the existing turn reason string. Existing rows need no backfill. Omit the new key from writes that have no interruption. The previous decoder passes generation keys directly to its constructor, so rollback after an interruption requires stopping the service, backing up the current database, and stripping only the new interruption key from generation JSON before starting the earlier build. This keeps the partial content and open-string finish reason and removes the structured sample. Remove the new configuration keys from managed files or explicit overrides when reverting to a version that does not recognize them.

## Open Questions

- What threshold values best separate real model loops from intentionally repeated output in practice? Collect representative cases after the first implementation and adjust through configuration as needed.
