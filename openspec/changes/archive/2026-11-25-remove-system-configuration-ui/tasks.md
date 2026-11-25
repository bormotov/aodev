# Tasks

## 1. Informational System overview

- [x] 1.1 Remove the inventory configuration file block. Verify an inventory response containing file contents still shows storage, memory and tools, and that startup sources and backend checks remain available.
- [x] 1.2 Show masked, read-only running settings grouped by section on the first System tab using the existing snapshot. Verify a staged value is absent from the overview, a backend option identifies its backend, and service information remains available without configuration capability.

## 2. Preserve configuration management tabs

- [x] 2.1 Preserve snapshot-derived tabs, including Disk_skills, Logging and Storage. Verify section options, source badges, pending and override indicators, and the supported edit and save flows.
- [x] 2.2 Verify Refresh reloads the snapshot and startup sources while retaining the selected tab if available. After a staged edit, verify the management tab shows the pending value and the overview still shows the running value.

## 3. Integration verification

- [x] 3.1 Run the WebUI test suite, build, and lint; verify OpenSpec validation passes for the modified `webui` capability.
