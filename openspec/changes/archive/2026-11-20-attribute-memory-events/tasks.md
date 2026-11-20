# Tasks

## 1. API contract and conformance

- [x] 1.1 Update `api/schemas/event.json` and the OpenAPI Event schema to require the shared `author` shape with kind `memory` on `memory.recalled`. Replace the event example, update the conventions with one line covering recall and failure attribution, and align the failure-source descriptions in OpenAPI and `api/schemas/turn.json`. Run `just api-lint` and verify both Event definitions reject a recall with a missing author, wrong kind, or invalid id.
- [x] 1.2 Extend `test_authors_and_participants` in `api/conformance/tests/test_authors.py` to require a recall event with an author of kind `memory` and verify the memory identity is absent from the transcript and participants. Verify through `just conformance-py` after wiring the producer.

## 2. Memory producer and event mapping

- [x] 2.1 Add the core memory author helper, expose the author through the `Memory` protocol, and give `StubMemory` and test doubles stable ids. Attach the author to `MemoryRecalled`. Extend core tests to verify that populated and empty recalls identify the same producer and that recall content stays in the prompt path.
- [x] 2.2 Attribute recall exceptions in the loop using the existing reason, error-kind, and detail mapping. Test that recall failure emits one terminal failure with the memory source, preserves the user message, and does not start model generation. Verify cancellation still propagates.
- [x] 2.3 Serialize the recall author in the HTTP event mapper and reuse the existing failure finalization path. Regenerate affected Python contract models and WebUI contract types as needed. Add a Python API test with injected failing memory and verify the terminal event source, embedded turn source, and fetched turn source agree and retain the existing reason.

## 3. Integration verification

- [ ] 3.1 Run `just api-lint`, `just py-lint`, `just py-test`, and `just conformance-py`. Run `just web-gen-check` and, if generated WebUI types change, run `just web-lint` and `just web-test`.
