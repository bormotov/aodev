# Tasks

## 1. Update session row metadata

- [x] 1.1 Resolve the agent label from the session participant matching `agent_id` and render it between activity time and message count; verify session list tests cover matching, unavailable labels, and ignoring labels for other participants.
- [x] 1.2 Render each nonzero message count as `[N]` with no visible “messages” text while preserving accessible count information and hiding zero; verify formatter and rendered row tests cover singular and plural counts.
