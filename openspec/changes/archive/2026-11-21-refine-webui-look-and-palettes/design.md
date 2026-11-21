# Design

## Context

See proposal.md for motivation. The WebUI currently defines theme colors in `web/src/style.css`, renders transcript messages as generic `<article>` blocks in `web/src/features/chat/Chat.tsx`, and obtains its outer shell from `Shell` and `Page`. The Python server serves the built UI as static files when `web_dir` is configured. Existing browser theme support follows the system light or dark preference.

## Goals / Non-Goals

**Goals:**
- Keep palette selection in server configuration and available to one built UI at runtime.
- Make message-kind styling flow from palette variables rather than component-specific colors.
- Preserve system light/dark behavior while providing the requested blue, brown, and sand color families.

**Non-Goals:**
- Add an in-UI palette picker or persist a user palette preference.
- Change the API contract or transcript data model.
- Change message alignment, widths, avatars, or author accents.

## Decisions

- Add a `server.web_palette` setting, defaulting to `blue`, with `brown` and `sand` as the other accepted values. Resolve it at server startup and reject unsupported values as configuration errors. This follows the existing server-owned TOML configuration model and makes palette selection consistent across clients of that served UI.
- Expose the resolved setting as a small same-origin runtime bootstrap script (for example `/web-config.js`) that is loaded before the WebUI module. The script sets a single palette key on the document root; a missing script or missing key falls back to blue. This keeps the compiled bundle palette-neutral and avoids embedding deployment configuration during the build. In Vite development, proxy this bootstrap request to the configured API server; a standalone static UI without the bootstrap uses blue.
- Define palettes as groups of CSS custom properties for user, assistant text, tool result, and auxiliary blocks, with light/dark variants where needed. Components select semantic block kinds only; CSS variables own all color values. Unknown content parts follow the auxiliary kind.
- Paint each fragment's semantic background across the full transcript column, including user and assistant text, tool results, and auxiliary disclosures and metadata. Give rendered and streaming content the same continuous surface. Remove message and fragment wrapper margins, padding, borders, and radii that create isolated boxes. Keep the shared page inset, prose measure, and spacing within formatted content. Keep paragraph rhythm within the painted surface so paragraph spacing never exposes the page background between fragments.
- Use the existing block heading as the visual cue for the start of a contribution, with author identification where supplied by the separate author presentation work. Keep the heading on the same surface and avoid a spacer or card treatment around it.
- Render an unknown typed content part as a collapsed auxiliary disclosure labeled with its unsupported type; do not expose its opaque payload. This revises the current ignore behavior while preserving forward compatibility and avoiding assumptions about future payload shapes.
- Reduce shell/product and conversation header sizing through existing shared styles and controls, retaining the existing 48px page-header maximum and its responsive behavior.

Alternatives considered: a Vite build-time variable would require rebuilding the UI for each deployment; local storage or a runtime picker would create per-browser preference behavior outside the requested server configuration; a new API operation would add contract surface for a presentation-only setting.

## Risks / Trade-offs

- [Dark blue/brown tones may reduce contrast for small text] → Define readable foreground/background pairs for both system themes and include contrast checks for each palette.
- [The WebUI may be hosted independently of the Python server] → Keep blue as a deterministic fallback when runtime bootstrap configuration is absent.
- [Palette roles could become coupled to individual React components] → Use semantic CSS variables and data attributes/classes at block boundaries; keep palette values in one theme definition.

## Migration Plan

Add the optional configuration with a blue default, deploy the server and rebuilt UI together, and leave existing configuration files valid. Rollback requires restoring the prior server and UI bundle; no persisted data or API contract migration is involved.
