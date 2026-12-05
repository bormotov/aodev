# Design

## Context

`Workspace.create_file` already opens or creates parent directories through directory descriptors and publishes through an exclusive link from a staged sibling. `Workspace.write_file` opens an existing leaf through a validated parent descriptor and commits changes by atomic replacement. Both use the same workspace mutation lock. The specification delta defines the outcomes for each target state.

## Goals / Non-Goals

**Goals**

- Use the existing path validation, publication and cancellation checks for both entry points.
- Keep the decision between creation and update within a single acquisition of the workspace mutation lock.

**Non-Goals**

The change fits within the existing tool registration, permission flags and HTTP event format.

## Decisions

1. **Resolve parents once and inspect the leaf under the lock.** Enable the existing parent creation option for `write`. Use the existing no-follow leaf open and enter the creation branch only for a missing leaf. A separate existence check would add a race before opening the target. The existing update branch continues to validate the file and preserve its permission bits.
2. **Share exclusive publication with `create`.** Extract the existing staging, cancellation check, exclusive link and temporary-file cleanup behind a helper that takes the already-open parent descriptor and encoded text. The caller owns the descriptor and lock. A replace operation on the missing-file branch could clobber an external writer that publishes the file first. Both new-file entry points use the same private file permissions.
3. **Preserve the tool result flow.** Keep the bounded `wrote <path>` confirmation for successful `write` calls in both branches. Update the model-facing description and the configuration guidance with the same creation and mode semantics.

## Risks / Trade-offs

- An external process can claim the destination between the leaf open and publication. The exclusive link preserves its file and the tool reports the conflict.
- Parent directories can remain when publication fails or the call is cancelled, matching the existing `create` traversal. The destination stays absent unless another writer published it.
