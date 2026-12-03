---
name: configuring-memory
description: Load when a user asks what a chat remembers, how to change automatic recall, or how to let an agent search or manage memory on demand.
---

# Configure memory and recall

- Automatic recall can draw from active system entries and entries matching the chat's workspace, project, agent, or user. Matching agent and user entries can be eligible independently of project membership. Use `system_memory_stats` for contextual counts. It returns counts by scope and omits deleted entries and entry text.
- To stop the automatic digest, set `memory.digest_budget_bytes` to zero in the startup TOML file and restart. An environment override can still determine the running value. Use `system_get_config` to confirm the effective value and source. The memory browser in `System → Memory` shows stored entries.
- To keep on-demand search, select `Agents → Memory tools → Search memory` and save. The next regular tool-capable turn with durable memory can call `memory_search`. The digest budget and tool selection are independent. For guidance on operating memory tools, load the using-memory Skill if offered.
