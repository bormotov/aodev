# Tasks

## 1. Contract and Agent opt-in

- [x] 1.1 Add `agent-system-information` and the optional strict boolean to the v1 Agent schemas. Regenerate server and WebUI models, then verify the contract and generated WebUI files with `just api-lint` and `just web-gen-check`.
- [x] 1.2 Implement the Agent field across the domain, both stores, and existing create, read, and patch handlers. Verify older records, reopening, update omission, explicit false, and atomic rejection of invalid values in storage, HTTP, and capability-gated conformance tests.
- [x] 1.3 Add the capability-gated Agent form toggle. Verify create and edit defaults, enabling and disabling, and submission against servers without the capability in the Agent form tests.

## 2. Scoped data sources

- [x] 2.1 Build the session-bound inspection context and scoped Agent, workspace, project, and Skill readers. Test direct and paginated reads across two workspaces, global Agents with foreign attachments, session project fallbacks, and same-name Skill origin and visibility.
- [x] 2.2 Add safe integration, capability, backend, and model-catalog projections through the existing read services. Test status mapping, exact safe model IDs, deadline and error handling, and the absence of provider calls until explicit model discovery.
- [x] 2.3 Generate the installed description projection from the API and managed option definitions. Add scoped effective configuration and the relationship and edit-location mapping. Verify installed metadata availability, WebUI route and editor parity, exclusion of foreign roots, and effective values after a staged edit and restart.
- [x] 2.4 Add aggregate-only contextual memory statistics using the recall eligibility predicate. Test total and per-scope counts for global, workspace, project, Agent, and user bindings, including soft-deleted and foreign rows.

## 3. Tool composition and safe results

- [x] 3.1 Implement the six tools with strict arguments, authenticated query-bound continuations, deterministic ordering, and encoded byte limits. Test cursor mismatch and tampering, pagination with large records, and continuation or restart for oversized or changed text.
- [x] 3.2 Apply explicit output-field and setting allowlists, recognized-secret redaction, and harness prompt-data encoding. Test credential fields, environment references, unknown options, signed URLs, unfriendly delimiters, and raw provider diagnostics across returned data, persisted messages, and events.
- [x] 3.3 Register the suite in eligible regular turns and advertise it through Info when the service is wired. Apply the historical result placeholder for client and native paths. Verify per-Agent changes on existing chats, conformance and tool-mode exclusions, resumed turns, and safe native session reuse.
- [x] 3.4 Update repository guidance for the optional toggle and its scope, read sources, and exclusions. Verify the named setting, tool behavior, and WebUI locations match the implemented contract.

## 4. End-to-end verification

- [x] 4.1 Run a regular-server turn with a deterministic tool-capable backend to verify the Agent can explain a project chat's model binding and configuration location, traverse scoped state, and return aggregate memory statistics without exposing the foreign workspace. Run the affected Python and WebUI suites and contract checks.
