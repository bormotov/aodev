# Design

## Context

The tool registry resolves the callable and the harness checks the effective tool set. The session store owns fixed memberships and committed tool-call history. The `ask_user` interaction carries informational answers, so a user-visible approval request needs a distinct, runtime-owned type.

## Goals / Non-Goals

Keep approval reuse at the dispatch boundary for both native and client tool execution. Preserve one-off decisions and keep reusable approval data out of provider prompts.

## Decisions

Bind a runtime-created request to the pending call, session and acting membership. Only the authenticated user answering that request may issue an approval. Resolve canonical tool identity in the registry from the tool and its owning integration instance. Names shown to the model or in the chat can change and are insufficient as keys. Determine destructive and arbitrary-command eligibility from trusted tool metadata.

Resolve current tool availability and policy before looking up an approval. Consult approval state immediately before dispatch. Serialize revocation and dispatch admission so a later call cannot start under a revoked approval. Use tool-set updates to revoke a removed tool's approvals even if no call occurs while it is absent. Store the approval ID with the call independently of the active approval list. Branch and delegation creation use their own memberships and copy no approval data.

Persist pending approval requests before publishing their stream events. The HTTP listing is authoritative after reconnects; events only signal that stored state changed. Bind answers to persisted requests and accept only the first decision, while making exact retries idempotent. Turn cancellation and failure close pending requests. Startup recovery expires requests for turns interrupted by a process restart before the API accepts answers.

## Risks / Trade-offs

- A stale authorization decision could survive a policy change. Recheck policy and effective tool membership before dispatch, including after resumption.
- Tool replacement or alias collisions could broaden reuse. Resolve exact tool identity through the registered instance and use the same resolver for dispatch and revocation.

## Migration Plan

Add approval and pending request storage through the ordered session migration, initialized empty. Add optional call attribution and pending request recovery to the contract and regenerate clients. Stop writers and restore the verified pre-upgrade backup with matching code for rollback.
