# Design

## Context

`aodev_core.logging.setup_logging` owns the Loguru sinks and `aodev serve` routes framework logging into them. Backend adapters see different kinds of source diagnostics, including HTTP error envelopes, in-stream errors and native SDK errors. Those details can be lost when adapters map failures to shared exceptions or readiness results. `TurnRunner` translates storage and backend exceptions into existing turn outcomes. The HTTP model catalog has a separate `logger.exception` path, and the framework bridge forwards exception info, both of which can yield multiline output.

## Goals / Non-Goals

- Use the existing logger and sink configuration for the server process. Retain logging level precedence and normal request and turn summaries.
- Keep provider diagnostics local to server logging and preserve the standalone CLI's existing behavior.
- Limit the implementation to observability. API, event, storage and provider contracts need no migration.

## Decisions

1. **Report at the boundary that has the failure details.** Provider adapters report a failed operation while the error envelope or SDK metadata is still available. Storage, I/O and integration boundaries report where the operation and underlying error can be identified. When those layers lack a report, existing request, turn, startup, background and shutdown handlers provide coverage. Audit handled failure paths, including retries, fallbacks, exceptions mapped to an error response and failed result objects. Ordinary control signals such as iterator exhaustion and requested cancellation keep their current handling.
2. **Carry failure identity through existing translations.** Use exception identity and preserved cause chains where available, or carry a private indication for paths that intentionally drop causes or return failure values. Scope it to one failure occurrence. Converting a failure into an HTTP response, a turn event or a framework exception record must not report it again. Preserve existing access and lifecycle summaries. Independently failed retries and cleanup operations each need their own record. Deduplicating by message text would conflate repeated and concurrent failures.
3. **Format a safe single-line diagnostic through Loguru.** Include the component and operation, exception class or error kind, safe external status and applicable backend, request, session and turn IDs. Take provider-specific diagnostics from recognized error fields or known SDK metadata. Bound the text, normalize line breaks and control characters, redact resolved credentials and suppress text that may echo prompts, response content or tool arguments. Assess whether the existing redaction rules can be reused for this input. Use status and other safe metadata if extraction or redaction fails. Emit server failure records without Loguru exception attachments, using safe source locations for unexpected exceptions where useful. Handle framework duplicates at the existing bridge rather than adding a sink.
4. **Use one reporting convention across adapters.** Each adapter extracts the diagnostic information its HTTP response, stream or SDK makes available at the point where the adapter handles the failure. Pass those details through the shared formatter and preserve the existing HTTP status mapping, `BackendError.detail` and in-stream behavior. Avoid extra provider calls, error-body reads for diagnostic purposes that change transport behavior, and changes to fallback or retry logic. Keep server-specific behavior scoped to the server runtime, including work moved into background tasks or worker threads.

## Risks / Trade-offs

- Missing failures handled below request or turn middleware → review call sites by component and cover at least one recovery and one background path with failure injection.
- Duplicate errors after wrapping or framework handling → exercise the same failure across adapter, runtime and framework boundaries and count records in the shared file sink.
- Untrusted diagnostic strings → test credential and content redaction, bounded output and log-line integrity. Keep safe status or category available when the description cannot be used.

## Migration Plan

Deploy and restart the server normally. The existing log destination and append behavior apply. Roll back by restoring the previous server version.
