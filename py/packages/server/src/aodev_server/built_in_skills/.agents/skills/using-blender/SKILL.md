---
name: using-blender
description: Load when working with Blender MCP to choose an execution mode, inspect geometry and verify saved .blend files.
---

# Using Blender

## Choose the scene and execution mode

- For the open scene, use `execute_blender_code` against the connected Blender
  bridge. For a saved file, use `execute_blender_code_for_cli` with the absolute
  `blend_file` path. Use the callable names from the tool list, including their
  connection prefixes. Both execution tools accept Python as `code` and return
  a JSON-compatible dictionary assigned to `result`.
- Begin with read-only inspection of the intended scene or file. For a live
  scene, use `get_blendfile_summary_path_info` if offered, or read
  `bpy.data.filepath`, `bpy.data.is_saved` and the relevant objects. Check that
  these match the user's target before editing.
- MCP discovery confirms the external MCP server is reachable. Probe the
  bridge separately. For interactive use, enable **Allow Online Access** and
  the **MCP** add-on in Blender Preferences, then use **Start MCP Bridge
  Server** and open the intended scene. Check whether the configured port
  (usually 9876) is already in use. Reuse the correct running bridge.
- Use a background bridge when the user wants a persistent scene without a
  window and has authorized starting Blender. With the MCP add-on already
  installed and enabled, run the following in an authorized shell. To start
  with a saved scene, insert its absolute path before `--command`.

  ```sh
  /Applications/Blender.app/Contents/MacOS/Blender \
    --background --online-mode --command blender_mcp
  ```

- For CLI mode on macOS, configure `BLENDER_PATH` as the direct executable
  inside `Blender.app`. Work on a known saved input and write to the requested
  output path. The CLI helper can make a temporary copy of a matching dirty
  live file. For verification of the exact on-disk artifact, reopen it in a
  separate background Blender process with an authorized shell, or use the
  CLI tool on a separate saved copy of that artifact.
- Prefer the available MCP execution mode that reaches the right scene.
  Use direct shell execution only when the task and host permissions
  authorize it, for example to start an approved background bridge or run
  Blender on a specific file. Keep live scene inspection, edits and saving
  within the user's requested scope.

## Handle timeouts and uncertain results

aodev's per-connection **Tool call timeout** defaults to 330 seconds. The
Blender bridge and CLI can impose their own limits, commonly 300 seconds for
the bridge and 120 for the installed CLI helper. Setup, discovery and idle
cleanup have separate limits. If a call times out or the connection drops,
inspect the scene and output path before deciding whether to retry. A
mutation or save may already have happened. Check the bridge when it is
unavailable. Break lengthy work into inspectable stages if an upstream limit
is too short. When inspection is unavailable, report the uncertain state.

## Verify the geometry and saved deliverable

1. Turn the modeling request into measurable acceptance criteria before
   building. Choose checks for the actual object, such as evaluated topology,
   dimensions, transforms, connectedness or material assignments.
2. Inspect the mesh after editing. Use the evaluated mesh when modifiers
   matter. For a regular truncated icosahedron, expect 60 vertices, 90 edges
   and 32 faces, with 12 pentagons and 20 hexagons in one closed connected
   component. Check equal world-space edge lengths. For example, require
   `max_length - min_length <= 1e-5 * max_length` with positive edge lengths.
   A mesh with 1280 triangles fails these checks.
3. Save to the requested absolute `.blend` path with an explicit Blender save
   operation. For example, `bpy.ops.wm.save_as_mainfile(filepath=output_path,
   copy=True)` writes a copy while keeping the current file association.
   Reopen the requested file in a separate Blender process and repeat the
   relevant inspection on the reopened mesh. Keep the live scene open.
4. Report the path and measured versus expected results. If inspection
   shows a discrepancy, correct and recheck the model or report the mismatch.
   A successful exit or save alone gives no geometry evidence. State which
   checks you could not run.

For topology checks, substitute the exact target object name in this
read-only inspection. It measures the evaluated mesh in world space.

```python
from collections import Counter

import bmesh
import bpy

obj = bpy.context.scene.objects["Target mesh"]
evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
mesh = evaluated.to_mesh()
bm = bmesh.new()
try:
    bm.from_mesh(mesh)
    bm.transform(evaluated.matrix_world)
    lengths = [edge.calc_length() for edge in bm.edges]
    unvisited = set(bm.verts)
    components = 0
    while unvisited:
        components += 1
        pending = [unvisited.pop()]
        while pending:
            vertex = pending.pop()
            for edge in vertex.link_edges:
                neighbor = edge.other_vert(vertex)
                if neighbor in unvisited:
                    unvisited.remove(neighbor)
                    pending.append(neighbor)
    result = {
        "vertices": len(bm.verts),
        "edges": len(bm.edges),
        "faces": len(bm.faces),
        "face_sizes": dict(Counter(len(face.verts) for face in bm.faces)),
        "components": components,
        "closed": bool(bm.faces)
        and all(v.is_manifold for v in bm.verts)
        and all(e.is_contiguous for e in bm.edges),
        "min_edge": min(lengths, default=None),
        "max_edge": max(lengths, default=None),
    }
finally:
    bm.free()
    evaluated.to_mesh_clear()
```
