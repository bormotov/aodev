# Tasks

## 1. Establish the product version

- [x] 1.1 Add a root `VERSION` file initialized to `0.1.0` and align Python, Rust, and WebUI manifests; verify every package manifest matches the canonical value.
- [x] 1.2 Add a version consistency check to repository validation and document the canonical version and supported SemVer format; verify the check accepts aligned versions and rejects malformed or divergent values.

## 2. Implement archive-time classification and versioning

- [x] 2.1 Update the OpenSpec archive workflow to classify breaking changes, compatible capabilities, and patch-level work with an explanation; verify representative changes select major, minor, and patch respectively and ambiguous cases stop before side effects.
- [x] 2.2 Implement staging, version increment, synchronized manifest updates, archive receipt, and rollback on failure; verify failed operations leave the active change and all versions unchanged.
- [x] 2.3 Add retry and duplicate-archive coverage using the receipt; verify an already completed archive never increments the version twice.
- [x] 2.4 Update the archive workflow instructions with the supported command path and result summary; verify the summary includes previous and resulting versions, bump level, and rationale.

## 3. Verify integrated release behavior

- [x] 3.1 Exercise the complete archive path against a temporary OpenSpec project and verify the change is archived, the version and all manifests agree, and the receipt records the classification.
- [x] 3.2 Verify pre-release repository state with the relevant lint and test commands and document the commands and outcomes in the change review.
