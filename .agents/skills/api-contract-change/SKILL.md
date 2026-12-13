---
name: api-contract-change
description: Change aodev HTTP operations, schemas, capabilities or streaming events across OpenSpec, OpenAPI, conformance, implementations and generated clients.
---

# Evolve the aodev contract

1. Read the relevant OpenSpec change, [API instructions](../../../api/AGENTS.md)
   and [conventions](../../../api/CONVENTIONS.md). Establish the intended behaviour
   and version before implementation. Keep v1 additive and resources node-agnostic.
2. Edit `api/openapi.yaml` and applicable `api/schemas/` sources first. Check operation
   IDs, strict requests, examples, errors, optional capabilities and older clients.
   For streams describe transport, ordering and replay where applicable.
3. Add HTTP-only coverage in `api/conformance/` for the success path and relevant
   errors. Gate optional behaviours on advertised capabilities. Check that the chosen
   fixture actually exercises the new tests.
4. Implement in the active server and adapters. Regenerate the installed description
   when its inputs change with
   `uv run --package aodev-devtools aodev-devtools api gen-system-info`.
   Run `just api-lint` and [conformance](../run-conformance/SKILL.md).
5. Run `just web-gen`, review the generated diff and adapt consumers.
   Run `just web-gen-check` and the checks for touched projects. Resolve generation
   failures in the source contract or generator. Report any untested capabilities.
