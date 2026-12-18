# Design

## Context

The native catalog couples HTTPS endpoints and stored keys to static tool factories. The v1 Integration schema requires both endpoint and credential status. Core already combines IntegrationContribution values with the turn registry and assigns authors by integration ID and operation key. Roles currently inherit all catalog entries.

## Goals / Non-Goals

Keep one contribution path for Native and MCP. Preserve workspace, memory and system permission checks in their current owners. Local processes run on the aodev host. Hosted MCP services are in scope. Controlling an application on a separate workstation through an aodev bridge is deferred.

## Decisions

### Contract and persistence

Keep the existing native endpoints and schema intact so older clients never submit new MCP entries as preselected native connections. Under the optional mcp-integrations capability propose a sibling /v1/mcp-integrations collection with detail, test, tools, refresh and authorization operations. Specify paths, errors, strict request variants and capability dependencies in OpenAPI before implementation. Merge both lists in the WebUI and server selection resolver. Reuse ordered integration IDs, including role pins and exclusions. Preserve legacy omission semantics. Use globally distinct opaque IDs independent of names and paths.

Store versioned connection records, encrypted secret fields, Skill links and the last complete tool snapshot separately from native settings. Commit edits atomically. Reject removal while explicitly referenced, including archived settings. Keep detached Skills and historical authors. Bind secrets to connection and destination. Clear affected secrets on executable or origin changes and invalidate grants on authorization target changes. Never copy a native Linear key implicitly.

### Provider boundary and UI

Define a server-side provider protocol for metadata, readiness, inspection and contributions. Adapt the existing native factories and implement MCP through the official Python SDK. Keep process ownership and authorization outside core. A shared base class for all built-ins would duplicate workspace permission checks and turn-specific setup.

Follow the Skills navigation layout, group headings, keyboard focus, filters and narrow layout. Preserve direct links and independent loading and failure states. Use Settings, Tools and Skill views for MCP. Show the command or destination and explain that enabling a connection grants all advertised operations, including future additions. Show last discovery separately from live connection state. Support explicit bulk selection and preserve manual choices across refreshes.

### Connection ownership

Use a per-session manager keyed by session ID and integration ID. A single owner task enters and exits SDK contexts, serializes initialization and protects active calls with leases. Run stdio via an argument vector with minimal environment and explicit additions. Only operator configuration can define commands. Do not expose process creation through agent change plans. For HTTP, negotiate a separate client session per key. Never assume the upstream application isolates documents.

A successful test or refresh may populate the cache using a short-lived probe. With a valid cache, prepare the turn without spawning a process. Otherwise discover on the first eligible turn. At first use initialize, negotiate and reconcile the live tool list before dispatch. Cache by configuration revision and authorization scope, refresh on list changes and explicit requests, discard obsolete responses. Preserve turn snapshots across ordinary edits, drain old leases before replacing a connection and fail closed on revoked access. Discovery failure isolates the affected integration.

Start a configurable idle timer after the last call, with a proposed default of 15 minutes. Cancel it on use. On expiry, session end, configuration retirement or shutdown close the SDK session and reap owned children with bounded escalation. Leave GUI applications running. Track lost state across reconnects and warn before relying on prior documents. Never replay an uncertain call.

### Tools and results

Collect all pages before publishing. Keep the remote name as operation key. Derive a backend-compatible alias from a short deterministic digest of the stable connection identifier followed by the original remote tool name; sanitize or truncate only incompatible/overlong names with a short fallback name digest. Check against native, built-in and other aliases. Freeze routing and schemas per turn. Preserve regular tool events, history and managed Skill precedence. Map protocol errors and tool failures separately. Bound payload bytes and call duration independently of tool count. Reject oversized catalogs explicitly rather than silently dropping entries.

Convert text and structured data to bounded ToolResult text. Mark unsupported content by MIME type and omit raw bytes. Treat returned content and descriptions as untrusted data. Do not promote server instructions to system prompts.

### Transport and credentials

Use Streamable HTTP over HTTPS with optional anonymous, Bearer, API key header or OAuth access. Validate destinations including discovery metadata and redirects, deny private network targets by default and permit only explicitly trusted local exceptions. Restrict configurable header names and prevent credential forwarding across origins. Validate OAuth metadata and issuer, bind single-use state to operator, connection, resource and callback, use PKCE S256 and dynamic registration, serialize token refresh and clear grants on disconnect. Keep secrets out of argument vectors, diagnostic output and model context. Redact known secret values and discard raw process stderr from user-facing errors.

## Risks / Trade-offs

- Full catalogs can exceed model budgets → report incompatibility and surface tool counts. Defer selective discovery.
- An enabled server can execute code with host privileges → restrict administration, document trust and use scoped application permissions.
- Independent clients may target one GUI document → use isolated test files and clearly distinguish headless state from shared GUI state.
- Idle cleanup can discard unsaved work → document saving before idle and signal state loss.

## Migration Plan

Add tables and indexes without rewriting native configuration. Deploy behind the capability and exercise pre-upgrade agents and roles before enabling new connections. On rollback disable MCP, drain processes, revoke grants and retain encrypted records. Before reverting to a binary unaware of MCP IDs, restore a matching pre-upgrade backup or export and remove new references under the upgraded server.

## Acceptance evidence

Use normal agent calls in a disposable workspace for all three local profiles. Create an octahedron centered at the origin with vertices at +/-50 on each coordinate axis. Inspect it in a second turn, rotate 30 degrees around Z in a third, then save and reopen. Verify six distinct vertices, twelve equal edges of length 50 times sqrt(2), eight equilateral triangular faces, two faces per edge and volume 500000/3 cubic units for solids. Compare within documented numerical tolerance and verify the transform. Record versions, tool names, geometry evidence and output locations outside version control.

Use Blender mesh inspection, SolidCraft body_topology and measurement, and independent CADCraft drawing inspection. CADCraft is a drafting application rather than a solid modeler; a 3D edge representation is sufficient for its check. Assemble the octahedron in the drawing using the available 3D operations (for example eight closed triangular `3dpoly` contours sharing the six vertices and twelve edges), inspect it independently, then save and reopen. If face entities are representable, verify the eight preserved triangular faces as well; do not count unrelated 2D outlines as faces.

Use Linear's [hosted MCP](https://linear.app/docs/mcp) with read-only authorization. Compare a known project and issue by stable IDs with the native adapter under equivalent permissions. Check independent disconnect without writing to the workspace.

### Reproducible local connection examples and octahedron check

Start an authenticated server (MCP connections are enabled by default; toggle
`[server] mcp_enabled` in **System → Server** or set `AODEV_MCP_ENABLED=0` to
disable them after restart) and register each local profile through
`POST /v1/mcp-integrations` (or **System → Integrations**). The workspace argument is a disposable
directory outside version control. Use the installed absolute command paths below; on another host
substitute the equivalent installation paths.

- **Blender** (5.2.2 with the `lab_blender_org.mcp` extension enabled): start the bridge in the
  background with `blender --background --online-mode <workspace>/octahedron.blend --command
  blender_mcp` (or enable the extension's auto-start in an interactive Blender window), and register
  the stdio MCP server that talks to it:

  ```json
  {"name":"Blender","transport":{"type":"stdio","command":"/Users/bormotov/.local/share/blender_mcp/mcp/.venv/bin/blender-mcp","args":["--transport","stdio"]}}
  ```

- **CADCraft** (0.22.1 headless): grant the disposable workspace and register:

  ```json
  {"name":"CADCraft","transport":{"type":"stdio","command":"/Applications/CADCraft.app/Contents/MacOS/cadcraft-cli","args":["mcp","--headless","--automation-read-root","<workspace>","--automation-write-root","<workspace>"]}}
  ```

- **SolidCraft** (0.67.1 headless): grant the disposable design path and register:

  ```json
  {"name":"SolidCraft","transport":{"type":"stdio","command":"/Applications/SolidCraft.app/Contents/MacOS/solidcraft-cli","args":["mcp","--headless","--allow-path","<workspace>"]}}
  ```

For each local profile, enable only that connection on a tool-capable agent and run three ordinary
agent turns in a fresh disposable session:

1. Create an octahedron centered at the origin with vertices at
   `(+50,0,0)`, `(-50,0,0)`, `(0,+50,0)`, `(0,-50,0)`, `(0,0,+50)` and `(0,0,-50)` in a new
   disposable document; save it in `<workspace>`, then inspect and report the six vertices, twelve
   edges and eight triangular faces.
2. In a second turn, inspect the saved document again and record the tool names and geometry
   evidence. For Blender use the mesh inspection tools; for SolidCraft use `body_topology` and
   measurement; for CADCraft inspect in an independent drawing session and verify the six vertices
   and twelve edges of its 3D representation. If face entities are supported, also verify the
   eight triangular faces, for example through a face-preserving DXF import round trip.
3. In a third turn, rotate the octahedron 30 degrees around the Z axis, save and reopen the document,
   and report the transform and the reopened vertices/faces (or vertices and edges for CADCraft's
   edge-based 3D representation). Verify the reopened geometry is the rotated version and that the
   same session connection was reused.

Export the reopened solid as JSON evidence with `vertices: [[x,y,z], ...]` and `faces: [[i,j,k], ...]`
(three indices per oriented triangular face), then run the deterministic checker:

```sh
uv run python scripts/verify_octahedron.py <workspace>/evidence.json --rotation-z 30
```

The checker verifies exactly six distinct vertices, twelve edges each belonging to two faces with
consistent orientation, eight equilateral triangular faces, all edge lengths equal to
`50*sqrt(2)`, every vertex at radius 50 from the origin, centered at the origin, and volume
`500000/3`. Numeric tolerance is `0.01` model units for coordinates/edges/radius and `0.1%` relative
for volume. It rejects a wireframe (no faces), a missing face and unequal edges; the rotated
reference solid passes when `--rotation-z 30` is supplied. `devtools/tests/test_octahedron_check.py`
covers those cases. Record application versions, exact tool names and evidence paths outside version
control. For CADCraft, accept a reopened 3D edge representation with six vertices and twelve edges;
if its installed version also preserves faces, record that stronger result.

### Measured local results and release checks (2026-12-18)

All disposable evidence, logs and generated credentials live outside version control under
`/tmp/aodev-interop/` and `/tmp/aodev-mcp-profile/`.

- **Blender 5.2.2 LTS** (`lab_blender_org.mcp` add-on; external `blender-mcp --transport stdio`
  server). The connection discovered 26 tools including `execute_blender_code`. The bridge ran as
  `Blender --background --online-mode --command blender_mcp`; the integration runtime kept one live
  connection across four `execute_blender_code` calls. It created `octahedron.blend` with six
  vertices, twelve edges and eight triangular faces, inspected the mesh, applied a 30° Z rotation,
  saved, reopened and exported `evidence.json`. Reopened rotation was `[0, 0, 30.0000008]°` and the
  reopened vertices were rotated (for example, the +X vertex became
  `[43.301269531, 25.0, 0.0]`). `scripts/verify_octahedron.py evidence.json --rotation-z 30`
  passed with edge lengths `70.7106773`–`70.7106777` (expected `70.7106781`) and volume
  `166666.6629` (expected `166666.6667`). Evidence:
  `/tmp/aodev-interop/blender/work/`.
- **SolidCraft 0.67.1** (headless `solidcraft-cli mcp`). The runtime discovered `call_command`,
  `inspect_design`, `body_topology`, `measure`, `model.mesh` and related tools. It inserted a
  six-vertex, eight-triangle OBJ mesh (`file.insert_mesh`), rebuilt it as an editable solid
  (`mesh.convert`), and saved `octahedron.sc`. After a full runtime restart it reopened the file
  (`doc.open`), measured a single closed body with 6 vertices, 12 edges, 8 planar faces, one shell
  and volume `166666.6666666667 mm³`, rotated it with `solid.move` (30° about Z), saved and
  reopened again. Final `body_topology` reported 12 edges each `70.71067811865477` and 8 planar
  faces; `model.mesh` exported six vertices and eight triangles that pass
  `verify_octahedron.py --rotation-z 30` with edge lengths `70.7106781` and volume
  `166666.6667 mm³`. Evidence: `/tmp/aodev-interop/solid/work/`.
- **CADCraft 0.22.1** (headless `cadcraft-cli mcp`). CADCraft is a drafting application, not a
  solid modeler, and its MCP/495-command catalog has no direct 3D face or mesh creation command;
  per the clarified acceptance, a 3D edge representation is sufficient. The native `3dpoly` path
  assembled the octahedron as eight closed triangular 3D polylines on the six vertices (24 stored
  `VERTEX` records); after `save` and reopening the DXF, `inspect_drawing` and `query_entities`
  retained all eight closed `3D Polyline` entities with the twelve octahedron edges. Evidence:
  `/tmp/aodev-interop/cad/work/octahedron.dxf`.
  As a stronger face-preserving check, CADCraft's DXF reader/writer also preserves `3DFACE`
  entities. The runtime opened a disposable six-vertex octahedron DXF containing eight triangular
  `3DFACE` entities (the fourth corner repeats the third), inspected 8 `3D Face` entities, selected
  all eight handles and ran `rotate` with `base [0,0]` and `angle 30`. After `save`, a fresh runtime
  reopened the written DXF and `inspect_drawing` reported 8 `3D Face` entities with the rotated
  corners; the written DXF contains 8 `3DFACE` records and no face-dropping fallback. Geometry
  exported from the reopened 3D faces gives 6 vertices and 8 faces that pass
  `verify_octahedron.py --rotation-z 30` (edge lengths `70.7106781184`–`70.7106781185`, volume
  `166666.666665`). Evidence: `/tmp/aodev-interop/cad/facecheck2/`. Direct face creation via
  `3dpoly` remains unsupported.
- **Hosted Linear**. The native catalog entry was `ready` using the operator's local encrypted Linear
  API key (copied with its key file into a disposable database outside version control). The same
  operator key was explicitly supplied as a bearer token to Linear's documented hosted MCP
  read-only endpoint `https://mcp.linear.app/mcp/readonly`; this was not implicit reuse from the
  native catalog. The hosted connection probed `ready` with 48 advertised tools and no create,
  update, delete or archive tools. A read-only `ListProjects` call matched the native adapter's
  single project by stable UUID, and a read-only `ListIssues` call matched a known issue by stable
  UUID and human identifier (6 issues returned by each adapter). Redacted identifiers:
  project UUID digest `555c8b527bdb`, issue UUID digest `6c9b9e4edf6b`, issue identifier digest
  `14b0d83ef0b3`; the native adapter does not expose a project human identifier. The temporary MCP
  connection was then removed (independent disconnect), and the native adapter still reported
  `ready` and returned the same issue UUID through `linear_get_issue`. No write operation was
  invoked and no raw workspace object identifiers were recorded.

Release checks: `just api-lint`, `just py-lint`, `just web-lint`, `just web-gen-check`,
`just docs-memory-check` passed; `just py-test` passed (2803 passed, 16 skipped);
`just conformance-py` passed the native-only run (148 passed, 114 skipped); the MCP-enabled profile
passed with the disposable stdio and auto-consenting HTTPS OAuth fixtures (156 passed, 106 skipped,
then 8 MCP tests passed after server restart); `just web-test` passed (705 tests); `just web-e2e`
passed (57 passed, 1 skipped); and the MCP WebUI screenshot subjects were regenerated and visually
reviewed in light/narrow layouts.
