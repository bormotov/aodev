# Design

## Context

The [proposal](proposal.md) builds on the HTTP runner's system information factory and the existing installed Skill root. The runner currently composes effective attachments, integration contributions, and the `using-memory` and `asking-the-user` guides before registering the system information tools. The core loop lists effective Skill descriptions and loads bodies through `load_skill`. The installed system description already projects fields and edit locations from API schemas, managed options, and explicit relationship metadata.

## Goals / Non-Goals

**Goals**

- Keep guide availability coupled to the registry that serves the actual turn.
- Give a small tool-calling model short descriptions that distinguish overlapping beginner tasks.
- Exercise the same discovery, prompt, and load path used by an installed server.

**Non-Goals**

- New settings, API fields, tool registrations from Markdown, or storage for automatic attachments.

## Decisions

### Use five focused built-in Skill packages

Place the packages under the installed `built_in_skills/.agents/skills` directory alongside the existing guides. Use the following names and coverage.

| Package | When it applies and what it teaches |
| --- | --- |
| `understanding-aodev` | Explain how a chat gets its Agent, project, workspace, backend, and model. Give a short map of Skill precedence and contextual memory, then point to the focused guides for troubleshooting. |
| `configuring-agents-and-skills` | Explain Agent scope, backend and model selection, Skill attachment and shadowing, and the System Information control. Distinguish a discovered Skill from a Skill attached in the current context. |
| `working-with-projects-and-workspaces` | Explain how the configured root selects a workspace, how Projects binds a project directory, how a project links to a chat, and what happens when a directory is unavailable. |
| `configuring-memory` | Explain scoped recall, the automatic digest, Agent memory tool selection, and memory settings in System or TOML where applicable. Use `system_memory_stats` for eligible counts and leave entry-level tool guidance to `using-memory`. |
| `configuring-integrations-and-capabilities` | Explain how to configure an integration, select it on an Agent, and distinguish provider readiness, server-advertised capabilities, and per-Agent selection. |

Use a situation-based description and a few concrete actions per body. Keep stable UI paths and setting names visible in the text. Use `system_describe` for reference data, `system_list` and `system_get` for scoped inventory, `system_get_config` for effective values and edit locations, and `system_list_models` for an explicit model-catalog lookup. A single overview or bodies injected into every turn would make the model sift through more irrelevant text. Reuse the summary and loader conventions, including use of the advertised Skill ID.

### Add guides after the regular HTTP runner obtains the suite

Use the suite factory's successful, nonempty tool contribution as the eligibility signal. Reuse the existing automatic built-in guide selection and origin tracking so the runner uses the same discovery snapshot as attachment resolution. Resolve attachments and integration contributions first and append only available guides whose names are still absent. Preserve the established HTTP tool eligibility for both client and native backends wherever the suite is callable.

The current inspection reader excludes the two existing automatic support guides from Skill results. Treat these five the same way in the system information Skill view so the inventory's scope-based ranking cannot be mistaken for the runtime offer. The ordinary built-in catalogs keep their existing role. Using the stored flag alone would also offer guides in turns where a factory or registry cannot supply the suite. Persisting attachments would change user data and freeze the offer independently of the current turn.

### Check references against defining surfaces

Use a consistent inline format for cited settings, sections, and tool identifiers so the check can extract references from actual descriptions and bodies. Resolve API fields from schemas, managed or file paths from configuration definitions, and tool names and tool sections from the registered specs and accepted topics or sections. Verify named WebUI pages and controls against the labels and routes used by their components, with a focused WebUI assertion where the description projection lacks a label. Validate section and setting pairs in context where names overlap. Scan all five guides, require references of all three kinds across the set, and demonstrate that a bad reference of each kind fails. A copied list of allowed strings would let the test and a guide drift together.

### Evaluate beginner answers through the regular HTTP path

Keep the prompts, fixture conditions, and answer criteria in a checked-in server test fixture so the scenarios can be rerun after the change is archived. Seed isolated config, Agents, projects, Skills, memory, and integration state with fixture credentials only where necessary. Use separate chats and ordinary unprimed questions. Use the smallest available supported real model that can complete a guide-load and system-information round trip through AoDev. The archived asking-user evaluation gives a starting point for model selection. Verify the available candidates at apply time. A scripted model covers delivery and the loader, while a live model is needed to assess guide selection and correctness.

Record the backend, model ID, relevant inference settings, guide loads, inspection calls, and case outcomes. Grade required facts and actions rather than exact wording. For state-dependent questions require observed inspection of the relevant fixture state. When a case fails, use the trace to distinguish guide selection, tool invocation, and answer errors, then iterate and rerun the suite. Report any remaining failure explicitly.

## Risks / Trade-offs

- Small models can confuse a Skill name with its load ID or choose the overview for a focused question. Use distinct descriptions and review the actual tool trace.
- Multiple scopes and pending configuration can make a plausible answer wrong. Use fixtures with competing definitions, out-of-scope entries, and effective versus staged values so the check exposes those mistakes.
- A customized root list can omit bundled guides. Preserve existing root semantics and verify both the application default and explicit omissions.

## Migration Plan

Ship the Markdown with the server package. After installing and restarting, opted-in Agents receive available guides on their next eligible turn, including in existing chats. The upgrade needs no data rewrite. Rolling back to the prior package restores its previous built-in content and automatic offer.
