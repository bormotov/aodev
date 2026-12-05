# Proposal

## Why

The session API exposes chat commands, but the WebUI composer cannot discover or run them. Users also need to see which commands ran, which prompts reached the agent, and what system actions returned.

## What Changes

- Offer an accessible, keyboard-operable slash menu for the current session. Filter by command name as the user types and show each command's kind icon, name, description, argument hint, and source. Preserve literal leading slashes through the existing escape syntax.
- Show system commands in the transcript with their invocation name, source, and outcome. Display running, done, and failed states, compaction results, and available search results.
- Show template commands in the transcript with their original command line and source. On expansion, show the submitted prompt with inserted arguments in bold and a `<default>` marker at applicable argument positions when called without arguments.
- Give system and template commands distinct variants of the same sheet-and-slash icon, with kind-specific tooltips and accessible labels.
- Scope the change to desktop chat. Command authoring, commands shipped by skills or integrations, voice, and mobile rendering are out of scope.

## Capabilities

### New Capabilities

### Modified Capabilities

- `webui`: Add session command discovery and submission to the composer, and show command invocations in the transcript.
- `chat-commands`: Persist additive template display metadata alongside the authorized user message so the original invocation and substitution positions survive reloads.

## Impact

- Desktop chat composer, transcript, generated WebUI API types, and session event handling.
- The existing command catalog, invocation history, session event stream, and versioned turn submission provide discovery, execution, and outcomes. The message-read contract gains optional template display metadata. Existing messages remain readable without it.
