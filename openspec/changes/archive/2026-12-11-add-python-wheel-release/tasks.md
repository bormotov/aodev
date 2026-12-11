# Tasks

## 1. Release wheel build

- [x] 1.1 Add the release build entry point and `just release-wheel`. Reuse version validation, documentation generation and the production WebUI build with locked dependencies. Verify a local build emits one wheel named with the canonical version.
- [x] 1.2 Stage the four runtime modules and package resources, then derive release metadata from `VERSION` and the member manifests. Check the built wheel for the console entry point, Python requirement, required `llama-cpp-python`, Apple Foundation Models extra, WebUI assets, documentation, built-in Skills and other runtime data. Check that metadata contains no separate Aodev workspace runtime dependencies.

## 2. Installed server startup

- [x] 2.1 Make the regular `aodev serve` command resolve the packaged WebUI as its default. Add focused coverage for the packaged default, explicit path precedence and persistence, and a checkout with no packaged assets.
- [x] 2.2 Document installation from a downloaded wheel with pip and uv, the default WebUI startup, and the Apple Silicon dependency installation options. Verify the example commands against the local release build.

## 3. GitHub Actions verification and publication

- [x] 3.1 Implement a smoke check that installs the wheel with dependencies, starts the installed CLI outside the checkout in a temporary data directory, loads the WebUI index and an asset, and completes a stub turn over HTTP. Run the check locally against the release wheel.
- [x] 3.2 Add `.github/workflows/release-wheel.yml` with manual dispatch and version-tag triggers. Build a single wheel and run the smoke check against that artifact on Linux x86_64 and macOS ARM64. Verify that the manual path exposes the verified workflow artifact and does not publish.
- [x] 3.3 Gate publication on a matching `v<version>` tag and both verification jobs. Inspect the workflow permissions and exercise the tagged and manual paths with test refs or an equivalent dry run to confirm that a mismatched tag or failed check cannot publish and that the release asset comes from the build that was tested.
