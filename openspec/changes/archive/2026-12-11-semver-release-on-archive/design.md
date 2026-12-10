# Design

## Context

See proposal.md for motivation. The Python workspace currently has four `0.1.0` package versions; the Rust crates and WebUI use `0.0.0`. OpenSpec archiving is performed by the repository's `openspec-archive-change` workflow, which validates and syncs a change before moving its directory. The OpenSpec CLI archive command itself has no release hook.

## Goals / Non-Goals

**Goals:**
- Keep one product version readable without parsing a package manifest.
- Keep every package manifest aligned with that version.
- Tie one version increment to one successfully archived change and make recovery/retry safe.

**Non-Goals:**
- Automate publishing packages or creating Git tags.
- Assign independent versions to Python, Rust, or WebUI components.
- Add prerelease channels in this change.

## Decisions

- Add a root `VERSION` file initialized to `0.1.0`. Treat the three numeric components as the product version and synchronize all Python, Rust, and WebUI manifests from it. Keep `VERSION` as plain SemVer text so release tooling and humans can read it directly.
- Update the repository's archive workflow to classify impact from the completed change artifacts and implementation outcome. Use the highest impact in a change: incompatible public behavior is major; a compatible public capability is minor; fixes and work with no public capability change are patch. If the evidence does not support a clear classification, resolve it before moving the change or modifying versions.
- Store a release receipt with the archived change containing the previous version, resulting version, bump level, and rationale. The receipt is the idempotency key: an archive with a receipt is already released and must not advance again.
- Stage the archive and all version edits before publishing them. Validate the computed SemVer and all expected manifest updates, then commit the move and version files as one recoverable operation. On any failure, restore the prior manifests and leave the change active; on retry, inspect the receipt and finish or report the existing outcome without a second increment.
- Keep release classification and version changes in the repository's archive skill/workflow. The standalone `openspec archive` CLI has no hook for this policy, so direct use of that command is outside the automated path; the repository workflow must state that archive operations go through the skill.

## Risks / Trade-offs

- [A change's user-visible impact can be unclear] → Require a classification explanation and resolve uncertainty before archive side effects.
- [A partial write across several manifests could split the product version] → Stage updates, verify every target, and retain enough prior content to roll back before declaring archive success.
- [Direct CLI archiving can bypass the policy] → Make the supported archive workflow explicit in repository guidance and ensure its command sequence owns both archive and version update.

## Migration Plan

1. Add `VERSION` with `0.1.0` and replace existing `0.0.0` manifest placeholders with `0.1.0`; the existing Python package versions already match.
2. Update the repository archive workflow to classify, stage, commit, and report each version increment.
3. On rollback, restore the previous `VERSION` and manifests and move the affected change back to active changes; no published artifacts need rollback because publishing is out of scope.
