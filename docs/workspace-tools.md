# Workspace tools and change plans

The extended configuration-plan workflow separates submission and human review.
An eligible agent submits keyed operations and receives a receipt. The server
captures the proposed before and after values, affected assignments, inherited
choices and restart requirements, then stores the review with the pending
plan. Submission leaves the targets untouched.

The bound reviewer can list and read configuration plans in the dedicated
configuration-plan feed, check advisory conflicts and decline a plan. Declined
plans remain in history with their original review. The reviewer session
stream delivers a separate event family for configuration plans and can
replay retained notifications. See the [HTTP review contract](../api/CONVENTIONS.md#configuration-plans).

## Read access and working directories

- Workspace tools: an optional `[workspace] root = "/absolute/path"` in the config file enables the
  read-only `cd`, `ls`, `grep`, `read` and `cat` agent tools for `run`, `chat` and the regular server.
  The root must be an absolute path to an existing directory and is resolved at startup; a relative,
  missing or non-directory root is a configuration error before any turn runs, and omitting the key
  keeps the file tools disabled. Only point it at material the model may read. `cat` returns a
  bounded whole-file UTF-8 read from the beginning with original line endings and an explicit
  truncation marker, while `read` serves requested line ranges.

- Workspace tools: with a valid `[workspace] root`, tool-capable regular turns receive `pwd` plus
  `cd`, `ls`, `grep`, `read`, and `cat`. Each turn starts in its stored project's available directory
  when it resolves inside the configured tool root, otherwise at the root. Relative paths resolve
  from that turn-local directory; absolute paths inside the workspace root resolve from the root
  and are not joined to the turn-local directory. Successful `cd` affects later calls in that turn
  only. `pwd` returns its absolute path. The conformance profile and tool mode `none` omit these
  tools.
  Workspace path arguments use filesystem-reported name limits and identify invalid names without
  echoing the supplied value. File mutations check names before content validation or directory
  creation. Explicit execution directories also check the full path used at launch.

## Execution

- Workspace execution uses the optional `[workspace] exec_enabled = true` setting to enable
  `exec` and `shell` for `run`, `chat`, and the regular server with a tool-capable backend.
  The flag defaults to false and requires an absolute root pointing to an existing directory.
  The conformance profile and tool mode `none` omit both tools. Use `exec` to launch one program
  directly with literal arguments, for example `{"command":"make test","cwd":"subdir"}`.
  Use `shell` for POSIX shell syntax, for example
  `{"command":"git status --short | wc -l","cwd":"subdir"}`. Both start in the turn's current
  directory when `cwd` is omitted or empty. A nonempty `cwd` is relative to the workspace root
  or an absolute path inside it, passes workspace directory checks, and leaves the turn directory
  as it was. Programs and scripts run with the service account's OS permissions.

## Literal edits

- Workspace editing: an optional `[workspace] edit_enabled = true` in the config file additionally
  enables the `edit` agent tool for `run`, `chat` and the regular server. It is independent of
  `exec_enabled` and defaults to false; the value must be a boolean, and enabling it without a valid
  root is a configuration error before any turn runs. Tool mode `none` and the conformance profile
  never receive the tool, and the conformance registry never touches the filesystem. `edit` replaces
  exactly one literal occurrence of text in an existing UTF-8 file within the workspace, resolved
  from the turn's working directory when relative or from the workspace root when absolute inside
  it, and commits it through a temporary sibling so a reader sees either the old or the new
  contents. The file and its replacement are each limited to 8 MiB, the
  text must occur exactly once, and an absent or ambiguous match leaves the file untouched. Edits
  to one workspace root are serialized across turns, so two calls cannot both replace the same
  fragment. The tool needs write permission on the target and its directory, and the replacement
  creates a new inode.

## File creation and writing

- Workspace file creation and writing: an optional `[workspace] write_enabled = true` independently
  enables the `create` and `write` tools for `run`, `chat` and the regular server. It defaults to
  false, must be boolean, and requires a valid workspace root. Tool mode `none` and conformance
  never receive these tools. `create` accepts a `path` relative to the turn directory or absolute
  inside the workspace root, plus optional UTF-8 `text` (default empty), creates any missing parent
  directories within the workspace, and fails when any destination entry exists. `write` accepts the
  same `path` forms, required UTF-8 `text`, and `mode` (`append` by default or `overwrite`). For an
  absent target, either mode creates a file containing exactly the supplied text and creates missing
  parents. For an existing regular UTF-8 file, append adds bytes
  verbatim at EOF and overwrite replaces all contents, including clearing it when text is empty.
  Missing parents are created one component at a time relative to the already-opened
  parent without following symbolic links; an existing directory is reused, and a file or symbolic
  link at a parent component fails. The file itself is staged in a temporary sibling and published
  atomically and exclusively, so a concurrently created destination remains an error and no partial
  target file appears on failure. Directories created before a later failure remain. `write` accepts
  `path`, required UTF-8 `text`, and `mode` (`append` by default or `overwrite`) for existing regular
  UTF-8 files. Source and result are limited to 8 MiB. Both reject absolute paths outside the root,
  traversal outside the root, and symbolic links. Creation requires parent-directory write
  permission; writing stages an atomic replacement and requires target read/write plus
  parent-directory write permission. Writes preserve ordinary permission bits.

## Change plans

Agent plan submission opt-in defaults to false. Host-only
  `[change_plans]` settings define `global_proposer_ids` and `workspace_parent` using normal
  startup precedence. The grant defaults to empty. Registered roots resolve on demand under the
  configured parent and require the recorded directory identities. See `docs/aodev.example.toml`.
  Regular servers with durable plan support advertise `change-plans` and `change-plan-review`.
  The bound reviewer can list and read plans and make decisions over HTTP. Enhanced review adds
  structured proposal items, read-only advisory conflict previews for pending plans, and
  `status=all` on the session list. The session-level SSE feed spans turns and replays retained
  transitions for that reviewer. Directory application journals the staged directory and root
  identities before publishing the directory with an exclusive rename.

Servers advertising `change-plan-edits` also support typed configuration plans.
The **Planned config changes** view and chat show the stored before and after
values, inherited settings, pinned exceptions and restart requirements. Review
the complete plan before applying it. Decline leaves the targets unchanged.
Apply rechecks authority and revisions for each item. Conflicts leave the
affected target untouched, dependent items skip, and independent items can
continue. Applied history retains the original review and outcomes.

Managed configuration changes are staged for restart. To roll back an approved
change, inspect the applied history and propose a new change restoring the
desired values, or use the authorized settings editor. Review and approve the
restoration. Database backups and managed configuration backups have separate
recovery procedures in [storage migrations](storage-migrations.md).

## Agent role access scope

An agent's configured scope records its intended operating context.
`everywhere` expresses global intent, `workspace` refers to the current
workspace, and `project` follows the project attached to the current session.
Agent listing and session eligibility still use the agent's existing workspace
binding. A role can be shared across workspaces. Project Skills can be loaded
only in an eligible session for their qualified project.

A project directory sets the starting working directory when it is available
inside the configured workspace tool root. The workspace file tools enforce
their existing root and path checks, which can allow access to sibling
projects inside that root. `exec` and `shell` check the starting directory and
launch ordinary processes under the service account. The account's operating
system permissions govern what those processes can read, write, or execute.

A saved tool choice controls which available tools the agent can use. The
server's execution, editing and writing flags, backend tool support, and
integration readiness still govern availability. The standalone CLI assembles
its own tools. Durable subagent dispatch and the session-scoped system
information suite run in the HTTP server.
