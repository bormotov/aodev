# Tasks

## 1. HTTP contract and conformance

- [x] 1.1 Extend v1 board and card GET projections in OpenAPI and shared schemas with optional result and output previews. Document limits, order, omission rules and examples in API conventions. Verify unchanged strict writes and run `just api-lint`.
- [x] 1.2 Add HTTP-only conformance cases gated by history, artifact support and preview availability. Compare board and card reads to paged history for empty, exactly three, overflow, sparse outputs, repeated targets and inputs. Verify the Python fixture explicitly exercises both arrays and the access checks.

## 2. Python read projections

- [x] 2.1 Add batched authorized counts and bounded preview selection to store and core interfaces. Test stable ties, older outputs, multiple publications, failure, cancellation, missing summaries, Unicode truncation and bounded query counts across cards.
- [x] 2.2 Map both GET responses through the existing artifact resolver and generated models. Test archived, unavailable, ambiguous and inaccessible targets, disabled capabilities and unchanged agent and mutation payloads. Regenerate system information if affected and verify `just py-lint`, `just py-test` and `just api-lint`.
- [x] 2.3 Run `just conformance-py` with the board history and artifact fixtures and confirm preview assertions ran without skips on the supporting server.

## 3. Shared inline collection controls

- [x] 3.1 Regenerate the WebUI client with `just web-gen` and verify `just web-gen-check`. Test missing preview fields against older count-only responses.
- [x] 3.2 Document Inline collection preview in docs/ui-guidelines.md and both board layouts in docs/web-ui.md. Include separate overflow controls, focus hints, ordering exceptions and wrapping. Run `just docs-memory` and `just docs-memory-check`.
- [x] 3.3 Implement shared label and group controls and adopt them for Sessions in both views. Test zero, three and five sessions, hidden count hints, activity priority, unavailable states and legacy history access.

## 4. Results and navigation

- [x] 4.1 Render sheet and paperclip previews in both card layouts. Test two results with three outputs, either group overflowing alone, both overflowing and input-only links. Assert collapsed cards issue no history requests.
- [x] 4.2 Share lazy history pages across independent text and output disclosures and full Results. Test both + controls open together, closing one leaves the other intact, restoration after full history, sparse pages, retry and focus handling.
- [x] 4.3 Route sheet activation to the exact result and paperclips to the correct host and selector. Test stale results, disabled targets, archive refresh, Back and keyboard operation in both views.
- [x] 4.4 Add browser coverage for the two independent + controls and direct navigation. Inspect narrow session and full project screenshots for grouping and clipping. Run `just web-lint`, `just web-test`, `just web-gen-check` and the affected browser tests.
