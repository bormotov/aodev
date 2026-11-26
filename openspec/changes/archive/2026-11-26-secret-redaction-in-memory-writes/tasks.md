# Tasks

## 1. HTTP contract and conformance

- [x] 1.1 Document `Memory-Redacted-Kinds` on both successful responses of each v2 create and on successful v2 PATCH in `api/openapi.yaml`. Describe when it is present and how to parse it. Run `just api-lint` and confirm the entry schemas and write status codes are preserved.
- [x] 1.2 Add HTTP-only cases to `api/conformance/tests/test_memory.py` using the existing `memory-write-v2` fixture. Cover both create paths, duplicate status and ID after redaction, text PATCH, metadata-only PATCH, and a subsequent v1 read and search. Assert the response carries only detected kinds and sanitized text and that the full secret value is absent. Run these cases against the supporting Python server after wiring the responses.

## 2. Detector and shared write boundary

- [x] 2.1 Add the packaged TOML rule catalog and an `aodev_core` detector. Document the rule fields next to the catalog. Test synthetic positives and nearby negatives for each rule family, overlapping matches, repeated kinds, placeholder stability, long malformed text, an added catalog rule, and invalid catalog data. Verify the built core package includes the catalog and can load it from outside the repository.
- [x] 2.2 Apply redaction in `MemoryService.add` and text `MemoryService.update`. Return per-attempt kinds with the stored record and preserve add's created flag. Document the shared write rule in the repository memory guidance. Use core tests with a recording store to prove that only sanitized text crosses the persistence boundary, failure sends no mutation, and metadata-only updates skip the detector.
- [x] 2.3 Exercise the harness over SQLite with synthetic secrets. Verify that concurrent adds through independent connections reuse one entry when the sanitized text and scope match, and preserve existing scope and deletion behavior. Reopen the store and verify stored text and FTS reflect sanitized adds and updates.

## 3. Runtime write results

- [x] 3.1 Update `memory_add` and `memory_update` to report distinct kinds and tell the agent to use the returned entry. Keep escaped entry rendering and the duplicate flag. Verify the client and native tool paths and lifecycle save flow show safe notices and retain their existing outcomes. Capture memory write diagnostics at debug level on successful and failed writes and assert that matched fixture values are absent.
- [x] 3.2 Forward the per-attempt kinds through all three v2 HTTP handlers and expose the header in CORS. Preserve safe error mapping, generated contract types, and JSON bodies. Run the new Memory conformance cases, cover browser access to the response header with an allowed-origin request, and run `just web-gen-check` after refreshing any affected generated client types.

## 4. Integration verification

- [x] 4.1 Run Python lint and tests and the HTTP conformance suite against an isolated server. Exercise regular CLI and server composition against a shared temporary memory database and confirm redacted entries reach recall and search through the ordinary read paths.
