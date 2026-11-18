# Proposal

## Why

System currently shows API capabilities and backend cards but does not explain which components the running service uses or which configuration file it loaded. Operators need this information to understand the running deployment.

## What Changes

- Add authenticated API data for the startup configuration snapshot with sensitive values redacted and for the service's component inventory.
- Show the configuration filename and sanitized contents, storage type and details, memory and tools with availability, alongside backends on System.
- Present backend information more compactly while retaining navigation and readiness checks.

## Capabilities

### New Capabilities

- `system-inventory`: authenticated runtime component inventory and sanitized startup configuration.

### Modified Capabilities

- `webui`: display the inventory and configuration on System and compact the backend list.

## Impact

The OpenAPI contract, conformance suite, Python server composition and API, generated WebUI client, System page, tests and screenshots need updates. Runtime information is deployment-specific and optional for other implementations.
