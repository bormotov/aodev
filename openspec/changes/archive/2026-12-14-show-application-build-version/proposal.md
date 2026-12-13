# Proposal

## Why

The System page currently labels the API contract version as the application's version, while the WebUI package has its own release version. Build time and commit are also missing in common local launches, making it hard to identify which UI build is running.

## What Changes

- Show the WebUI release version in the `aodev` product mark's hover hint.
- Label the `getInfo.version` value as the API version and show the server package release version and WebUI release version as separate values on System.
- Add optional `server_version` metadata to `getInfo`; implementations that can identify their server release report it, while clients retain a clear unavailable state when it is omitted.
- Populate build time and source commit metadata for local `just up` launches when the values can be determined; show unavailable when metadata genuinely cannot be determined.

## Capabilities

### New Capabilities
- None.

### Modified Capabilities
- `webui-shell`: The product mark exposes the WebUI release version in its hover hint.
- `webui`: The System snapshot distinguishes API, server and UI versions and reports available UI build metadata.
- `http-api-contract`: `getInfo` optionally reports the server implementation release version independently of the API contract version.

## Impact

WebUI shell header and System snapshot, the `getInfo` response schema and Python server implementation, Vite build metadata injection, and the `aodev-devtools up` local launcher. The additive response field is optional for compatibility with existing implementations.
