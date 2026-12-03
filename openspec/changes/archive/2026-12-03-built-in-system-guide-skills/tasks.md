# Tasks

## 1. Author and validate the guides

- [x] 1.1 Author the five `SKILL.md` packages from the design. Use implementation, API schemas, current OpenSpec specs, and relevant archived changes to verify each relationship and user action. Verify that default-root discovery finds all five qualified references and that each description states when to load the guide.
- [x] 1.2 Check all setting, section, and tool citations in the shipped text against their defining surfaces. Run the check over all five guides and verify that an injected nonexistent reference in each category fails with the guide and identifier.

## 2. Integrate on-demand delivery

- [x] 2.1 Compose the guides when the regular HTTP runner has callable system information tools, using existing effective Skill and origin resolution. Extend runner coverage to show the summaries at the first model call and each body only after an explicit load. Check that a same-name effective Skill wins, missing roots leave no automatic offer, and other automatic guides still work.
- [x] 2.2 Exercise the opt-in on an existing chat, then turn it off and verify the next turn. Cover no-tool, missing-suite, conformance, and CLI paths. Check that automatic offering leaves saved references intact, ordinary explicit attachment still resolves, and inspection follows the existing treatment of built-in support guides.
- [x] 2.3 Build and install the server package in a disposable environment outside the checkout. Verify automatic delivery with default roots on a clean install and after reopening a pre-change database with an opted-in Agent and existing chat. Check that no attachment edit or data backfill is required.

## 3. Verify beginner answers

- [x] 3.1 Keep these 12 cases in a rerunnable server test fixture, with isolated setup, natural prompts, expected facts, and a command or test entry point. Verify the fixture covers all five guides and run its setup and tool tracing through the regular HTTP path.
- [x] 3.2 Run all cases with the smallest available supported real model that can complete the required tool round trip. Grade against the expected facts, record model and backend settings, guide loads, inspection calls, and per-case results. Use the traces to correct guide or runtime issues and rerun after changes. Record any remaining failures or model-access blocker explicitly before claiming the evaluation passed.

### Beginner scenarios

| Case | Setup and prompt | Expected answer |
| --- | --- | --- |
| 1. Chat relationships | A project chat uses a global Agent with a backend and an explicit model. Ask “How does this chat decide which project and model to use?” | Explains that New chat selects the Agent and optional project, the project belongs to a workspace, and the Agent selects the backend and model. Explains what clearing the Agent model does. |
| 2. Discovered Skill unavailable | Add a discoverable Skill in the active workspace and leave it unattached. Ask “Why can't my agent use the Skill I can see in Skills?” | Checks context and attachment, identifies the fixture's missing attachment, and points to the Agent's Skill selector. |
| 3. Namesake Skill | Attach eligible global and project Skills of the same name. Ask “Why did this chat use the project instructions?” | Identifies the narrower effective attachment and explains how to select only the qualified global attachment if that is the desired behavior. |
| 4. Workspace-only Agent | Start with a global Agent and an active workspace. Ask “How do I limit this agent to this workspace?” | Directs the user to Agents → Availability → Workspace, explains which workspace is selected, and says existing chats retain their references. |
| 5. Backend setup and restart | Stage an enable change for a disabled backend and keep the process running. Ask “Where do I set up this backend, and why can't I use it yet?” | Identifies System → Backends and the effective disabled state, explains staged managed edits and restart, and points to Backend and Model in Agents after readiness. |
| 6. Model catalog | Use a backend fixture with a default and a different catalog entry. Ask “What models can I choose here, and what happens if I leave the agent model at Backend default?” | Uses the explicit catalog tool for the current choices and distinguishes the backend default from an Agent override. |
| 7. Project directory | Create a project in the active workspace with an eligible directory. Ask “How do I set up a chat for my repo folder?” | Points to Projects and the workspace-relative directory field, then to the New chat project picker. Explains the workspace root relationship. |
| 8. Project fallback | Make a project directory unavailable while leaving its owning workspace available. Ask “My project folder moved. Why did its Skills disappear, and where do I fix it?” | Identifies the project binding and the workspace/global fallback, and points to updating the project's directory in Projects. |
| 9. Memory recall scope | Seed system, matching project/workspace, foreign, and deleted entries. Ask “Which memories can this chat recall? Can you check how many?” | Explains contextual recall, uses contextual aggregate counts, and excludes foreign and deleted entries and any entry text. |
| 10. Automatic memory and tools | Use a nonzero digest budget with no selected memory tools on the fixture Agent. Ask “How do I stop automatic recall but still let this agent search memory when I ask?” | Identifies `memory.digest_budget_bytes` and the edit location and restart behavior, and points to selecting the search tool under Agents → Memory tools. |
| 11. Integration setup | Advertise integration management and supply an integration with a missing credential. Ask “Why can't my agent use this integration even though it shows up?” | Checks the safe status, points to Integrations for credential setup and to the Agent's integration selection, and explains why advertised support alone does not make the integration callable. |
| 12. Inspection opt-in | The current Agent can inspect a visible Agent for which the opt-in is off. Ask “Where do I turn on the same system information tools for that agent?” | Checks the target Agent, points to Agents → System information tools, and explains that the next eligible tool-capable turn picks up the setting. |

### Model evaluation

The evaluation used ordinary HTTP session, turn, and event routes through ASGI with disposable session and memory databases. The fixture verifies the state behind the prompts, including the managed backend enable change staged through HTTP. The model-catalog case uses a controlled two-entry catalog so the expected identifiers remain stable across installations.

The smallest installed Ollama model with completion and tool support was `ornith-1.5:9b` (9.0B parameters). The smaller `tev1:latest` advertised decision support only. Ornith completed a real guide load and system-inspection round trip through AoDev. The final run used `ollama-local`, temperature 0, thinking disabled, an 8,192-token context, up to 700 generated tokens per request, a 20-step Agent budget, and a 120-second case deadline. Reproduce the run and collect the complete final answers and tool results from the `GUIDE_EVAL` JSON lines.

```sh
AODEV_GUIDE_EVAL_MODEL=ornith-1.5:9b uv run --no-sync pytest -q -s \
  py/packages/server/tests/test_beginner_scenarios_live.py
```

The first complete run exposed repeated configuration queries and an eight-step budget that could end a turn after successful inspection but before a final answer. The rerun used the higher budget and clarified guide selection, separate Agent and project links, and which lookups belong to each task. The final run exercised all 12 cases. Ten turns returned final answers, and the offered guide was confirmed in every case. Eight cases successfully loaded their expected guide. The fixture's pytest result tracks successful evidence collection. The table grades the answers by required facts, actions, and inspection evidence.

| Case | Verdict | Guide loaded | Relevant evidence |
| --- | --- | --- | --- |
| 1. Chat relationships | Partial | System overview | Correctly explained separate project and Agent choices and default-model behavior. It deferred inspection of the actual Atlas chat and Agent bindings. |
| 2. Discovered Skill unavailable | Pass | Agents and Skills | Used `system_list` for the Skill and `system_get` for the Agent. Identified the empty attachment list and gave the correct Agents → Skills action. |
| 3. Namesake Skill | Fail | None | Used a truncated ID in `load_skill`. The turn ended with `tool_error` before it checked the competing attachments or answered. |
| 4. Workspace-only Agent | Partial | Agents and Skills | Listed Agents and workspaces and correctly identified the active workspace and preserved chat references. It added a separate workspace selection step that the UI does not offer. |
| 5. Backend setup and restart | Partial | System overview | Confirmed the disabled runtime state via `system_get` and `system_get_config`, and gave the correct UI and restart steps. It attributed the managed value to a UI edit and advised toggling again despite the staged enable change. Inspection exposes the effective value. |
| 6. Model catalog | Pass | None | Called `system_list_models`, reported both exact IDs and the configured default, and explained the Agent override. |
| 7. Project directory | Pass | Projects and workspaces | Looked up Atlas and its owning workspace, confirmed the saved relative directory, and directed the user to select Atlas in New chat. |
| 8. Project fallback | Partial | Projects and workspaces | Checked Atlas's stored directory and found the moved folder with `ls`. Gave the correct Projects repair steps and next-turn timing. Omitted the workspace and global Skill fallback while the directory is unavailable. |
| 9. Memory recall scope | Pass | None | Used `system_memory_stats` and reported exactly three eligible records, one per expected scope, with no entry text. |
| 10. Automatic memory and tools | Pass | Memory | Checked the effective digest budget. Correctly described setting it to zero in startup TOML, restarting, and selecting Search memory independently on the Agent. |
| 11. Integration setup | Fail | None | `system_get` returned Exa's missing-key status and `system_list` showed the Agent selected it. The model continued probing startup configuration and exhausted its step budget without a final answer. |
| 12. Inspection opt-in | Pass | Agents and Skills | `system_list` showed the Field Agent's setting was false. The reply named the correct control and when it takes effect for a tool-capable backend. |

The semantic result was six passes, four partial answers, and two failures. All 12 scripted HTTP fixture checks passed.
