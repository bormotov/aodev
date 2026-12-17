---
name: configuring-agents-and-skills
description: Load when asked to limit an Agent to one workspace, enable its System information tools, or diagnose a missing or shadowed Skill.
---

# Configure agents and Skills

- In `Agents → Availability → Workspace`, select Workspace to restrict the agent to the currently active workspace. Remove any incompatible attachments before saving. Existing chats keep their agent reference and read the agent's settings on the next turn.
- To give an agent a Skill, select it in `Agents → Skills`. The `Skills` page can show discovered definitions before they are attached. Project Skills require the matching project chat. Check the chat's workspace, selected project, and saved attachments before diagnosing a missing Skill.
- When a project and global Skill share a selected name, the project definition wins in that project. The full order is project, workspace, managed global, then built-in. Keep only the qualified global attachment to use it. Legacy name-based selections can follow a local definition.
- To enable read-only inspection, turn on `Agents → System information tools` (`agent.system_information_enabled`). It applies on the next regular server turn with a tool-capable backend.
- Use `system_get` with the agents kind and Agent ID to check saved selections and settings. Use `system_list` with the skills kind for scoped candidates or with the agents kind to find an Agent ID. Compare the relevant results, then answer. Use the advertised Skill ID with `load_skill` when the turn offers the Skill.
- Shared choices come from the agent's role. Inspect the role and the agent's effective values when an agent behaves differently from its role. For example, a role can enable proposals while an agent pins them off. Reset that agent's pin in the settings editor to inherit the role's choice again.
- System information and proposal submission can be enabled independently. If the turn offers `submit_change_plan`, use it for a supported proposal the user wants to review. Give the user the receipt so they can review the stored proposal and make the decision.
