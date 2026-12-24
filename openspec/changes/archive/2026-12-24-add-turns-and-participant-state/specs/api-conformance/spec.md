# Spec Delta

## ADDED Requirements

### Requirement: Covered behaviour - execution correlation
The HTTP suite SHALL verify server-assigned turn IDs across admission, event streams, nested messages, committed history and terminal resources for successful, tool, failed and cancelled runs. It SHALL exercise strict input and gate optional features by advertised capability.

#### Scenario: Consecutive outcomes
- **WHEN** the suite runs a tool exchange, a backend failure and a cancelled slow turn in one session
- **THEN** each run has a distinct ID, every emitted run event and associated message matches its own ID and later reads preserve the corresponding outcome
