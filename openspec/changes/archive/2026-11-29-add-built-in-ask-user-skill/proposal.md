# Proposal

## Why

Agents can ask structured questions, but the tool description gives little guidance on when a question is worth interrupting the user or how to frame it. A built-in Skill puts that guidance in a short document that can be revised independently of the runtime.

## What Changes

- Ship a concise English built-in Skill with a description that tells agents when to load it.
- Offer it on demand in turns that can use `ask_user`, including existing agents and sessions after upgrade. No manual attachment is required.
- Teach agents to consult available evidence, ask only about material unresolved decisions, write self-contained questions, put the recommended option first, group related questions, and handle dismissal or execution without a user.
- Check tool names automatically and supply short scenarios for manual or model-based evaluation, including the simplest supported model that can make client-side tool calls.

## Capabilities

### New Capabilities

### Modified Capabilities

- `skills` gains a bundled, automatically offered guide for using structured user input.

## Impact

The Python server ships a new Markdown Skill and adds it to the model-facing Skill list on eligible turns. Existing user data and Skill attachments carry forward on upgrade. The structured input capability, tool contract, and UI are outside scope, as is tuning the guidance from real usage data.
