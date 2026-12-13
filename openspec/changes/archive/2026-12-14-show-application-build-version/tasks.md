# Tasks

## 1. Report the server release through the API

- [x] 1.1 Add optional `server_version` to the OpenAPI `Info` schema and regenerate WebUI API types; verify API lint and generated-type checks pass.
- [x] 1.2 Populate `server_version` from the installed `aodev-server` package in Python `getInfo`; verify API tests assert package version separately from API contract version.

## 2. Show distinct versions in the WebUI

- [x] 2.1 Label `getInfo.version` as API version, show optional `server_version` as Server version, and retain UI version as a separate value; verify System tests cover present and omitted server versions.
- [x] 2.2 Add the UI release version to the `aodev` product mark title and verify it appears on hover and keyboard focus in shell tests.

## 3. Supply local build metadata

- [x] 3.1 Update the `aodev-devtools up` launcher to provide build time and the current Git commit to the WebUI when available, preserving explicit overrides; verify local startup and the no-Git fallback.
- [x] 3.2 Verify the System snapshot renders build time and commit supplied by the local launcher and clearly marks values unavailable when absent.
