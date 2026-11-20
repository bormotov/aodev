## 1. Implementation and verification

- [x] 1.1 Document the diagnostic result event and its example in the API contract. Regenerate the WebUI API types and verify the contract.
- [x] 1.2 Persist failure and skipped-call diagnostics and publish the attempted call's result before terminal failure. Cover lookup failure, resolved invocation failure, and continuation of the session on a later turn.
- [x] 1.3 Verify producer identity, call linkage and event ordering over HTTP. Run Python lint, conformance and the Python test suite.
