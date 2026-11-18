# Tasks

## 1. Decode llama.cpp responses

- [x] 1.1 Assemble structured call fragments in the llama.cpp adapter and validate complete calls at the terminal boundary. Test mapping and JSON argument forms, interleaved indices, generated and provider IDs, malformed data, cancellation, and existing text streaming.
- [x] 1.2 Decode Gemma 4 frames using the active template and advertised-tool context. Test markers split across deltas, argument escaping, surrounding text, gating, repeated calls, both representations, and incomplete frames. Document the supported model/template and `supports_tools` behavior alongside the llama.cpp configuration example.

## 2. Continue the turn with the tool result

- [x] 2.1 Verify serialization of assistant calls and tool messages against the active template and adjust the adapter mapping where required. Test that the second completion request carries the result, name and call association in the expected wire format.
- [x] 2.2 Run a deterministic HTTP integration test using the real llama.cpp adapter with scripted model deltas and a temporary workspace. Verify one `tool.called` and one `tool.returned`, the stored transcript, display text without the frame, the next completion request and the final response. Verify a malformed completion fails without dispatch.

## 3. Verify the integrated result

- [x] 3.1 Run Python lint and tests and the existing HTTP conformance suite. Run a configured Gemma 4 smoke test with a temporary workspace containing a known fixture and verify the trace from model call through tool result to final reply.
