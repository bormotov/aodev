---
name: understanding-aodev
description: Load when asked how a chat chooses its project or model, where to set up a backend, or which models are available.
---

# How AoDev fits together

- In `New chat`, choose the agent and optional project separately. The chat stores both links. A project belongs to a workspace. With no project selected, the chat stays projectless and uses the configured workspace context if available.
- In `Agents → Backend` and `Agents → Model`, choose where the agent runs. `Agents → Model → Backend default` uses the backend's default model. Manage the backend itself in `System → Backends`. Saved managed backend changes apply after restart.
- Skills are reusable instructions. Among selected definitions with the same name, an eligible project definition wins, then workspace, managed global, and built-in. Memory recall uses the chat's context. It can include system entries and entries that match its workspace, project, agent, or user.
- A Skill appears by name in the model's catalog until the chat participant loads it with `load_skill`. After a successful load, the current instructions stay available to that participant through later turns and compaction while the same definition is eligible. Deselect or exclude it to omit the instructions. Choosing a Skill for a board Run asks the agent to use it in the opening message.
- For current Agent or project details, use `system_get` with the matching kind and ID. Use `system_list` to look up IDs if needed. For backend setup, check the named backend, explain its running status and restart, then show where to select it on the agent. For model choices, call `system_list` with kind `model` and the backend ID, report the returned IDs and configured default, then explain the agent's override.
- Use `system_describe` for reference details and `system_list` with kind `config` for startup settings such as the backends section. Answer once you have the relevant result. If the lookup is empty or unavailable, explain the general steps and which detail you could not verify.
- Use `system_self` to explain the backend and tools of the current turn. For example, if a configured integration is unavailable, report the safe status the tool returns. A different backend selected for this turn appears in the current-turn result. Say the model is unknown if the runtime cannot identify it.
