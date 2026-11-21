# Tasks

## 1. Compact headers

- [x] 1.1 Reduce product and conversation header vertical spacing, badge dimensions, and session action button sizing; verify header component and style tests cover the compact layout and existing accessibility labels.
- [x] 1.2 Update shell and conversation header layout tests for narrow and desktop widths; verify the shell header remains within its documented 48px page-header maximum.

## 2. Borderless transcript document

- [x] 2.1 Remove transcript card borders and corner framing and use spacing plus background tone boundaries; verify transcript style tests assert borderless message blocks.
- [x] 2.2 Mark reasoning, tool call, generation metadata, tool result, and unknown-content rendering boundaries for semantic styling; verify transcript tests exercise each auxiliary content kind.

## 3. Semantic color roles and blue palette

- [x] 3.1 Define semantic CSS variables for user, assistant text, tool result, and auxiliary blocks and apply them at transcript boundaries; verify tests assert each role receives its semantic style without component color literals.
- [x] 3.2 Make blue the default palette with light and dark theme values; verify palette styling passes existing light/dark contrast checks and web style tests.

## 4. Runtime palette configuration and additional palettes

- [x] 4.1 Add validated `[server].web_palette` configuration with a blue default and a same-origin runtime bootstrap script; verify server config tests cover all allowed values, defaulting, and invalid-value startup errors.
- [x] 4.2 Load runtime palette configuration before the WebUI initializes and use blue when the bootstrap value is absent; verify web tests cover configured and fallback startup behavior.
- [x] 4.3 Add brown and readable light sand palette variables without component-specific color changes; verify light/dark contrast checks and visual review screenshots cover all three palettes.
- [x] 4.4 Document the palette setting and its default in the example configuration and user-facing configuration docs; verify the example parses and names the supported palette values.

## 5. Continuous document surface

- [x] 5.1 Make stored messages and live transcript fragments contiguous full-column bands. Remove wrapper gaps and padding while preserving the prose measure, block headings, and Markdown paragraph spacing. Add browser assertions for shared horizontal edges, touching bands, and no added fragment padding across message boundaries and within an assistant reply.
- [x] 5.2 Run `just web-shots` and review the desktop and narrow conversation views in blue, brown, and sand. Use a transcript with successive authors and mixed content kinds in one reply to verify that palette transitions and headings remain readable on one continuous surface.
