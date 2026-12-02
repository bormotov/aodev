# Tasks

## 1. Shared server error reporting

- [x] 1.1 Add server-scoped reporting through the existing Loguru configuration, with safe context, bounded diagnostics and single-line formatting. Verify file output with multiline, control-character and credential fixtures and check existing level and sink tests.
- [x] 1.2 Connect the existing HTTP, turn and framework error boundaries to reporting and prevent duplicates when the same failure propagates. Verify one line for a wrapped exception, separate lines for independent failures and no error line for requested cancellation.

## 2. Inference failures

- [x] 2.1 Apply the shared error reporting convention to every backend adapter. Cover failed calls and exceptions where the adapter handles them, including failures returned as results. Preserve available safe service diagnostics from HTTP responses, streams and native SDK errors. Replace duplicate server warnings for the same failure. Verify each adapter's applicable failure paths, including generation, transport, streaming, model catalog, readiness and native model loading, and assert one error line with the available diagnostics and the existing classification or result.

## 3. Storage and other server operations

- [x] 3.1 Instrument session, memory and managed configuration failures, including startup and migration errors after logging setup. Verify representative storage and persistence failures through the server and confirm that rollback or error outcomes remain unchanged.
- [x] 3.2 Cover handled failures from integrations, skill fetching and installation, workspace and subprocess tools, in-process runtime operations, background work and shutdown. Check exception handlers and failed result paths for an assigned reporting boundary. Inject a recovered dependency failure and a background failure, and verify that each is reported once with the current outcome.
- [x] 3.3 Update the repository logging guidance with the server error format, diagnostic handling and existing debug-only content rule. Check it against the implemented behavior with the default and overridden log levels.

## 4. Integration verification

- [x] 4.1 Exercise an HTTP turn with a representative backend failure carrying a service diagnostic and a server request with an injected storage failure. Inspect the configured file for exactly one single-line `ERROR` per failure, verify that the backend line retains the safe service diagnostic, and assert the existing HTTP and streamed outcomes. Run `just py-test`, `just py-lint` and strict OpenSpec validation.
