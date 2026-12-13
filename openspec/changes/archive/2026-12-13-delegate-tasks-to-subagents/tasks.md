# Tasks

## 1. Contract and agent configuration

- [x] 1.1 After branch ancestry is available, extend v1 schemas, capability discovery, agent settings, assignment lifecycle, delivery input, read/stop and deletion conflict responses. Regenerate system info and pass `just api-lint`.
- [x] 1.2 Add gated black-box fixtures for scripted launch, wait, finish, failure and stop. Verify test collection and capability skips in existing profiles.
- [x] 1.3 Implement agent configuration validation and editor controls including descriptions, count and depth. Regenerate clients and test self-registration, invalid references, old definitions and settings round trips.

## 2. Durable assignment execution

- [x] 2.1 Add core assignment and outcome types, parent queue and store migration with backup/rollback documentation. Test upgrade from a branch-enabled database, foreign keys and recovery invariants.
- [x] 2.2 Implement atomic launch tool admission, authorized executor selection and detached child execution. Test same-definition instances, self-delegation, default and mixed depth ceilings, capacity races and launch replay.
- [x] 2.3 Bind runtime context to the explicit assignment and executor. Test absence of parent transcript and human input, scoped resource access and caller attribution.
- [x] 2.4 Implement explicit completion, yield, failure and assignment-level stop. Test cancellation between turns, stop/finish race, slot release and continuing descendants.

## 3. Result delivery and recovery

- [x] 3.1 Commit terminal outcome and parent envelope once. Test all terminal states, duplicate notifications and reads after restart.
- [x] 3.2 Dispatch each result as its own parent turn. Test ordered simultaneous completions, a busy or ask_user parent, independent branches and transcript-only delivery to a terminal parent.
- [x] 3.3 Integrate restart and orphan reconciliation. Inject interruption at launch, terminal commit, queue claim and turn reservation and verify stable assignment, result and turn counts.

## 4. Observation and deletion

- [x] 4.1 Expose authorized worker history, ancestry navigation and Stop in the WebUI. Enforce read/stop semantics in HTTP and test direct mutation attempts, including interactive input and branch submission.
- [x] 4.2 Extend subtree checks to all active assignments. Test deep and between-turn blockers, actionable links, a race during confirmation, and successful deletion after manual stop. Document operator behavior.
- [x] 4.3 Run capability-enabled HTTP conformance, Python tests and WebUI end-to-end checks covering an architect delegating multiple assignments and processing each outcome individually.
