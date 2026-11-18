# Apple Foundation Models Backend

The `apple-fm` backend provides on-device inference using Apple's Foundation
Models framework on supported macOS / Apple Silicon systems. It is optional and
only available when the `apple-foundation-models` SDK is installed.

## Prerequisites

- macOS 26+ on Apple Silicon
- Apple Intelligence enabled
- Xcode command line tools
- The `apple-foundation-models` Python SDK (version >=0.2.2, <0.3.0)

## Installation

The SDK is a platform-marked optional dependency: it is only installed on
`darwin` systems and only when you opt in.

```bash
uv sync --all-packages --extra apple-fm
# or, equivalently:
just sync-apple-fm
```

Note: a plain `uv sync` (including `just sync`) drops optional extras again; re-run one of the
commands above after syncing. To use the SDK for a single invocation without syncing, pass the
extra to `uv run`: `uv run --extra apple-fm aodev ...`.

On non-macOS platforms, the optional dependency is not installed and the
`apple-fm` backend reports itself as unavailable.

## Configuration

Add an `[[backends]]` entry to your `aodev.toml`:

```toml
[[backends]]
id = "apple-fm"
kind = "apple-fm"
# model = "my-apple-model"  # optional; label for reporting only
# max_sessions = 16  # optional; bounded LRU session cache (positive integer)
```

- `model`: a free-form label reported in generation metadata. The Apple
  Foundation Models framework has no model selection; the on-device model is
  always used. Omit for `<default>`.
- `max_sessions`: maximum number of cached SDK sessions (LRU). Defaults to 16.

## Backend Capabilities

The `apple-fm` backend declares:

| Capability | Value | Meaning |
|---|---|---|
| `tool_mode` | `native` | Tools are executed natively by the model |
| `stateful` | `true` | Conversations are retained in SDK sessions |
| `reports_usage` | `false` | Token usage is not reported |

## Availability Check

Check whether the backend is ready:

```bash
uv run aodev backends check apple-fm
```

If the SDK is not installed, the check reports `unavailable` with installation
guidance. If Apple Intelligence is disabled, not eligible or the model is not
ready, it reports `unavailable` with the reported reason.

## Behavior

- The backend is stateful: SDK sessions are cached in a bounded LRU keyed by
  `(backend_id, conversation_id)`. A cached session is reused only when its
  absorbed canonical history, system instructions, recalled memory and tool
  definitions match the request exactly; the newest user message becomes the
  new prompt. Anything else (edited history, changed tools or memory, a
  different backend, a restart, an eviction) reconstructs a fresh session from
  the flattened history, and a failed or cancelled turn discards its session.
- Streaming yields ordered text deltas from the SDK; tool calls arrive inline
  during generation and are executed by the loop-owned executor, so the model
  receives the real tool result before generation continues. Tool execution
  failures are returned to the model as error text.
- Tool schemas are restricted to a documented subset: an object schema with
  primitive (string/integer/number/boolean) properties, with optional enum and
  per-property descriptions. Unsupported tools are omitted with a warning
  naming the tool.
- Generation is serialized across all sessions with a backend-wide lock; wait
  duration is logged. Temperature and maximum tokens map to the SDK generation
  options; token usage is not reported.
- The agent system prompt becomes the SDK session's persistent instructions;
  per-turn recalled memory is included as a labelled preamble to that turn's
  prompt.
- SDK errors are classified into `BackendErrorKind` values (for example
  `rate_limited`, `refused`, `unsupported_language`, `context_length_exceeded`,
  `timeout`, `unavailable`) and logged at `WARNING` (class and status) or
  `DEBUG` (content). Prompt, response and tool-argument text never appears
  above `DEBUG`.
