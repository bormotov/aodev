# Design

## Context

Managed Skills are records behind the Skill store protocol. The SQLite store already serializes name checks and preserves attachment integrity in transactions. Workspace Skills are packages or flat files across three recognized source directories. Live turns discover them on disk, while the HTTP disk catalog and attachment validation use startup data. The Skills screen and agent picker consume the same paginated Skill APIs.

## Goals / Non-Goals

**Goals**

- Use the existing Skill identities, attachment rules, and generated HTTP types.
- Bind one user decision to a bounded and immutable source snapshot, a destination, and the current state of any replacement.
- Keep source retrieval in the Python server's composition layer and storage details out of the node-agnostic contract.

**Non-Goals**

- Provider credentials, batch installs, and a new runtime mechanism for opening or executing imported reference files.
- Changes to agent workspace tools or to the constant disk trust policy.

## Decisions

### Retrieve public GitHub objects at one commit

Parse only supported HTTPS `github.com` forms. Construct outbound URLs against the fixed GitHub API origin and reject redirects, credentials in URLs, query strings, and fragments. Resolve branch, tag, and commit links against GitHub with bounded handling of slash-containing refs and paths. Verify public repository visibility and use immutable tree and blob identities for all reads after resolution. Tree modes distinguish regular files from symlinks, executables, and submodules. Prefer this bounded object fetch to cloning or downloading full archives, which would import a wider set of content and add filesystem staging during preview. [GitHub commits API](https://docs.github.com/en/rest/commits/commits) · [GitHub trees API](https://docs.github.com/en/rest/git/trees)

Use a bounded Markdown reference parser for local links, reference definitions, and standalone inline-code paths. Resolve paths relative to the referring file, follow eligible Markdown companions once per path, and preserve their relative layout. Accept UTF-8 documentation and data extensions such as Markdown, plain text, JSON, YAML, TOML, CSV, and TSV. Check file mode, permitted extensions, text decoding, binary control bytes, and script markers such as shebangs. Reject reserved paths, hidden path segments, destination collisions including case and Unicode aliases, and paths escaping the package. Suggested initial ceilings are 64 files, 256 KiB per file, 2 MiB of installed text, and a shared deadline and request budget for upstream lookups. List excluded references and reasons. If a repository search or manifest cannot be completed within its bounds, fail preview so the review can describe the complete result.

### Keep the preview on the server

Store the bundle and reviewed destination state in a bounded, expiring in-memory registry keyed by a random opaque ID and the authenticated viewer. Keep successful results for the preview lifetime so a retry after a lost response returns the first result. Serialize confirm and cancel for each ID. A restart requires new previews. Returning a server-side handle keeps the confirm request small and avoids accepting editable client copies of the source payload. Start with a 15-minute lifetime and enforce both global byte and per-viewer count limits.

Use strict target and action unions and existing problem responses. Document invalid input as `400`, unknown or other-viewer previews as `404`, known expired or cancelled previews as `410`, and name, action, or destination revision conflicts as `409`. Report upstream timeouts and availability failures distinctly from invalid Skill content. Never put source contents or remote response bodies in install logs.

### Store managed bundles transactionally

Reuse managed name normalization and the store's transaction boundary for create and replace. Persist provenance and the relative text files with a foreign key to the managed Skill ID and cascade on deletion. For replacement, compare the current record and bundle against the preview fingerprint inside the transaction, keep its ID and reserved project label, and replace the imported content and provenance together. Preserve historical duplicate records and report multiple matches as a conflict that requires resolution. Model ordinary Skill edits and imported bundle persistence independently so existing authoring and attachment reads keep their normal behavior.

### Publish a discoverable workspace package

Bind installation to the active configured root and the existing workspace ID. Catalog-only roots and project directories never become install targets. Workspace eligibility comes from the configured Skill context and filesystem access, independently of model workspace tool flags. Scan the selected workspace's recognized Skill sources for name conflicts immediately before preview and again before confirmation. Refuse a replacement if discovery or inventory cannot safely establish the affected entries.

Create new packages below `.agents/skills` with a safe, server-generated directory component. Replace an existing package at its current source and location. For a flat Skill, convert it to a package in the same source and retire only the reviewed flat file. Include a reserved workspace metadata file containing provenance and show that file in the write manifest. Show all existing files affected by replacement, including companions that will be removed. Recheck the approved paths and content before publication and reject symlinks and unsafe filesystem aliases.

Stage under a hidden same-filesystem sibling and serialize publication per workspace. For replacement, use a recoverable sequence of renames with a durable journal and backup. Coordinate service discovery with publication. Restore the previous state on a pre-commit failure and reconcile interrupted transactions before startup discovery. Treat the commit as successful once the new package and its metadata are durable. Update the catalog and qualified-reference lookup from the affected paths at that point. This keeps the existing startup snapshot semantics for unrelated disk changes and makes the installed Skill immediately attachable.

### Keep the UI within the Skills screen

Use the existing connection capabilities, form, dialog, problem, and safe Markdown patterns. Use generated types for target, preview, decision, and result payloads, and invalidate the existing Skill queries after success. The existing managed and disk list rows can display provenance from their own API responses. The server resolves conflicts so the browser can use the preview as its review record.

## Risks / Trade-offs

- GitHub latency, rate limits, or incomplete trees → bound calls and expose a retryable fetch error or request a more specific link.
- Imported instructions remain untrusted → render with the current safe Markdown policy, use a narrow text allowlist, and preserve the existing instruction-only treatment at runtime.
- A checkout can be edited outside the service → bind approval to the reviewed install paths and content, revalidate under the publication lock, and reject changes detected before commit. The service lock coordinates server operations. External filesystem processes may observe intermediate renames during a flat-file conversion.
- Temporary preview state is lost on restart → show a fresh-preview action and preserve the entered link and destination.

## Migration Plan

Add an ordered SQLite migration that creates bundle and provenance storage and preserves all existing Skill IDs and attachments. Verify migration from the previous schema and retain the repository's versioned backup procedure. Deploy the feature behind the new capability. Recover any interrupted workspace publication before discovery on startup. For database rollback, stop the server and restore the verified pre-migration backup with matching code. This discards later database writes. Successfully installed workspace packages remain ordinary discoverable Skills when running older code.
