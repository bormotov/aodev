# Proposal

## Why

Agents can pause an active turn to ask structured questions through the HTTP API, but the WebUI leaves users without a way to see or resolve the wait. Users need to answer directly in chat and see what they answered when they return.

## What Changes

- Show one inline, agent-attributed question card per request, with literal question text, single- or multiple-choice options and their descriptions, and a free-text alternative for each question.
- Let users submit answers for the entire card or dismiss the request. Either action lets the original turn continue.
- Keep resolved cards in the transcript with the original questions and accepted answers or the dismissal outcome.
- Show when a session is waiting for user input in the conversation and session list. Restore pending cards when a user reloads or reopens the conversation, including when stream replay has expired.

## Non-goals

Plan approval, voice interaction, mobile-specific rendering, and notifications outside the page are out of scope.

## Capabilities

### New Capabilities

### Modified Capabilities

- `webui` gains structured questions, answer and dismissal controls, read-only question history, and wait indicators with recovery.

## Impact

The change affects WebUI chat rendering, active-turn recovery, session navigation, and their tests. It uses the existing `user-input` HTTP operations, event types, session metadata, and linked transcript results through the generated client types.
