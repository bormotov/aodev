# Design

## Context

System currently fetches public `/info` and `/backends`. The server resolves configuration and constructs storage, memory and a tool registry at startup. The config uses environment variable names for backend secrets. No common configuration redactor was found in the server code.

## Goals / Non-Goals

**Goals:** Show the startup snapshot and actual runtime composition with explicit availability and authenticated access.

**Non-Goals:** Editing configuration or changing component availability.

## Decisions

- Add an optional protected inventory operation and capability to OpenAPI. Use extensible component records and optional implementation-specific details so cluster deployments can supply their own information without node-scoped resource paths. Keep existing public info and backend endpoints.
- Capture the selected configuration during startup through the same loading path as the service. Render a sanitized structured TOML representation from parsed values, rather than rereading the file on refresh. Comments and original formatting may be omitted. The UI labels it as a startup snapshot and distinguishes defaults and unavailable content.
- Use an allowlist of known non-secret configuration fields and redact all other values, including nested values and URL credentials. Preserve only recognized environment variable references as names. If parsing or sanitization fails, return an unavailable state without raw text. Avoid logging the configuration snapshot.
- Populate component data from the composed runtime objects and registered tool definitions. Define tool availability as registered and enabled for use, with an explicit unknown state when the runtime cannot determine it. Describe any backend-specific restrictions separately rather than claiming universal availability.
- Keep backend check and detail actions in compact responsive rows. Render configuration as escaped text using existing primitives and UI strings.

## Risks / Trade-offs

- Unknown configuration fields may be hidden → use explicit redaction markers and document the sanitization policy.
- Runtime availability can differ by backend or change over time → report the scope and unknown states, and update inventory on refresh.

## Migration Plan

Add contract and capability first, then server and WebUI support. Older implementations omit the optional capability, and the UI shows the existing System data with an unavailable inventory state.
