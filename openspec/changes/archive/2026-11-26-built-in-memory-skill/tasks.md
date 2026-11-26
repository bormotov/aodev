# Tasks

## 1. Ship the memory guide

- [x] 1.1 Author the short English `using-memory` Skill in the installed built-in layout using the implementation and prior specs identified in the design. Review the situation-based description and guidance against the design's manual or model-based checks.
- [x] 1.2 Use the built-in discovery path to test the shipped Skill's origin, reference, and nonempty Markdown. Spell tool identifiers consistently and test every name referenced in the shipped description and body against the actual registry, using a fully enabled fixture so unavailable selections cannot produce false failures. Verify an unknown name fails the check.
- [x] 1.3 Build the server wheel with `uv build --package aodev-server --wheel` and verify discovery from the installed package while running outside the checkout. Adjust package inclusion only if the installed Markdown is missing.

## 2. Deliver guidance in ordinary turns

- [x] 2.1 Wire the automatic contribution through the shared CLI and server composition path. Verify via prompt and loader tests that the guide is listed once with its description and built-in origin, its body loads only on request, and existing same-name attachments or integrations retain their precedence.
- [x] 2.2 Verify regular server and persistent CLI entry points with a memory-enabled agent on a clean installation and a resumed agent from before the change. Check that saved references and tool selections are preserved. Cover an unavailable guide, no selected tools, a backend without tool support, conformance, and ephemeral CLI without an automatic contribution.

## 3. Deliver guidance in lifecycle saves

- [x] 3.1 Use the originating turn's effective built-in guide in the existing save instructions. Assert that a save request receives the body outside the untrusted activity block, that a missing guide or a non-built-in namesake uses the existing instructions, and that the registry remains limited to the selected memory tools.
- [x] 3.2 Verify the server idle and persistent CLI exit paths with the new guidance. Run the focused Skill discovery, ordinary turn, CLI, and memory-save tests and record the results of the design's manual or model-based checks in the implementation handoff.
