---
name: configuring-integrations-and-capabilities
description: Load when a user wants to set up an integration, the agent lacks its tools, or server capabilities and agent selections appear to disagree.
---

# Configure integrations and check capabilities

- To configure the integration, set `System → Integrations → Endpoint` and enter any required key in `System → Integrations → API key`. Use `System → Integrations → Instructions (Markdown)` if the integration needs its own Skill.
- In `Agents → Integrations`, select the configured integration and save. A selected, ready integration supplies tools and can supply its linked Skill on the next tool-capable turn. An effective direct Skill of the same name takes precedence over the linked Skill.
- A ready Linear selection automatically offers the using-linear guide on demand; the operator does not need to attach or save it.
- Server capabilities describe which features the server supports. Readiness describes the integration's saved configuration and whether credentials are available. The agent's selection determines which ready integrations that agent can use. Local readiness does not confirm provider connectivity.
- For a named integration, use `system_get` with the integrations kind and its ID. Use `system_list` to find the ID if needed. Check the agent's saved selection with `system_get` using the agents kind. Once the results explain the missing prerequisite, give the user the relevant steps.
