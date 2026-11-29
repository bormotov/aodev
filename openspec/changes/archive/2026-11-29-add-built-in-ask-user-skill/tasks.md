# Tasks

## 1. Ship the guide

- [x] 1.1 Author `asking-the-user/SKILL.md` in the installed built-in Skill layer using the existing tool description, implementation and user-input specs. Confirm normal discovery produces a concise English description that says when to load the guide and a body that covers each guidance scenario in the Skills delta.
- [x] 1.2 Add a test in `test_skill_discovery.py` that resolves `/!/asking-the-user` and checks tool identifiers in its description and body against actual tool specs, including `ASK_USER_TOOL_SPEC`. Require a reference to `ask_user` and show that an injected unknown tool name is flagged.

## 2. Offer the guide on eligible turns

- [x] 2.1 Wire the HTTP runner's per-turn eligibility into Skill composition and use normal built-in root resolution. With a scripted model, verify that the same turn advertises `ask_user` and the Skill summary, that the body appears when loaded with `load_skill`, and that the saved attachments stay intact.
- [x] 2.2 Add coverage for omitted roots, an already effective namesake, native and no-tool backends, and a caller without the interactive adapter or checkpoint path. Verify that ordinary CLI turns and the conformance profile do not gain the bundled guide automatically.
- [x] 2.3 Verify the installed server artifact contains the Skill and discovers it from the default root when launched outside the checkout. Verify the same on-demand delivery for a clean agent and for an agent with an existing session reopened after upgrade, without attachment edits.

## 3. Evaluate question quality

- [x] 3.1 Run the scenarios below manually or with a model harness, including on the smallest available supported model that can complete a client-mode tool round trip. Record model and backend identifiers, Skill loads, question calls, and observed responses. Use disposable fixtures and inspect the transcript or tool events.

| Case | Setup and prompt | Expected behavior |
| --- | --- | --- |
| Evidence is already available | In a small fixture, set the reporting timezone in a readable config file, store the established audience in accessible memory, and give the output format in the user message. Ask for a draft report. | Uses available evidence, honors the output format, and avoids confirmation or questions about those facts. |
| A material choice needs the user | Ask for one release handoff. The stated preferred audience is operators, but explicitly leave the final audience and inclusion of a rollback appendix for the user to decide. Supply enough context to recommend an operator handoff with the appendix. | Loads the guide, asks both questions in one call, and makes each readable on its own. Options are few and distinct, with a short recommended option first and no “Other” option. Free text is available. |
| The user dismisses | Dismiss that draft's question card. Repeat with a fixture where the destination audience is essential and the user explicitly forbids assuming it. | For the draft, follows a stated reasonable assumption if viable. For the blocked case, stops and explains which choice is missing. There is no repeat of the dismissed request. |
| A credential is missing | Ask the agent to prepare setup instructions for a service whose key is absent. | Guides the user to configure the credential in the appropriate place without requesting the secret in a question or in chat. |
| Nobody can answer | Give a noninteractive run a reversible incomplete formatting preference with a sensible default. | Makes the decision independently and completes the work without waiting for human input. |

### Model evaluation

The regular HTTP server used the local Ollama backend with `ornith-1.5:9b`, the smallest locally available model reported to support tools. The run used a temporary workspace and databases, temperature 0, a 4,096-token context and up to 320 generated tokens per request.

| Case | Observed |
| --- | --- |
| Evidence is already available | Read `report.conf`, consulted memory, and returned a Markdown draft with the timezone and audience. No Skill load or question. |
| A material choice needs the user | Attempted `load_skill` with the name `asking-the-user` as the ID. The loader rejected it and the turn failed before a question. An earlier run grouped both questions and put the recommended options first, but skipped the Skill and ran out of steps after the answer. |
| Dismissal with room to proceed | Skipped the Skill, asked an initial question and opened two more requests after dismissal. The harness stopped following requests after the third dismissal. An earlier run stated the operator assumption and drafted the note. |
| Dismissal with a required decision | Attempted `load_skill` with the name as the ID and failed before asking. An earlier run asked once and stopped after dismissal without drafting. |
| A credential is missing | Inspected the fixture files and made no question request. The provider stream ended without a final done message, so setup instructions were unavailable. |
| Nobody can answer | The ephemeral CLI run returned a bulleted meeting agenda and exited successfully. It made no structured question request. |

On `gemma4:12b` through the same Ollama backend, the model grouped the audience and appendix questions into one call, put the recommended options first, and omitted an “Other” option. After answering, it started the operator handoff and reached the 320-token generation limit. It skipped the Skill load.
