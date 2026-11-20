## Context

The client loop persists the assistant's complete tool call list before invoking the first tool. Some backends require one linked tool message per call in that list. The native executor already produces its own diagnostic messages when tools fail.

## Decisions

- Persist a short factual diagnostic with a reserved client executor author. Keep exception detail on the terminal failure and use the resolved registration as its source when one exists.
- Persist skipped sibling replies in the same append as the failed reply. Successful earlier results are already committed. Publish a result event for the attempted call. Skipped calls appear in history without execution events.
- Pass the recorded replies to later turns through ordinary prompt assembly. Handling legacy unpaired calls, cancellations and exhausted step budgets is outside this change.

## Risks / Trade-offs

The additional transcript entries distinguish failed and skipped work through text. Clients continue to use the turn's terminal status for the outcome.
