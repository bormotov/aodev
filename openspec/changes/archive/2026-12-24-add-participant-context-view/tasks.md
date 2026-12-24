# Tasks

## 1. Participant view

 - [x] 1.1 Capture existing single-agent requests in core attribution and inference mapping tests before moving logic. Verify serialized prompt bytes, cache controls and affinity across initial, follow-up and compacted turns.
 - [x] 1.2 Implement the immutable log snapshot and `view(log, participant)` in Python core with source positions. Test the same synthetic log from A, B and A again, checking visibility, speaker labels, unchanged source records, system content and cross-session input.
 - [x] 1.3 Normalize tool batches and incoming roles. Verify provider mappings with interleaved input, mixed text and calls, reused IDs across agents, missing results and orphan results.

## 2. Generation and accounting

 - [x] 2.1 Route initial requests, tool continuations, resume and native retry through the view. Remove duplicate history rendering from the loop. Run the baseline tests and verify fresh results remain available while historical skill and system-information results use placeholders.
 - [x] 2.2 Ensure all history-based prompt counts use projected messages. Test inclusion of labels, exclusion of private activity and unchanged provider usage, including absent counts.

## 3. Compaction

 - [x] 3.1 Use the view for summary input and size comparisons in compaction planning. Extend test_compaction.py to check foreign private markers, unchanged single-agent thresholds, repeated compaction and missing boundaries.
 - [x] 3.2 Preserve original boundary IDs, exchange integrity and memory coverage when projected lengths differ. Run core and server session compaction tests and verify replay includes one escaped summary and the correct suffix.

## 4. Integration checks

 - [x] 4.1 Run `just py-lint` and `just py-test` from the repository root and verify both pass.
 - [x] 4.2 Run `openspec validate add-participant-context-view --strict` and verify the change passes without warnings.
