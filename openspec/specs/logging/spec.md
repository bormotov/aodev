# logging Specification

## Purpose

Defines a single logging convention for every Python component: one owner of sink configuration,
append-only file output, predictable option and environment precedence, console color versus plain
file output, and log content that never leaks prompts at normal levels.

## Requirements

### Requirement: One shared operation configures logging

Logging configuration MUST live in one shared operation provided by the core package and called
exactly once by each entry point at startup. Calling it again MUST replace the previous configuration
rather than add to it, so records are not duplicated.

#### Scenario: Repeated configuration replaces

- **WHEN** the shared operation is called twice with different log files
- **THEN** later records are written to the second file
- **AND** each record appears once, not twice

### Requirement: Library modules never configure logging

Library modules MUST only obtain the shared logger and MUST NOT add, remove or configure sinks, and
MUST NOT configure logging as a side effect of being imported.

#### Scenario: Import has no side effects

- **WHEN** a library module is imported without any entry point running
- **THEN** the import writes nothing to stderr
- **AND** no log file is created

### Requirement: Log records are appended to a file

The configured file sink MUST open the log file in append mode, so records from successive runs
accumulate instead of being truncated, and MUST create the parent directory when it is missing.

#### Scenario: Successive runs accumulate

- **WHEN** two runs write to the same log file
- **THEN** the file contains records from both runs

#### Scenario: Missing directory is created

- **WHEN** the configured log file is inside a directory that does not exist
- **THEN** the directory is created and the file is written

### Requirement: Defaults, environment and options have a fixed precedence

The log file SHALL default to `aodev.log` in the platform's user state/log directory and the level to `INFO`. Logging settings SHALL use the managed configuration source order, including the persisted `[logging]` settings and the existing `AODEV_LOG_FILE` and `AODEV_LOG_LEVEL` environment overrides.

#### Scenario: Option beats environment

- **WHEN** `AODEV_LOG_FILE` names one file and `--log-file` names another
- **THEN** records are written to the file named by the option

#### Scenario: Environment beats default

- **WHEN** a file configures a log level and `AODEV_LOG_LEVEL` is set without a CLI level
- **THEN** the environment level is used
- **AND** it takes precedence over the code default even when no file configures a level

### Requirement: Logs never go to stdout

Log records MUST NOT be written to stdout. A console sink writing to stderr MUST exist only when
verbose output is requested.

#### Scenario: Quiet by default

- **WHEN** a command runs without verbose output
- **THEN** nothing is written to stdout by logging
- **AND** nothing is written to stderr by logging

#### Scenario: Verbose output

- **WHEN** verbose output is requested
- **THEN** records are also written to stderr
- **AND** stdout remains free of log records

### Requirement: Console color follows the CLI convention and files stay plain

When the stderr console sink is enabled, records MUST be colored by level: `DEBUG` and `INFO` cyan,
`WARNING` yellow, and `ERROR`/`CRITICAL` red. Color MUST be applied only when stderr is an interactive
terminal and `NO_COLOR` is unset. The file sink MUST never contain ANSI escape sequences.

#### Scenario: Verbose console levels use the palette

- **WHEN** verbose output is enabled and records are written to stderr
- **THEN** `INFO` records are cyan, `WARNING` records are yellow and `ERROR` records are red

#### Scenario: Log file is plain

- **WHEN** records are written to the log file
- **THEN** the file contains no ANSI escape sequences

### Requirement: Normal log levels never contain prompt or tool content

Records at `INFO` and above MUST carry only identifiers, counts, step numbers, durations and outcomes, with sanitized configuration option values permitted in configuration change records and safe failure diagnostics permitted in server `ERROR` records. Message content, prompts and tool arguments MUST appear only at `DEBUG` level.

#### Scenario: Prompt text stays out of info records

- **WHEN** a turn runs with a distinctive prompt at `INFO` level
- **THEN** the log file does not contain that prompt text
- **AND** it contains the session identifier and turn outcome instead

### Requirement: The loop records each step of a turn

The loop MUST log, with the session identifier bound as context, the start and end of each turn, every
backend request and response with its step number, duration, finish reason and reported token counts,
every tool call and result, and every failure reason. Streamed text deltas MUST NOT produce one record
each at `INFO`; when logged at all they MUST be `DEBUG` records.

#### Scenario: Tool turn is traceable

- **WHEN** a turn performs a tool step and finishes
- **THEN** the log contains the session identifier, the backend step numbers and durations, the tool
  name, and the turn outcome
- **AND** no prompt or tool-argument text appears at `INFO` level

#### Scenario: Streamed step is traceable

- **WHEN** a step is served by a streamed completion
- **THEN** the log contains one request record and one response record for that step at `INFO`
- **AND** the response record carries the finish reason and token counts when reported
- **AND** it does not contain one record per text delta

#### Scenario: Failure kind is logged

- **WHEN** a turn fails because of a backend error
- **THEN** the failure record names the failure reason and the backend error kind
- **AND** it does not contain prompt or response text

### Requirement: Backend records identify the backend and model

Backend-related records at `INFO` MUST carry the backend identifier, the backend kind and the model
name when the backend has one, in addition to durations, token counts and outcomes. Prompt text,
response text and tool arguments MUST remain `DEBUG`-only. A resolved secret MUST never appear in a
record at any level.

#### Scenario: Streamed turn logs metadata

- **WHEN** a streamed turn completes at `INFO` level
- **THEN** the records contain the backend identifier, kind, model, duration and token counts
- **AND** they contain no prompt or response text

#### Scenario: Secret is never logged

- **WHEN** a backend resolves a secret from an environment variable
- **THEN** no record at any level contains the secret value

### Requirement: Configuration loading is traceable without leaking secrets

Startup SHALL issue an INFO record for each read source in the form `read config from <source>` and a separate INFO record for each actual option change identifying the option, old value, new value and overriding source. It SHALL also identify configured backends by id and kind at INFO. Values that are secret or unsafe for INFO SHALL be omitted or redacted. Missing secret variables SHALL be identified by name only.

#### Scenario: Configuration source is logged

- **WHEN** two explicit file sources and the CLI successively change a server setting
- **THEN** the log contains one read record per source applied and a separate record for each value change in order
- **AND** each change record identifies the option, old value, new value and source
- **AND** the log identifies configured backends by id and kind

#### Scenario: Built-in default is logged

- **WHEN** no configuration source overrides the built-in defaults
- **THEN** the log identifies the built-in source and the configured backends

#### Scenario: Credential-bearing options are redacted

- **WHEN** an overridden value contains credentials or a source references a secret environment variable
- **THEN** the log may identify the setting and variable name
- **AND** neither the old nor the new secret value appears

### Requirement: Backend records identify the backend, model and GPU offload

Backend-related records at `INFO` MUST carry the backend identifier, model file name, load time,
`n_ctx`, `n_gpu_layers`, GPU offload support, generation duration and tokens per second when the
backend reports them. Prompt text, response text and tool arguments MUST remain `DEBUG`-only. A
resolved secret MUST never appear in a record at any level. Native library output MUST NOT reach
stdout; it is suppressed by default and redirected to the log at `DEBUG` where the library allows.

#### Scenario: Streamed turn logs metadata

- **WHEN** a streamed turn completes at `INFO` level
- **THEN** the records contain the backend identifier, model file name, load time, `n_ctx`,
  `n_gpu_layers`, GPU offload support, duration and token counts
- **AND** they contain no prompt or response text

#### Scenario: Native library output is suppressed

- **WHEN** a native inference backend runs with `verbose` false
- **THEN** no native library output appears on stdout
- **AND** where the library allows, native output is redirected to the log at `DEBUG`

### Requirement: The HTTP server configures logging through the shared operation
`aodev serve` SHALL call the shared logging setup exactly once at startup and MUST leave library modules free of sink configuration. The HTTP server's own framework MUST NOT install a second set of sinks; its standard-library log records SHALL be routed into the shared logger.

#### Scenario: One set of sinks
- **WHEN** the server starts
- **THEN** records appear once in the configured file
- **AND** enabling verbose output adds exactly one stderr sink

#### Scenario: Framework records are captured
- **WHEN** the HTTP framework emits a standard-library log record
- **THEN** it is written through the shared logger
- **AND** it is not duplicated by an independent handler

### Requirement: Each request is logged once at INFO
The server SHALL write one record per request at `INFO` carrying the method, the matched route template, the status, the duration and the request id. It MUST NOT log request or response bodies, query strings, message text or tool arguments above `DEBUG`.

#### Scenario: Request record
- **WHEN** a request is served
- **THEN** one record names the method, route template, status, duration and request id

#### Scenario: No secrets or content in request records
- **WHEN** a request carries a bearer token or a message body
- **THEN** the request record contains neither the token nor the body text

### Requirement: Turn records identify the session and turn
Server-side turn records at `INFO` SHALL carry the session id and turn id, and the failure reason and error kind when a turn fails. Message, prompt and tool-argument text MUST remain `DEBUG`-only.

#### Scenario: Failed turn is traceable
- **WHEN** a turn fails while served over HTTP
- **THEN** the log names the session id, turn id, failure reason and error kind
- **AND** no prompt text appears at `INFO`

### Requirement: Native backend diagnostics omit content

Apple backend errors in the HTTP server SHALL be logged once at `ERROR` with SDK error class and status when available. Outside the HTTP server the existing `WARNING` level applies. Message content SHALL be DEBUG-only. Session reuse or rebuild and its reason SHALL be logged at INFO without content.

#### Scenario: SDK failure

- **WHEN** an SDK error occurs
- **THEN** the server error record or standalone CLI warning identifies its class and available status without prompt, response or tool content

### Requirement: Managed configuration writes produce safe audit records

PATCH SHALL emit one `INFO` change record per committed option with the key and safe old and new values. It SHALL emit one `INFO` record summarizing the write and backup outcome for each persistence attempt, including a no-op. Secret values MUST be omitted at every level.

#### Scenario: A patch changes a public value and a credential

- **WHEN** a patch updates a port and a credential-bearing option
- **THEN** the log records both option identities and the old and new port
- **AND** neither credential is present in the logs
- **AND** one record reports the write and backup outcome

#### Scenario: The managed file is unchanged

- **WHEN** a successful patch has no stored changes
- **THEN** the log records that persistence was skipped and emits no option change records

### Requirement: Server failures produce one error record

Once logging is configured, the Python HTTP server SHALL write exactly one `ERROR` record per failed operation or exception that represents a failure, including handled failures and errors reported by external calls without an exception. Each record SHALL occupy one physical log line and identify the component, operation and safe failure category, with relevant correlation IDs when available. Existing log-level filtering applies.

#### Scenario: Storage exception crosses several layers

- **WHEN** a session or memory database operation fails and its exception is wrapped and handled by the server
- **THEN** the log contains exactly one single-line `ERROR` for that failure with the failing operation, exception class or error kind, and available request or turn identifiers
- **AND** the existing HTTP or turn failure behavior is preserved

#### Scenario: A failed dependency call is recovered

- **WHEN** an external call fails and the server uses its existing retry or fallback path
- **THEN** the log contains one `ERROR` per distinct failed attempt, including attempts after which the parent operation succeeds
- **AND** subsequent handlers do not duplicate records for the same failure

#### Scenario: Failure outside an HTTP request

- **WHEN** a failure occurs during startup after logging is configured, background processing or shutdown
- **THEN** the log contains one single-line `ERROR` identifying the failed operation even if no request or turn ID is available

#### Scenario: Normal completion or cancellation

- **WHEN** normal control flow uses an exception for iteration termination or requested cancellation
- **THEN** that signal produces no failure record

### Requirement: External failure diagnostics accompany server errors

The server SHALL include available safe diagnostics from the external system on the same `ERROR` line as the failure. It SHALL bound diagnostic text, normalize line breaks and control characters, and redact secrets and sensitive content. When the diagnostic is unavailable or unsafe to extract, the server SHALL log the available safe failure metadata.

#### Scenario: Any backend handles a failure

- **WHEN** any backend handles a failed operation, such as generation, streaming, model loading, a catalog call or a readiness check
- **THEN** one `ERROR` line identifies the backend, operation and failure category using the common reporting convention
- **AND** it retains available safe service diagnostics, such as an HTTP status, provider error code, type and message, or native SDK error details
- **AND** the resulting chat message, HTTP response or backend outcome follows its existing behavior

#### Scenario: Unsafe or malformed diagnostics

- **WHEN** a failure response is malformed, or its diagnostic contains a credential, echoed input or a line break
- **THEN** the error record contains safe failure metadata and any safe portion of the diagnostic on one line
- **AND** resolved secrets, message content, prompts, tool arguments and raw payloads do not appear in the error record
- **AND** diagnostic extraction does not replace or suppress the original failure
