# Proposal

## Why

The WebUI's large headers and isolated message surfaces consume space and make a conversation feel like a stack of widgets. A compact transcript should read as one document that several authors append to in order, with palette tones marking different kinds of content.

## What Changes

- Reduce the height and visual weight of the app and session headers, including badges and the session actions control.
- Render transcript fragments on one continuous document surface, with aligned edges and no gaps or added padding at fragment boundaries. Preserve ordinary paragraph spacing.
- Give user, assistant text, tool result, and auxiliary content distinct theme-variable backgrounds. Reasoning, tool calls, generation details, and unknown parts use the auxiliary tone.
- Add blue (default), brown, and readable light sand palettes, selected through application configuration and applied when the WebUI loads. Runtime palette switching is not included.
- Keep palette definitions extensible so adding a palette does not require component changes.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `webui`: Define configurable chat palette selection and role/part-based transcript presentation.
- `webui-shell`: Tighten the product header while preserving the existing compact page-header constraint.

## Impact

- WebUI styles and transcript/header components in `web/src/`.
- Python server configuration and static WebUI bootstrap/config delivery so a selected palette reaches the browser at load time.
- OpenSpec requirements and WebUI tests. No HTTP API contract change is expected.

Assumption: the palette is configured in the server's TOML configuration and delivered to the served UI as runtime bootstrap configuration, allowing one built UI bundle to use the configured palette.
