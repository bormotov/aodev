# Spec Delta

## MODIFIED Requirements

### Requirement: Component interfaces are asynchronous where they perform I/O

The inference backend, session store, memory, tool and tool registry contracts MUST expose
asynchronous operations for anything that may perform I/O, and the loop MUST await them. Backends
that hold external resources SHALL expose `aclose()` to release them.

#### Scenario: Async execution

- **WHEN** the loop calls the backend, store, memory or a tool
- **THEN** the call is awaited rather than executed synchronously

#### Scenario: Backend close releases resources

- **WHEN** `aclose()` is called on a backend that holds external resources
- **THEN** those resources are released
- **AND** calling `aclose()` again is safe and has no effect

### Requirement: Backend failures expose a machine-readable kind

A backend error MUST carry one of the kinds `unavailable`, `timeout`, `model_not_found`, `rejected`,
`server_error`, `bad_response`, `load_failed` or `context_length_exceeded`, so callers can react
without parsing message text.

#### Scenario: Error kind is available

- **WHEN** a backend operation fails
- **THEN** the raised backend error exposes one of the defined kinds
- **AND** its message remains human-readable
