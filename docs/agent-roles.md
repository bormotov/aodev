# Agent roles

Roles provide shared defaults for configured capabilities. An installation starts with no roles:
create one from **Roles**, choose the settings it should pin, then assign it to agents. Each agent can
belong to one role. Agent choices remain independent, so changing or clearing a role preserves an
agent's explicit exceptions. Reset a setting to let it inherit again.

The role controls configuration intent. Server feature gates, backend availability, integration
credentials, workspace eligibility and the active session's project still determine what can run.
The access scope setting describes the intended target; it does not add process isolation.

## System permissions

**System information** lets eligible turns inspect visible system resources.
**Propose change plans** lets eligible turns submit a plan for human review.
Proposal permission defaults to off. A turn can propose using references
supplied by the user with system inspection disabled. A human reviews and
decides on each proposal.

For example, enable both switches on a role called **Maintainer**. Assign
the role to an agent and switch off **Propose change plans** in its agent
settings. That explicit off choice stays in effect when the role changes.
Reset the agent's choice to inherit the role's grant again. Individual tool
switches and runtime permissions still apply to both groups.

## Memory permissions

The four memory permissions are independent. **List, search and read memory**
(`memory_read`) grants `memory_list`, `memory_search` and `memory_read`. **Add**,
**Update** and **Delete** each control only that mutation; read access never grants
writes. All four are enabled by default for supported Agents and Roles. The automatic
digest and counts-only built-in documentation catalog remain independent of `memory_read`;
explicit memory tools require it. A read-only Agent can browse, search and read but skips
lifecycle save passes unless Add or Update is granted, and an explicit false on a role or
agent overrides inherited values.

## Worked configurations

These are starting points, not seeded roles. Select available Skills and tools in the Roles editor;
the catalog and defaults vary by server and workspace. Assign the saved role from an agent's Role
selector. Leave an item inherited when the default already suits the group, and use an agent-level
pin for exceptions.

| Role | Scope and shared choices | Typical agent exception |
|---|---|---|
| **Architect** | Workspace scope; enable project Skills, read-only system information and memory read access. Leave memory writes, file-changing tools and delegation off unless the team needs them. | Pin a particular project Skill off for an agent working in a different service. |
| **Developer** | Project scope; enable workspace tools, relevant project Skills and memory read access. Add memory write permissions only when the workflow requires them. | Pin one risky tool off for an agent assigned to review production changes. |
| **Tester** | Project scope; enable test-related Skills, workspace tools and memory read access. Keep broad system access off. | Pin a single integration on for an agent that uses a test environment. |
| **Reviewer** | Workspace scope; enable review Skills, memory read access and read-only system information. Leave memory writes off. | Pin memory read access off when the assignment must use only supplied context. |
| **Project manager** | Project scope; enable planning Skills, delegation with a small executor set, and memory read access. | Pin delegation off for a lightweight status agent. |
| **Researcher** | Everywhere scope only when cross-workspace research is intended; enable research Skills, approved integrations and memory read access. | Pin an integration off when its credentials or data source are not appropriate for one agent. |

To change one inherited item, toggle it and save. The choice remains pinned even if it matches the
parent value. Use **Reset** to remove that pin and follow the role or server default again. **Disable
all** records an explicit off choice for the current items; **Reset all** removes those choices so
current and future catalog items inherit.

A managed Skill selected explicitly by an agent or role stays protected from deletion, including
when the agent or role is archived. A Skill selected only by release defaults can be deleted and
drops out of subsequent settings resolution.

## Upgrade and recovery

Before upgrading, back up the configured data directory. Existing agents are migrated once by
comparing their saved choices with the release defaults; differences become explicit overrides and
agents receive no role. On a failed upgrade, restore the matching pre-upgrade backup and binary
together. See [storage migrations](storage-migrations.md) for the transaction
and downgrade procedure.

## Integration permissions

Native connections are selected in the layered release defaults even when
their credentials are missing. MCP connections start disabled. Grant a
connection explicitly on a role to share it with the role's agents. Pin it
off on an individual agent to exclude that agent, and reset the pin to
restore the inherited grant. A newly registered MCP connection remains
disabled until selected.

For example, if the operator registers an MCP connection with ID `cad-demo`,
a role override of `{"integrations":{"cad-demo":true}}` grants it. An agent
override of `{"integrations":{"cad-demo":false}}` excludes that agent.
The corresponding PATCH with a null leaf resets the agent to the role grant.
A legacy create that omits the integration IDs retains its empty selection.
