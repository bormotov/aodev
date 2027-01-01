#!/usr/bin/env node
import { mkdir, readFile } from "node:fs/promises";
import { createServer } from "node:http";
import { extname, join, normalize } from "node:path";
import { fileURLToPath } from "node:url";
/**
 * Deterministic UI screenshots for visual review (`just web-shots`).
 *
 * - Serves the built WebUI from `web/dist`.
 * - Serves fixed API fixtures (fixed timestamps) so the output is reproducible.
 * - Fixes the browser clock, locale and time zone so dates render identically.
 * - Captures deterministic images across the standard four subjects plus Skill management, Agent selection, and current Skill disclosure.
 *   with stable names. The output directory is git-ignored.
 */
import { chromium } from "@playwright/test";

const HERE = fileURLToPath(new URL(".", import.meta.url));
const WEB = join(HERE, "..");
const DIST = join(WEB, "dist");
const OUT = join(WEB, "screenshots");
const PORT = Number(process.env.AODEV_SHOTS_PORT ?? 18797);
const BASE = `http://127.0.0.1:${PORT}`;

const NOW = new Date("2026-01-15T12:00:00.000Z");
const CONTEXT = { locale: "en-US", timezoneId: "UTC" };
const PALETTES = ["blue", "brown", "sand"];

// --- deterministic API fixtures -------------------------------------------
const T = (iso) => iso;
const info = {
  version: "1.0.0",
  implementation: "python-mvp",
  capabilities: [
    "sessions",
    "turns",
    "turn-events-resume",
    "backends",
    "agents",
    "agent-scope",
    "skills",
    "disk-skills",
    "skill-references",
    "system-configuration",
    "system-configuration-write",
    "integrations",
    "mcp-integrations",
  ],
  active_workspace_id: "workspace-main",
};
const skill = {
  id: "skill-writing",
  name: "Writing guide",
  description: "Keep changes clear, concrete, and easy to review.",
  body: "# Writing guide\n\nUse short paragraphs and name the action directly.\n\n- Keep instructions specific.\n- Update existing sessions when the attached Skill changes.\n\n## Review notes\n\nThis longer example checks wrapping, bounded disclosure, and readable spacing on narrow screens. Repeat the concrete outcome in the first sentence, then explain how the current shared Skill applies to existing sessions.",
  project_label: null,
  skill_ref: "/Writing%20guide",
};
const diskSkill = {
  id: "disk-guide",
  name: "Writing guide",
  description: "Extra project context loaded from the workspace.",
  origin: "workspace",
  scope_id: "workspace-main",
  scope_label: "aodev",
  source_layout: "package",
  file_path: "research/SKILL.md",
  skill_ref: "/workspace-main/Writing%20guide",
};
const agent = {
  id: "agent-writer",
  name: "Writer",
  system_prompt: "",
  backend_id: "conformance",
  max_steps: 100,
  model: null,
  archived: false,
  workspace_id: "workspace-main",
  skill_ids: [skill.id],
  skill_refs: [skill.skill_ref],
  skills: [skill],
};
const roleDefaults = {
  version: "2026.12",
  workspace_id: "workspace-main",
  values: {
    skills: { "/workspace-main/Review": true },
    integrations: { "exa-search": true },
    tools: { memory_search: true, memory_read: true },
    system_information: true,
    memory_save_on_events: false,
    delegation_max_active: 3,
    delegation_max_depth: 2,
    access_scope: "workspace",
  },
  order: {
    skills: ["/workspace-main/Review"],
    integrations: ["exa-search"],
    delegation_executors: [],
  },
};
const role = {
  id: "role-reviewer",
  name: "Reviewer",
  archived: false,
  defaults: roleDefaults,
  overrides: { tools: { memory_add: false }, system_information: true },
  effective: {
    ...roleDefaults.values,
    tools: { ...roleDefaults.values.tools, memory_add: false },
    system_information: true,
  },
  order: roleDefaults.order,
};
const convSession = {
  id: "sess-conv",
  agent,
  agent_id: agent.id,
  title: "Refactor the API client",
  active_turn_id: null,
  branch_boundary: "shots-boundary",
  project_id: "release-plan",
  panel: { open: false, tab: null },
  participants: [{ kind: "agent", id: agent.id, label: agent.name }],
  session_participants: [
    {
      kind: "agent",
      id: "writer-member",
      agent_id: agent.id,
      display_name: agent.name,
    },
  ],
  created_at: T("2026-01-15T09:00:00Z"),
  updated_at: T("2026-01-15T11:45:00Z"),
  message_count: 7,
};
const emptySession = {
  id: "sess-empty",
  agent,
  title: "",
  active_turn_id: null,
  panel: { open: false, tab: null },
  created_at: T("2026-01-15T10:00:00Z"),
  updated_at: T("2026-01-15T10:00:00Z"),
  message_count: 0,
};
const commandSession = {
  ...convSession,
  id: "sess-commands",
  title: "Review the API client",
  message_count: 2,
};
const commandMessages = {
  items: [
    {
      id: "command-message",
      role: "user",
      content: [
        { type: "text", text: "Review client.ts for retries and timeouts." },
      ],
      created_at: T("2026-01-15T09:00:05Z"),
      command: {
        invocation_id: "template",
        name: "team/review",
        source: "workspace",
        display: {
          command_line: '/team/review client.ts "retries and timeouts"',
          argument_ranges: [
            { start: 7, end: 16 },
            { start: 21, end: 41 },
          ],
          default_positions: [],
        },
      },
    },
    {
      id: "command-answer",
      role: "assistant",
      content: [
        {
          type: "text",
          text: "The connection timeout is separate from the retry delay.",
        },
      ],
      created_at: T("2026-01-15T09:00:10Z"),
    },
  ],
  next_cursor: null,
};
const commandCatalog = {
  items: [
    {
      name: "compact",
      kind: "system",
      source: "system",
      description: "Reduce the active session context.",
      argument_hint: null,
    },
    {
      name: "search",
      kind: "system",
      source: "system",
      description: "Search saved memory.",
      argument_hint: "<query>",
    },
    {
      name: "team/review",
      kind: "template",
      source: "workspace",
      description: "Review a file for a specific concern.",
      argument_hint: "[$1] [$2 ...]",
    },
  ],
  next_cursor: null,
};
const commandHistory = {
  items: [
    {
      session_id: commandSession.id,
      invocation_id: "search",
      created_at: T("2026-01-15T09:00:00Z"),
      name: "search",
      kind: "system",
      source: "system",
      status: "done",
      result: {
        code: "ok",
        detail: "Search results.",
        data: {
          hits: [
            {
              id: "retry-notes",
              source: "memory",
              scope: { kind: "project", binding_id: "project-client" },
              text: "Retry only after a transient network failure.",
              truncated: false,
            },
          ],
        },
      },
    },
  ],
  next_cursor: null,
};
const boardEditSession = {
  ...convSession,
  id: "sess-board-edit",
  title: "Review the release plan card",
  message_count: 2,
  session_participants: [
    {
      kind: "agent",
      id: "writer-member",
      agent_id: agent.id,
      display_name: "Writer",
    },
  ],
};
const boardEditLongLine = `Verify the unusually long migration reference link: ${"release-checklist-".repeat(9)}end`;
const boardEditTitleDiff = [
  "--- before/title",
  "+++ after/title",
  "@@ -1 +1 @@",
  "-Draft launch notes",
  "+Launch notes and migration checklist",
  "",
].join("\n");
const boardEditDescriptionDiff = [
  "--- before/description",
  "+++ after/description",
  "@@ -1,2 +1,4 @@",
  "-Summarize the features shipping this week.",
  "+Summarize the shipping features for this week.",
  "+Add the rollout checklist and migration notes for teams upgrading from the previous release.",
  `+${boardEditLongLine}`,
  " Keep the publication window visible.",
  "",
].join("\n");
const boardEditPreview = {
  kind: "board_card_edit",
  preview_id: "preview-board-edit",
  project_id: "release-plan",
  project_name: "Release plan",
  card_id: "launch-notes",
  card_title: "Draft launch notes",
  revision: 3,
  reason: "Clarify the shipping summary and migration steps.",
  changes: [
    {
      field: "title",
      before: "Draft launch notes",
      after: "Launch notes and migration checklist",
      diff: boardEditTitleDiff,
    },
    {
      field: "description",
      before:
        "Summarize the features shipping this week.\nKeep the publication window visible.",
      after: `Summarize the shipping features for this week.\nAdd the rollout checklist and migration notes for teams upgrading from the previous release.\n${boardEditLongLine}\nKeep the publication window visible.`,
      diff: boardEditDescriptionDiff,
    },
  ],
};
const boardEditRequest = {
  id: "request-board-edit",
  turn_id: "board-edit-turn",
  participant_id: "writer-member",
  tool_call_id: "board-edit-call",
  tool_id: "project_board_update",
  tool_name: "project_board_update",
  eligible_for_reuse: false,
  preview: boardEditPreview,
  status: "pending",
};
const artifactEditSession = {
  ...convSession,
  id: "sess-artifact-edit",
  title: "Review the archived release checklist",
  message_count: 2,
  session_participants: [
    {
      kind: "agent",
      id: "writer-member",
      agent_id: agent.id,
      display_name: "Writer",
    },
  ],
};
const artifactEditPreview = {
  kind: "board_artifact",
  preview_id: "preview-artifact-edit",
  project_id: "release-plan",
  project_name: "Release plan",
  agent_id: "agent-writer",
  agent_name: "Writer",
  operation: "remove",
  card: {
    id: "launch-notes",
    title: "Draft launch notes",
    column_id: "backlog",
  },
  card_revision: 4,
  artifact: {
    id: "link-artifact-edit",
    kind: "openspec",
    reference: {
      change: "2026-12-01-readable-archive",
      archived: true,
      artifact: "tasks",
      section: "1",
    },
    created_at: T("2026-01-10T09:15:00Z"),
    change_created: "2026-11-28",
    reason: "Use the archived review checklist.",
    section_heading: "1. Review",
    status: "available",
  },
  reason: "The archived checklist is complete.",
};
const artifactEditRequest = {
  id: "request-artifact-edit",
  turn_id: "artifact-edit-turn",
  participant_id: "writer-member",
  tool_call_id: "artifact-edit-call",
  tool_id: "project_board_detach",
  tool_name: "project_board_detach",
  eligible_for_reuse: false,
  artifact_preview: artifactEditPreview,
  status: "pending",
};
const artifactEditMessages = {
  items: [
    {
      id: "artifact-edit-user",
      role: "user",
      content: [
        {
          type: "text",
          text: "Remove the archived checklist from the launch notes card.",
        },
      ],
      author: { kind: "human", id: "local-human" },
      created_at: T("2026-01-15T11:45:00Z"),
      participant_id: "local-human",
      turn_id: "artifact-edit-turn",
    },
    {
      id: "artifact-edit-assistant",
      role: "assistant",
      content: [
        {
          type: "text",
          text: "I prepared the input removal for your review.",
        },
      ],
      author: { kind: "agent", id: agent.id },
      created_at: T("2026-01-15T11:45:05Z"),
      tool_calls: [
        {
          id: "artifact-edit-call",
          name: "project_board_detach",
          arguments: {
            card_id: "launch-notes",
            artifact_id: "link-artifact-edit",
            reason: "The archived checklist is complete.",
          },
        },
      ],
      participant_id: "writer-member",
      turn_id: "artifact-edit-turn",
    },
  ],
  next_cursor: null,
};
const boardEditMessages = {
  items: [
    {
      id: "board-edit-user",
      role: "user",
      content: [
        {
          type: "text",
          text: "Update the launch notes card with the migration steps.",
        },
      ],
      author: { kind: "human", id: "local-human" },
      created_at: T("2026-01-15T11:40:00Z"),
      participant_id: "local-human",
      turn_id: "board-edit-turn",
    },
    {
      id: "board-edit-assistant",
      role: "assistant",
      content: [
        {
          type: "text",
          text: "I prepared a card update for your review.",
        },
      ],
      author: { kind: "agent", id: agent.id },
      created_at: T("2026-01-15T11:40:05Z"),
      tool_calls: [
        {
          id: "board-edit-call",
          name: "project_board_update",
          arguments: {
            card_id: "launch-notes",
            reason: "Clarify the shipping summary and migration steps.",
          },
        },
      ],
      participant_id: "writer-member",
      turn_id: "board-edit-turn",
    },
  ],
  next_cursor: null,
};
const sessions = { items: [convSession, emptySession], next_cursor: null };
const affectedSessions = {
  items: [
    ...Array.from({ length: 7 }, (_, index) => ({
      id: `affected-${index}`,
      agent_id: agent.id,
      title: `Recent chat ${index + 1}`,
      updated_at: T(`2026-01-15T11:${String(55 - index).padStart(2, "0")}:00Z`),
    })),
    ...Array.from({ length: 3 }, (_, index) => ({
      id: `earlier-${index}`,
      agent_id: agent.id,
      title: `Earlier chat ${index + 1}`,
      updated_at: T(`2026-01-${String(14 - index).padStart(2, "0")}T10:00:00Z`),
    })),
  ],
  next_cursor: null,
};
const generation = {
  backend_id: "conformance",
  model: "stub-1",
  finish_reason: "stop",
  usage: { prompt_tokens: 12, completion_tokens: 24 },
  duration_ms: 420,
};
const convMessages = {
  items: [
    {
      id: "m1",
      role: "user",
      content: [
        { type: "text", text: "How should we structure the API client?" },
      ],
      created_at: T("2026-01-15T09:00:00Z"),
    },
    {
      id: "m2",
      role: "assistant",
      content: [
        {
          type: "reasoning",
          text: "Weigh a thin contract-typed client against a heavy one.",
        },
        {
          type: "text",
          text: "Keep the client thin and typed from the contract.\n\n| Surface | Rule |\n| --- | --- |\n| Specs | Generate types from the contract |\n| UI | Never hand-write API types |",
        },
      ],
      created_at: T("2026-01-15T09:00:05Z"),
      tool_calls: null,
      generation,
    },
    {
      id: "m3",
      role: "assistant",
      content: [{ type: "text", text: "Let me look up the schema." }],
      created_at: T("2026-01-15T09:00:10Z"),
      tool_calls: [
        {
          id: "call-1",
          name: "lookup_schema",
          arguments: { target: "openapi" },
        },
      ],
      generation,
    },
    {
      id: "m4",
      role: "tool",
      content: [{ type: "text", text: "Schema resolved: 37 operations." }],
      created_at: T("2026-01-15T09:00:11Z"),
      tool_call_id: "call-1",
    },
    {
      id: "m5",
      role: "assistant",
      content: [
        {
          type: "text",
          text: "Generate the types from the contract, never by hand.",
        },
      ],
      created_at: T("2026-01-15T09:00:15Z"),
      tool_calls: null,
      generation,
    },
    {
      id: "m6-skill",
      role: "assistant",
      content: [{ type: "text", text: "Loading the Skill guide." }],
      created_at: T("2026-01-15T09:00:16Z"),
      tool_calls: [
        {
          id: "call-3",
          name: "load_skill",
          arguments: { skill_id: "/!/openspec-new-change" },
          label: "openspec-new-change",
        },
      ],
      generation,
    },
    {
      id: "m7-skill",
      role: "tool",
      content: [
        {
          type: "text",
          text: "Start a new change using the experimental artifact workflow.\n\nRead the proposal first.",
        },
      ],
      created_at: T("2026-01-15T09:00:17Z"),
      tool_call_id: "call-3",
    },
    {
      id: "m6",
      role: "assistant",
      content: [{ type: "text", text: "Checking the change status." }],
      created_at: T("2026-01-15T09:00:20Z"),
      tool_calls: [
        {
          id: "call-2",
          name: "exec",
          arguments: {
            command: "openspec status --change unify-progress-notation --json",
          },
        },
      ],
      generation,
    },
    {
      id: "m7",
      role: "tool",
      content: [
        {
          type: "text",
          text: `exit_code=0
stdout:
{
  "changeName": "unify-progress-notation",
  "schemaName": "spec-driven",
  "contextFiles": {
    "proposal": [
      "openspec/changes/unify-progress-notation/proposal.md"
    ],
    "specs": [
      "openspec/changes/unify-progress-notation/specs/webui/spec.md"
    ]
  },
  "progress": {
    "total": 7,
    "complete": 6,
    "remaining": 1
  }
}
stderr:
(empty)`,
        },
      ],
      created_at: T("2026-01-15T09:00:21Z"),
      tool_call_id: "call-2",
    },
  ],
  next_cursor: null,
};
const emptyMessages = { items: [], next_cursor: null };
const backends = {
  backends: [
    {
      id: "conformance",
      kind: "stub",
      model: "stub-1",
      capabilities: {
        tool_mode: "client",
        stateful: false,
        reports_usage: false,
      },
    },
  ],
};
const backendDetail = {
  id: "conformance",
  kind: "stub",
  model: "stub-1",
  supports_model_catalog: false,
};
// Built-in integration catalog: one configured entry and one awaiting a key so
// the list and detail subjects review both status treatments.
const integrationCatalogue = [
  {
    id: "exa",
    name: "Exa",
    endpoint: "https://api.exa.ai",
    skill_id: null,
    skill_body:
      "# Research with Exa\n\nSearch the web for current sources.\n\n- Prefer primary sources.\n- Cite the URL for every claim.\n",
    has_api_key: true,
    status: "ready",
  },
  {
    id: "tavily",
    name: "Tavily",
    endpoint: "https://api.tavily.com",
    skill_id: null,
    skill_body: null,
    has_api_key: false,
    status: "needs_api_key",
  },
];
const mcpIntegration = {
  id: "mcp-cad",
  name: "CAD server",
  idle_timeout_seconds: 900,
  call_timeout_seconds: 330,
  skill_id: "skill-cad",
  skill_body:
    "# CAD instructions\n\nUse the CAD server carefully.\n\n- Save before leaving a connection idle.\n- Prefer measured geometry checks.\n",
  transport: {
    type: "stdio",
    command: "/usr/bin/cad-mcp",
    args: ["--stdio"],
    environment_names: ["CAD_TOKEN"],
  },
  revision: 2,
  status: "ready",
  diagnostic: null,
  discovered_at: "2026-01-15T10:00:00Z",
};
const mcpTools = {
  revision: 2,
  discovered_at: "2026-01-15T10:00:00Z",
  items: [
    {
      name: "create_octahedron",
      description: "Create a regular octahedron in the active document",
      input_schema: {
        type: "object",
        properties: { radius: { type: "number" } },
      },
    },
    {
      name: "export_solid",
      description: "Export the active solid for verification",
      input_schema: {
        type: "object",
        properties: { format: { type: "string", enum: ["step", "stl"] } },
      },
    },
  ],
};
// Effective configuration snapshot: staged values, override sources and one
// configured-disabled backend so the list and detail subjects review the
// pending, badge and disabled states.
const systemConfig = {
  managed_path: "/home/anna/.aodev/aodev.toml",
  options: [
    { key: ["server", "host"], value: "127.0.0.1", source: "managed" },
    { key: ["server", "port"], value: 8000, source: "default" },
    {
      key: ["server", "web_palette"],
      value: "blue",
      source: "managed",
      pending_value: "sand",
    },
    {
      key: ["backends", "enabled"],
      backend_id: "conformance",
      value: true,
      source: "default",
    },
    {
      key: ["backends", "name"],
      backend_id: "conformance",
      value: "Stub",
      source: "default",
    },
    {
      key: ["backends", "kind"],
      backend_id: "conformance",
      value: "stub",
      source: "default",
    },
    {
      key: ["backends", "enabled"],
      backend_id: "ollama-local",
      value: false,
      source: "managed",
    },
    {
      key: ["backends", "kind"],
      backend_id: "ollama-local",
      value: "ollama",
      source: "default",
    },
    {
      key: ["backends", "base_url"],
      backend_id: "ollama-local",
      value: "http://localhost:11434",
      source: "config:/etc/aodev.toml",
    },
  ],
};
const configSources = {
  sources: [
    { kind: "defaults", location: null, used: true },
    { kind: "managed", location: "/home/anna/.aodev/aodev.toml", used: true },
    { kind: "config", location: "/etc/aodev.toml", used: true },
    { kind: "env", location: null, used: false },
    { kind: "cli", location: null, used: false },
  ],
};

const runSkillChoices = {
  items: [
    {
      skill_ref:
        "/workspace-main/release-plan/Release%20notes%20with%20a%20long%20label",
      name: "Release notes with a long label that must wrap cleanly in the Run dialog",
      description:
        "Write concise release notes that name every shipped outcome and keep upgrade notes easy to scan.",
      origin: "project",
    },
    {
      skill_ref: "/!/openspec-explore",
      name: "openspec-explore",
      description: "Explore implementation options before proposing a change.",
      origin: "built-in",
    },
    {
      skill_ref: "/workspace-main/Review",
      name: "Review",
      description: "Check a change against the project specification.",
      origin: "workspace",
    },
  ],
};
const boardRunHistory = {
  items: [
    {
      launch_id: "launch-skill-1",
      session_id: "sess-conv",
      task_type: "task",
      created_at: T("2026-01-15T10:20:00Z"),
      available: true,
      title: "Draft launch notes with the release Skill",
      skill_ref: "/workspace-main/release-plan/Release%20notes",
      skill_name: "Release notes",
    },
    {
      launch_id: "launch-plain-1",
      session_id: "sess-review",
      task_type: "task",
      created_at: T("2026-01-15T09:10:00Z"),
      available: true,
      title: "Plain launch without a Skill",
    },
  ],
};
const boardRunResults = {
  items: [
    {
      id: "run-result-1",
      launch_id: "launch-skill-1",
      created_at: T("2026-01-15T10:40:00Z"),
      outcome: "completed",
      summary: "Release notes written with the requested Skill.",
      session_id: "sess-conv",
      session_available: true,
      skill_ref: "/workspace-main/release-plan/Release%20notes",
      skill_name: "Release notes",
    },
    {
      id: "run-result-2",
      launch_id: "launch-plain-1",
      created_at: T("2026-01-15T09:30:00Z"),
      outcome: "cancelled",
      summary: "Plain launch stopped without a Skill request.",
      session_id: "sess-review",
      session_available: true,
    },
  ],
  next_cursor: null,
};
const project = {
  id: "release-plan",
  workspace_id: "workspace-main",
  name: "Release plan",
  directory: "release-plan",
  board_enabled: true,
  openspec_enabled: true,
};
const emptyProject = {
  id: "design-system",
  workspace_id: "workspace-main",
  name: "Design system modernization and accessibility",
  directory: null,
  board_enabled: false,
  openspec_enabled: false,
};
const board = {
  project_id: project.id,
  columns: [
    { id: "backlog", role: "backlog", label: "Backlog" },
    { id: "building", role: "in_progress", label: "Building" },
    { id: "done", role: "done", label: "Done" },
  ],
  transitions: [
    {
      source_column_id: "backlog",
      action: "take",
      destination_column_id: "building",
    },
    {
      source_column_id: "building",
      action: "finish",
      destination_column_id: "done",
    },
  ],
  cards: [
    {
      id: "launch-notes",
      column_id: "backlog",
      title: "Draft launch notes",
      task_type: "task",
      description: "Summarize the features shipping this week.",
      taker: null,
    },
    {
      id: "review-dates",
      column_id: "building",
      title: "Confirm release dates",
      description: "Check the publication window with the release team.",
      taker: { kind: "agent", id: "agent-writer" },
    },
    {
      id: "handoff",
      column_id: "done",
      title: "Send the handoff",
      description: null,
      taker: { kind: "human", id: "local-human" },
    },
  ],
};
const linkedTaskSummaries = [
  {
    card_id: "launch-notes",
    project_id: project.id,
    available: true,
    latest_at: T("2026-01-15T11:30:00Z"),
    origins: ["creation", "take"],
    title: "Draft launch notes",
    task_type: "task",
    column_id: "backlog",
    column_label: "Backlog",
  },
  {
    card_id: "review-dates",
    project_id: project.id,
    available: true,
    latest_at: T("2026-01-15T11:20:00Z"),
    origins: ["run"],
    title:
      "Confirm release dates with the release team before the publication window closes",
    task_type: "bug",
    column_id: "building",
    column_label: "Building",
  },
  {
    card_id: "handoff",
    project_id: project.id,
    available: false,
    latest_at: T("2026-01-15T11:10:00Z"),
    origins: ["take_into_chat"],
  },
  {
    card_id: "design-ops",
    project_id: emptyProject.id,
    available: true,
    latest_at: T("2026-01-15T11:00:00Z"),
    origins: ["creation", "run"],
    title: "Cross-project accessibility review and handoff checklist",
    task_type: "feature",
    column_id: "done",
    column_label: "Done",
  },
  {
    card_id: "fifth-task",
    project_id: project.id,
    available: true,
    latest_at: T("2026-01-15T10:50:00Z"),
    origins: ["take"],
    title: "Fifth linked task",
    task_type: "improvement",
    column_id: "backlog",
    column_label: "Backlog",
  },
];
const linkedTaskDetails = linkedTaskSummaries.map((task, index) => ({
  ...task,
  events: task.origins.map((origin, originIndex) => ({
    event_id: `task-event-${index}-${originIndex}`,
    origin,
    created_at: task.latest_at,
    message_id: task.available ? `task-message-${index}` : null,
  })),
}));
const linkedSessionSummaries = [
  {
    session_id: "sess-conv",
    available: true,
    latest_at: T("2026-01-15T11:40:00Z"),
    origins: ["creation", "take"],
    title: "Refactor the API client",
    active_turn_id: null,
    waiting_for_user: false,
  },
  {
    session_id: "sess-review",
    available: true,
    latest_at: T("2026-01-15T11:35:00Z"),
    origins: ["run"],
    title: "Review the release checklist with the whole team before publishing",
    active_turn_id: "turn-review",
    waiting_for_user: true,
  },
  {
    session_id: "sess-deleted",
    available: false,
    latest_at: T("2026-01-15T11:30:00Z"),
    origins: ["take_into_chat"],
  },
  {
    session_id: "sess-fourth",
    available: true,
    latest_at: T("2026-01-15T11:25:00Z"),
    origins: ["run"],
    title: "Fourth linked conversation",
    active_turn_id: "turn-fourth",
    waiting_for_user: false,
  },
  {
    session_id: "sess-fifth",
    available: true,
    latest_at: T("2026-01-15T11:20:00Z"),
    origins: ["creation"],
    title: "Fifth linked conversation",
    active_turn_id: null,
    waiting_for_user: false,
  },
];
const linkedSessionDetails = linkedSessionSummaries.map((item, index) => ({
  ...item,
  events: item.origins.map((origin, originIndex) => ({
    event_id: `session-event-${index}-${originIndex}`,
    origin,
    created_at: item.latest_at,
    message_id: item.available ? `session-message-${index}` : null,
  })),
}));
const boardWithLinks = {
  ...board,
  cards: board.cards.map((card) =>
    card.id === "launch-notes"
      ? {
          ...card,
          linked_session_count: linkedSessionSummaries.length,
          linked_sessions: linkedSessionSummaries.slice(0, 3),
        }
      : card,
  ),
};
const historyWorkerTake = {
  id: "worker-take",
  origin: "take",
  started_at: T("2026-01-15T10:05:00Z"),
  actor: { kind: "human", id: "local-human" },
  scenario_controlled: false,
};
const historyWorkerGroup = {
  id: "worker-group",
  origin: "run",
  started_at: T("2026-01-15T10:15:00Z"),
  actor: { kind: "human", id: "local-human" },
  roster: [
    { membership_id: "member-1", agent_id: "agent-writer", name: "Writer" },
    { membership_id: "member-2", agent_id: "agent-writer", name: "Reviewer" },
    { membership_id: "member-3", agent_id: "agent-writer", name: "Editor" },
  ],
  session_id: "sess-conv",
  session_available: true,
  launch_id: "launch-history",
  scenario_controlled: false,
};
const boardWithHistory = {
  ...board,
  cards: [
    {
      ...board.cards[0],
      active_workers: [],
      result_count: 2,
      input_artifacts: [
        {
          id: "artifact-input-current",
          kind: "openspec",
          reference: {
            change: "add-openspec-panel",
            archived: false,
            artifact: "design",
          },
          created_at: T("2026-01-14T09:10:00Z"),
          change_created: "2026-12-09",
          reason: "Follow the panel layout decisions.",
          status: "available",
        },
        {
          id: "artifact-input-archived",
          kind: "openspec",
          reference: {
            change: "2026-12-01-readable-archive",
            archived: true,
            artifact: "tasks",
            section: "1",
          },
          created_at: T("2026-01-14T09:12:00Z"),
          change_created: "2026-11-28",
          reason: "Keep the archived review checklist.",
          section_heading: "1. Review",
          status: "available",
        },
        {
          id: "artifact-input-ambiguous",
          kind: "openspec",
          reference: {
            change: "add-openspec-panel",
            archived: false,
            artifact: "specs",
            capability: "removed-capability",
          },
          created_at: T("2026-01-14T09:14:00Z"),
          reason: "The delta is no longer unique.",
          status: "ambiguous",
        },
      ],
      relations: [
        {
          id: "relation-dependency",
          kind: "depends_on",
          direction: "depends_on",
          peer: {
            id: "review-dates",
            title: "Confirm release dates",
            column_id: "building",
          },
          reason: "Dates must be confirmed first.",
          created_at: T("2026-01-15T11:00:00Z"),
        },
      ],
      blockers: [
        {
          id: "review-dates",
          title: "Confirm release dates",
          column_id: "building",
        },
      ],
    },
    {
      ...board.cards[1],
      active_workers: [historyWorkerTake, historyWorkerGroup],
      result_count: 3,
      relations: [
        {
          id: "relation-dependency",
          kind: "depends_on",
          direction: "blocks",
          peer: {
            id: "launch-notes",
            title: "Draft launch notes",
            column_id: "backlog",
          },
          reason: "Dates must be confirmed first.",
          created_at: T("2026-01-15T11:00:00Z"),
        },
        {
          id: "relation-produced",
          kind: "derived_from",
          direction: "produced",
          peer: {
            id: "handoff",
            title: "Send the handoff",
            column_id: "done",
          },
          reason: "The handoff follows the confirmed dates.",
          created_at: T("2026-01-15T11:45:00Z"),
          source_result_id: "history-3",
        },
      ],
      blockers: [],
    },
    {
      id: "stalled-rotation",
      column_id: "building",
      title: "Confirm backup rotation",
      description: "Check the retention window with operations.",
      task_type: "task",
      taker: null,
      active_workers: [],
      result_count: 1,
    },
    {
      ...board.cards[2],
      active_workers: [],
      result_count: 1,
    },
  ],
};
const cardHistoryResults = {
  items: [
    {
      id: "history-3",
      created_at: T("2026-01-15T11:45:00Z"),
      outcome: "completed",
      author: { kind: "human", id: "local-human" },
      worker: historyWorkerTake,
      summary:
        "Confirmed the publication window and documented the long migration caveat for every regional release owner, including the fallback schedule and the remaining approvals still needed before launch.",
      session_id: "sess-conv",
      session_available: true,
      launch_id: "launch-history",
      skill_ref: "/!/openspec-explore",
      skill_name: "openspec-explore",
      output_artifacts: [
        {
          id: "artifact-output-proposal",
          kind: "openspec",
          reference: {
            change: "add-openspec-panel",
            archived: false,
            artifact: "proposal",
          },
          created_at: T("2026-01-15T11:45:00Z"),
          reason: "Published the revised proposal.",
          status: "available",
        },
        {
          id: "artifact-output-unavailable",
          kind: "openspec",
          reference: {
            change: "2026-12-20-add-greeting",
            archived: true,
            artifact: "tasks",
            section: "2",
          },
          created_at: T("2026-01-15T11:45:00Z"),
          status: "unavailable",
        },
      ],
    },
    {
      id: "history-2",
      created_at: T("2026-01-15T11:20:00Z"),
      outcome: "failed",
      summary: "The drafting run failed before producing a complete checklist.",
      session_id: "sess-deleted",
      session_available: false,
      launch_id: "launch-history-explore",
      skill_ref: "/workspace-main/Review",
      skill_name: "Review",
    },
    {
      id: "history-1",
      created_at: T("2026-01-15T10:40:00Z"),
      outcome: "cancelled",
      summary: "Stopped after the schedule changed.",
      session_id: "sess-review",
      session_available: true,
      document: { id: "history-document", kind: "review" },
    },
  ],
  next_cursor: null,
};
const projectTaskSessions = {
  items: [
    {
      ...convSession,
      task_link_count: linkedTaskSummaries.length,
      linked_tasks: linkedTaskSummaries.slice(0, 3),
    },
    {
      ...convSession,
      id: "sess-single-task",
      title:
        "A long conversation title that wraps beside the task summary column",
      task_link_count: 1,
      linked_tasks: [linkedTaskSummaries[1]],
    },
    {
      ...convSession,
      id: "sess-no-task",
      title: "No linked tasks",
      task_link_count: 0,
      linked_tasks: [],
    },
  ],
  next_cursor: null,
};
const projectApiPath = `/v1/workspaces/${project.workspace_id}/projects`;
const openspecPath = `${projectApiPath}/${project.id}/openspec`;
const openspecState = {
  compatibility: {
    supported: true,
    version: "2.5.0",
    install_scope: "standalone",
    supported_range: ">=2.5.0 <2.6.0",
  },
  changes: [
    {
      name: "add-openspec-panel",
      created: "2026-12-09",
      modified_at: "2026-12-09T09:00:00Z",
      schema: "spec-driven",
      artifacts: [
        { id: "proposal", present: true, status: "done" },
        { id: "specs", present: true, status: "done" },
        { id: "design", present: true, status: "done" },
        { id: "tasks", present: true, status: "done" },
      ],
      completed_tasks: 1,
      total_tasks: 4,
    },
    {
      name: "refresh-readme",
      created: "2026-12-02",
      modified_at: "2026-12-08T16:30:00Z",
      schema: "spec-driven",
      artifacts: [
        { id: "proposal", present: true, status: "done" },
        { id: "specs", present: false, status: "skipped" },
        { id: "design", present: false, status: "pending" },
        { id: "tasks", present: true, status: "done" },
      ],
      completed_tasks: 1,
      total_tasks: 2,
    },
  ],
  actions: [
    {
      id: "propose",
      label: "Propose",
      command: "/opsx-propose",
      available: true,
    },
    {
      id: "continue",
      label: "Continue",
      command: "/opsx-continue",
      available: true,
    },
    {
      id: "apply",
      label: "Apply",
      command: "/opsx-apply",
      available: true,
    },
    {
      id: "archive",
      label: "Archive",
      command: "/opsx-archive",
      available: false,
      reason: "No command template named opsx-archive.",
    },
  ],
};
const openspecArchive = {
  changes: [
    {
      name: "2026-12-01-readable-archive",
      created: "2026-11-28",
      modified_at: "2026-12-01T12:00:00Z",
      schema: "spec-driven",
      artifacts: [
        { id: "proposal", present: true, status: "done" },
        { id: "tasks", present: true, status: "done" },
      ],
      completed_tasks: 2,
      total_tasks: 2,
    },
    {
      name: "2026-11-20-initial-panel",
      created: "2026-11-20",
      modified_at: "2026-11-20T12:00:00Z",
      schema: "spec-driven",
      artifacts: [
        { id: "proposal", present: true, status: "done" },
        { id: "tasks", present: true, status: "done" },
      ],
      completed_tasks: 4,
      total_tasks: 4,
    },
  ],
};
const openspecTasksText = [
  "# Tasks",
  "",
  "## Build",
  "",
  "- [x] Define the project opt-in",
  "- [~] Read changes and the archive",
  "  - [ ] Offer the panel tab",
  "  - [ ] Start actions as turns",
].join("\n");
const openspecProposalText = [
  "# Add the OpenSpec panel",
  "",
  "The session panel reads the project's changes and starts actions as turns.",
  "",
  "Reference: https://example.test/openspec/changes/add-openspec-panel-and-documentation-for-the-project-view-navigator-and-artifact-reader",
  "",
  "| Surface | Behavior |",
  "| --- | --- |",
  "| Project view | Current and Archived navigator beside the reader with resizable panes |",
  "| Session view | Compact sequential changes with icon commands for the current chat |",
  "",
  "~~~text",
  "openspec status --change add-openspec-panel --json # a deliberately long command line to verify local horizontal scrolling in the reader",
  "~~~",
].join("\n");
const openspecChange = {
  name: "add-openspec-panel",
  modified_at: "2026-12-09T09:00:00Z",
  schema: "spec-driven",
  created: "2026-12-09",
  goal: "Show OpenSpec work beside the conversation",
  skip_specs: false,
  artifacts: openspecState.changes[0].artifacts,
  tasks: [
    { text: "Define the project opt-in", completed: true, line: 5 },
    { text: "Read changes and the archive", completed: false, line: 6 },
    { text: "Offer the panel tab", completed: false, line: 7 },
    { text: "Start actions as turns", completed: false, line: 8 },
  ],
  completed_tasks: 1,
  total_tasks: 4,
  delta_capabilities: ["openspec"],
};
const archivedOpenSpecChange = {
  ...openspecArchive.changes[0],
  goal: "Keep archived plans readable",
  skip_specs: false,
  tasks: [
    { text: "Keep the archive entry readable", completed: true, line: 4 },
    { text: "Confirm the copied link", completed: true, line: 17 },
  ],
  delta_capabilities: [],
};
const archivedTaskLines = [
  "# Tasks",
  "",
  "## 1. Review",
  "- [x] Keep the archive entry readable",
  "",
  "## 2. Check the reader",
  "Reference: https://example.test/openspec/changes/add-openspec-panel-and-documentation-for-the-project-view-navigator-and-artifact-reader",
  "",
  "| Surface | Expected behavior |",
  "| --- | --- |",
  "| Archive reference | The full archive directory name always selects the same archived change in either OpenSpec view. |",
  "",
  "~~~text",
  "openspec status --change add-openspec-panel --json # this command line scrolls inside the reader",
  "~~~",
  "",
  "- [x] Confirm the copied link",
  "",
  "## 1. Review follow-up",
];
const archivedOpenSpecTasks = {
  path: "tasks.md",
  text: archivedTaskLines.join("\n"),
  sections: archivedTaskLines.flatMap((line, index) => {
    const heading = /^## (\d+)\. (.+)$/.exec(line);
    return heading
      ? [{ key: heading[1], heading: line.slice(3), line: index + 1 }]
      : [];
  }),
};

function openspecReferenceFixture(query) {
  const archived = query.get("archived") === "true";
  const detail = archived ? archivedOpenSpecChange : openspecChange;
  const artifact = query.get("artifact");
  const capability = query.get("capability");
  const section = query.get("section");
  const problem = (status, code, title, extra = {}) => ({
    type: `https://aodev.dev/problems/${code.replaceAll("_", "-")}`,
    status,
    code,
    title,
    ...extra,
  });
  if (detail.name !== query.get("change"))
    return problem(
      404,
      "openspec_change_not_found",
      "OpenSpec change not found",
    );
  if (capability && !detail.delta_capabilities.includes(capability))
    return problem(404, "openspec_file_not_found", "OpenSpec file not found");
  const sections = archived
    ? archivedOpenSpecTasks.sections.filter((entry) => entry.key === section)
    : [];
  if (sections.length > 1)
    return problem(
      409,
      "openspec_reference_ambiguous",
      "Ambiguous OpenSpec reference",
      {
        section_candidates: sections,
      },
    );
  if (section && !sections.length)
    return problem(
      404,
      "openspec_section_not_found",
      "OpenSpec section not found",
    );
  return {
    project_id: project.id,
    created: detail.created,
    reference: {
      change: detail.name,
      archived,
      ...(artifact ? { artifact } : {}),
      ...(capability ? { capability } : {}),
      ...(section ? { section } : {}),
    },
    ...(sections.length === 1 ? { section: sections[0] } : {}),
  };
}

let currentShot = "";

function fixtures(url) {
  const path = url.pathname;
  if (path === "/v1/info") return info;
  if (path === projectApiPath)
    return { items: [emptyProject, project], next_cursor: null };
  if (path === `${projectApiPath}/${project.id}`) return project;
  const activeBoard = info.capabilities.includes("task-result-history")
    ? boardWithHistory
    : info.capabilities.includes("task-session-links")
      ? boardWithLinks
      : board;
  if (path === `${projectApiPath}/${project.id}/board`) return activeBoard;
  if (path === `${projectApiPath}/${project.id}/board/cards/launch-notes`)
    return activeBoard.cards[0];
  if (path === `${projectApiPath}/${project.id}/board/run-skills`)
    return runSkillChoices;
  if (path === `${projectApiPath}/${project.id}/board/cards/launch-notes/runs`)
    return currentShot.startsWith("board-skill-history")
      ? boardRunHistory
      : { items: [] };
  if (
    path === `${projectApiPath}/${project.id}/board/cards/review-dates/results`
  )
    return cardHistoryResults;
  if (
    path === `${projectApiPath}/${project.id}/board/cards/launch-notes/results`
  )
    return currentShot.startsWith("board-skill-history")
      ? boardRunResults
      : currentShot.startsWith("board-artifacts")
        ? cardHistoryResults
        : { items: [], next_cursor: null };
  if (
    path === `${projectApiPath}/${project.id}/board/cards/launch-notes/sessions`
  )
    return { items: linkedSessionDetails, next_cursor: null };
  if (path === `${projectApiPath}/${project.id}/board/openspec/tasks`)
    return {
      items: [
        {
          card_id: "launch-notes",
          title: "Draft launch notes",
          column_id: "backlog",
          roles: ["input", "result"],
          result_ids: ["history-3"],
        },
        {
          card_id: "review-dates",
          title: "Confirm release dates",
          column_id: "building",
          roles: ["input"],
          result_ids: [],
        },
      ],
    };
  if (path === openspecPath) return openspecState;
  if (path === `${openspecPath}/resolve`)
    return openspecReferenceFixture(url.searchParams);
  if (path === `${openspecPath}/archive`) return openspecArchive;
  const archivedPath = `${openspecPath}/archive/${archivedOpenSpecChange.name}`;
  if (path === archivedPath) return archivedOpenSpecChange;
  if (path === `${archivedPath}/artifacts/proposal`)
    return { path: "proposal.md", text: "# Keep archived plans readable\n" };
  if (path === `${archivedPath}/artifacts/tasks`) return archivedOpenSpecTasks;
  if (path === `${openspecPath}/changes/add-openspec-panel`)
    return openspecChange;
  if (path === `${openspecPath}/changes/add-openspec-panel/artifacts/proposal`)
    return { path: "proposal.md", text: openspecProposalText };
  if (path === `${openspecPath}/changes/add-openspec-panel/artifacts/tasks`)
    return { path: "tasks.md", text: openspecTasksText };
  if (path === `${openspecPath}/changes/add-openspec-panel/artifacts/design`)
    return {
      path: "design.md",
      text: "# Design\n\nKeep the project navigator beside the selected document.\n",
    };
  if (path === `${openspecPath}/changes/add-openspec-panel/specs/openspec`)
    return {
      path: "specs/openspec/spec.md",
      text: "# openspec\n\n## ADDED Requirements\n\n### Requirement: Panel tab\n\nThe panel offers the process beside the conversation.\n",
    };
  if (path === "/v1/backends") return backends;
  if (path === "/v1/backends/conformance") return backendDetail;
  if (path === "/v1/integrations") return integrationCatalogue;
  if (path === "/v1/integrations/exa") return integrationCatalogue[0];
  if (path === "/v1/integrations/tavily") return integrationCatalogue[1];
  if (path === "/v1/mcp-integrations") return [mcpIntegration];
  if (path === "/v1/mcp-integrations/mcp-cad") return mcpIntegration;
  if (path === "/v1/mcp-integrations/mcp-cad/tools") return mcpTools;
  if (path === "/v1/system/config") return systemConfig;
  if (path === "/v1/system/config/sources") return configSources;
  if (path === "/v1/skills") return { items: [skill], next_cursor: null };
  if (path === "/v1/disk-skills")
    return { items: [diskSkill], next_cursor: null };
  if (path === "/v1/agents/agent-writer") return agent;
  if (path === "/v1/agents") return { items: [agent], next_cursor: null };
  if (path === "/v1/roles") return { items: [role], next_cursor: null };
  if (path === "/v1/sessions") {
    if (url.searchParams.has("agent_id")) return affectedSessions;
    if (currentShot.startsWith("project-tasks")) return projectTaskSessions;
    if (currentShot.startsWith("board-edit-review"))
      return {
        items: [boardEditSession, ...sessions.items],
        next_cursor: null,
      };
    if (currentShot.startsWith("artifact-edit-review"))
      return {
        items: [artifactEditSession, ...sessions.items],
        next_cursor: null,
      };
    return sessions;
  }
  if (path === "/v1/sessions/sess-conv/tasks")
    return { items: linkedTaskDetails, next_cursor: null };
  if (path === "/v1/sessions/sess-commands") return commandSession;
  if (path === "/v1/sessions/sess-commands/messages") return commandMessages;
  if (path === "/v1/sessions/sess-commands/commands") return commandCatalog;
  if (path === "/v1/sessions/sess-commands/commands/invocations")
    return commandHistory;
  if (path === "/v1/sessions/sess-board-edit") return boardEditSession;
  if (path === "/v1/sessions/sess-artifact-edit") return artifactEditSession;
  if (path === "/v1/sessions/sess-artifact-edit/messages")
    return artifactEditMessages;
  if (path === "/v1/sessions/sess-artifact-edit/tool-approval-requests")
    return { items: [artifactEditRequest] };
  if (path === "/v1/sessions/sess-artifact-edit/board-edit-reviews")
    return { items: [], next_cursor: null };
  if (path === "/v1/sessions/sess-artifact-edit/tool-approvals")
    return { items: [] };
  if (path === "/v1/sessions/sess-board-edit/messages")
    return boardEditMessages;
  if (path === "/v1/sessions/sess-board-edit/tool-approval-requests")
    return { items: [boardEditRequest] };
  if (path === "/v1/sessions/sess-board-edit/board-edit-reviews")
    return { items: [], next_cursor: null };
  if (path === "/v1/sessions/sess-board-edit/tool-approvals")
    return { items: [] };
  const msg = path.match(/^\/v1\/sessions\/([^/]+)\/messages$/);
  if (msg) return msg[1] === "sess-conv" ? convMessages : emptyMessages;
  const one = path.match(/^\/v1\/sessions\/([^/]+)$/);
  if (one) {
    if (one[1] === "sess-conv")
      return info.capabilities.includes("task-session-links")
        ? {
            ...convSession,
            task_link_count: linkedTaskSummaries.length,
            linked_tasks: linkedTaskSummaries.slice(0, 3),
          }
        : convSession;
    return emptySession;
  }
  return null;
}

// --- static server for web/dist -------------------------------------------
const MIME = {
  ".html": "text/html",
  ".js": "text/javascript",
  ".css": "text/css",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".json": "application/json",
};

function serveStatic(req, res) {
  const url = new URL(req.url ?? "/", BASE);
  let rel = normalize(decodeURIComponent(url.pathname)).replace(
    /^([/\\])+/,
    "",
  );
  if (rel === "" || rel === ".") rel = "index.html";
  const file = join(DIST, rel);
  readFile(file)
    .then((buf) => {
      res.writeHead(200, {
        "content-type": MIME[extname(file)] ?? "application/octet-stream",
      });
      res.end(buf);
    })
    .catch(() => {
      // SPA fallback: anything unknown serves the app shell.
      readFile(join(DIST, "index.html"))
        .then((buf) => {
          res.writeHead(200, { "content-type": "text/html" });
          res.end(buf);
        })
        .catch(() => {
          res.writeHead(404).end("not found");
        });
    });
}

// --- subjects -------------------------------------------------------------
const SUBJECTS = [
  {
    name: "session-panel",
    hash: "#/sessions/sess-conv/panel/board",
    projectBoard: true,
    viewport: { width: 1280, height: 800 },
    waitSelector: ".board-columns",
  },
  {
    name: "session-panel-narrow",
    hash: "#/sessions/sess-conv/panel/board",
    projectBoard: true,
    viewport: { width: 390, height: 844 },
    waitSelector: ".board-columns",
  },
  {
    name: "board-run-actions",
    hash: "#/sessions/sess-conv/panel/board/cards/launch-notes",
    projectBoard: true,
    action: "open-board-run",
    runSkill: true,
    viewport: { width: 1280, height: 800 },
  },
  {
    name: "board-run-actions-narrow",
    hash: "#/sessions/sess-conv/panel/board/cards/launch-notes",
    projectBoard: true,
    action: "open-board-run",
    runSkill: true,
    viewport: { width: 390, height: 844 },
  },
  {
    name: "board-skill-history",
    hash: "#/sessions/sess-conv/panel/board/cards/launch-notes",
    projectBoard: true,
    action: "open-board-skill-history",
    runSkill: true,
    waitSelector: ".board-result-list",
    viewport: { width: 1280, height: 1400 },
  },
  {
    name: "board-skill-history-narrow",
    hash: "#/sessions/sess-conv/panel/board/cards/launch-notes",
    projectBoard: true,
    action: "open-board-skill-history",
    runSkill: true,
    waitSelector: ".board-result-list",
    viewport: { width: 390, height: 1600 },
  },
  {
    name: "session-panel-openspec",
    hash: "#/sessions/sess-conv/panel/openspec",
    projectBoard: true,
    viewport: { width: 1280, height: 900 },
    waitSelector: ".openspec-changes",
  },
  {
    name: "session-panel-openspec-change",
    hash: "#/sessions/sess-conv/panel/openspec/changes/add-openspec-panel",
    projectBoard: true,
    action: "select-openspec-tasks",
    viewport: { width: 1280, height: 1100 },
    waitSelector: ".openspec-artifact-body input[type='checkbox']",
  },
  {
    name: "session-panel-openspec-narrow",
    hash: "#/sessions/sess-conv/panel/openspec",
    projectBoard: true,
    viewport: { width: 390, height: 844 },
    waitSelector: ".openspec-changes",
  },
  {
    name: "project-openspec",
    hash: "#/projects/release-plan/openspec/changes/add-openspec-panel",
    projectOpenSpec: true,
    viewport: { width: 1280, height: 900 },
    waitSelector: ".openspec-change",
  },
  {
    name: "project-openspec-narrow",
    hash: "#/projects/release-plan/openspec/changes/add-openspec-panel",
    projectOpenSpec: true,
    viewport: { width: 390, height: 900 },
    fullPage: true,
    waitSelector: ".openspec-change",
  },
  {
    name: "project-openspec-list",
    hash: "#/projects/release-plan/openspec",
    projectOpenSpec: true,
    viewport: { width: 1280, height: 800 },
    waitSelector: ".openspec-nav-list",
  },
  ...[
    {
      prefix: "project-openspec-reference",
      base: "#/projects/release-plan/openspec",
      projectOpenSpec: true,
      errorTarget: "/changes/add-openspec-panel/specs/removed-capability",
      errorSelector: ".openspec-reference-issue a[href$='/specs']",
    },
    {
      prefix: "session-panel-openspec-reference",
      base: "#/sessions/sess-conv/panel/openspec",
      projectBoard: true,
      errorTarget: `/archive/${archivedOpenSpecChange.name}/tasks/1`,
      errorSelector: ".openspec-reference-issue .openspec-candidate-list",
    },
  ].flatMap(({ prefix, base, errorTarget, errorSelector, ...flags }) =>
    [
      { width: 1280, height: 980 },
      { width: 390, height: 844 },
    ].flatMap((viewport) => {
      const size = viewport.width === 390 ? "narrow" : "wide";
      return [
        {
          ...flags,
          name: `${prefix}-tasks-${size}`,
          hash: `${base}/archive/${archivedOpenSpecChange.name}/tasks/2`,
          viewport,
          openspecReferences: true,
          waitSelector: ".openspec-sections a[aria-current='location']",
        },
        {
          ...flags,
          name: `${prefix}-error-${size}`,
          hash: `${base}${errorTarget}`,
          viewport,
          openspecReferences: true,
          waitSelector: errorSelector,
        },
      ];
    }),
  ),
  {
    name: "conversation",
    hash: "#/sessions/sess-conv",
    projectBoard: true,
    waitSelector: ".project-new-chat",
    viewport: { width: 1280, height: 800 },
  },
  {
    name: "task-links",
    hash: "#/sessions/sess-conv/panel/board",
    projectBoard: true,
    taskLinks: true,
    waitSelector: ".board-columns",
    viewport: { width: 1280, height: 800 },
  },
  {
    name: "task-links-narrow",
    hash: "#/sessions/sess-conv/panel/board",
    projectBoard: true,
    taskLinks: true,
    waitSelector: ".board-columns",
    viewport: { width: 390, height: 844 },
  },
  {
    name: "task-links-header-narrow",
    hash: "#/sessions/sess-conv",
    projectBoard: true,
    taskLinks: true,
    waitSelector: ".composer",
    viewport: { width: 390, height: 844 },
  },
  {
    name: "task-links-overflow",
    hash: "#/sessions/sess-conv",
    projectBoard: true,
    taskLinks: true,
    action: "open-task-overflow",
    waitSelector: ".linked-task-menu",
    viewport: { width: 1280, height: 800 },
  },
  {
    name: "board-links",
    hash: "#/projects/release-plan/board",
    projectBoard: true,
    taskLinks: true,
    waitSelector: ".project-board-columns",
    viewport: { width: 1280, height: 900 },
  },
  {
    name: "board-links-expanded",
    hash: "#/projects/release-plan/board",
    projectBoard: true,
    taskLinks: true,
    action: "open-linked-sessions",
    waitSelector: ".board-linked-sessions",
    viewport: { width: 1280, height: 1000 },
  },
  {
    name: "board-history",
    hash: "#/projects/release-plan/board",
    projectBoard: true,
    history: true,
    action: "open-board-history",
    waitSelector: ".board-result-list",
    viewport: { width: 1280, height: 1600 },
  },
  {
    name: "board-relations",
    hash: "#/projects/release-plan/board",
    projectBoard: true,
    history: true,
    relations: true,
    action: "open-board-links",
    waitSelector: ".board-link-list",
    viewport: { width: 1280, height: 1000 },
  },
  {
    name: "board-relations-narrow",
    hash: "#/projects/release-plan/board",
    projectBoard: true,
    history: true,
    relations: true,
    action: "open-board-links",
    waitSelector: ".board-link-list",
    viewport: { width: 390, height: 1200 },
  },
  {
    name: "board-history-narrow",
    hash: "#/projects/release-plan/board",
    projectBoard: true,
    history: true,
    action: "open-board-history",
    waitSelector: ".board-result-list",
    viewport: { width: 390, height: 1800 },
  },
  {
    name: "board-artifacts",
    hash: "#/projects/release-plan/board",
    projectBoard: true,
    history: true,
    artifacts: true,
    action: "open-board-artifacts",
    waitSelector: ".board-artifact-groups",
    viewport: { width: 1280, height: 1400 },
  },
  {
    name: "board-artifacts-narrow",
    hash: "#/projects/release-plan/board",
    projectBoard: true,
    history: true,
    artifacts: true,
    action: "open-board-artifacts",
    waitSelector: ".board-artifact-groups",
    viewport: { width: 390, height: 2000 },
  },
  {
    name: "openspec-linked-tasks",
    hash: `#/projects/release-plan/openspec/archive/${archivedOpenSpecChange.name}`,
    projectOpenSpec: true,
    artifacts: true,
    openspecReferences: true,
    action: "open-linked-tasks",
    waitSelector: ".openspec-linked-task-list",
    viewport: { width: 1280, height: 1000 },
  },
  {
    name: "openspec-linked-tasks-narrow",
    hash: `#/projects/release-plan/openspec/archive/${archivedOpenSpecChange.name}`,
    projectOpenSpec: true,
    artifacts: true,
    openspecReferences: true,
    action: "open-linked-tasks",
    waitSelector: ".openspec-linked-task-list",
    viewport: { width: 390, height: 1100 },
  },
  {
    name: "artifact-edit-review",
    hash: "#/sessions/sess-artifact-edit",
    waitSelector: ".board-edit-card",
    viewport: { width: 1280, height: 1200 },
  },
  {
    name: "artifact-edit-review-narrow",
    hash: "#/sessions/sess-artifact-edit",
    waitSelector: ".board-edit-card",
    viewport: { width: 390, height: 1400 },
  },
  {
    name: "board-finish",
    hash: "#/projects/release-plan/board",
    projectBoard: true,
    history: true,
    action: "open-board-finish",
    waitSelector: ".board-finish-dialog",
    viewport: { width: 1280, height: 800 },
  },
  {
    name: "board-finish-narrow",
    hash: "#/projects/release-plan/board",
    projectBoard: true,
    history: true,
    action: "open-board-finish",
    waitSelector: ".board-finish-dialog",
    viewport: { width: 390, height: 850 },
  },
  {
    name: "project-tasks",
    hash: "#/projects/release-plan/sessions",
    projectSettings: true,
    taskLinks: true,
    waitSelector: ".project-sessions-table",
    viewport: { width: 1280, height: 800 },
  },
  {
    name: "project-tasks-narrow",
    hash: "#/projects/release-plan/sessions",
    projectSettings: true,
    taskLinks: true,
    waitSelector: ".project-sessions-table",
    viewport: { width: 600, height: 800 },
    fullPage: true,
  },
  {
    name: "board-edit-review",
    hash: "#/sessions/sess-board-edit",
    waitSelector: ".board-edit-card",
    viewport: { width: 1280, height: 1200 },
  },
  {
    name: "board-edit-review-narrow",
    hash: "#/sessions/sess-board-edit",
    waitSelector: ".board-edit-card",
    viewport: { width: 390, height: 1400 },
  },
  {
    name: "sidebar-navigation",
    hash: "#/sessions/sess-conv",
    projectNavigation: true,
    viewport: { width: 1280, height: 800 },
    waitSelector: ".project-group",
  },
  {
    name: "sidebar-navigation-drawer",
    hash: "#/sessions/sess-conv",
    projectNavigation: true,
    action: "open-sidebar",
    viewport: { width: 390, height: 844 },
    waitSelector: ".project-group",
  },
  {
    name: "composer-branch",
    hash: "#/sessions/sess-conv",
    action: "branch-draft",
    viewport: { width: 1280, height: 800 },
  },
  {
    name: "composer-branch-narrow",
    hash: "#/sessions/sess-conv",
    action: "branch-draft",
    viewport: { width: 390, height: 844 },
  },
  {
    name: "conversation-exec",
    hash: "#/sessions/sess-conv",
    projectBoard: true,
    action: "expand-exec",
    waitSelector: ".exec-result",
    viewport: { width: 1280, height: 800 },
  },
  {
    name: "empty-chat",
    hash: "#/sessions/sess-empty",
    viewport: { width: 1280, height: 800 },
  },
  {
    name: "chat-commands",
    hash: "#/sessions/sess-commands",
    action: "show-commands",
    viewport: { width: 1280, height: 800 },
  },
  { name: "system", hash: "#/system", viewport: { width: 1280, height: 800 } },
  {
    name: "system-backends",
    hash: "#/system#backends",
    waitSelector: ".backend-list",
    viewport: { width: 1280, height: 800 },
  },
  {
    name: "system-backend-detail",
    hash: "#/system/backends/conformance",
    waitSelector: ".backend-detail-pane",
    viewport: { width: 1280, height: 1400 },
  },
  {
    name: "system-integrations",
    hash: "#/system#integrations",
    waitSelector: ".backend-list",
    viewport: { width: 1280, height: 800 },
  },
  {
    name: "system-integration-detail",
    hash: "#/system/integrations/exa",
    waitSelector: ".integration-settings",
    viewport: { width: 1280, height: 1000 },
  },
  {
    name: "system-integrations-narrow",
    hash: "#/system#integrations",
    waitSelector: ".backend-list",
    viewport: { width: 600, height: 800 },
    fullPage: true,
  },
  {
    name: "system-integration-detail-narrow",
    hash: "#/system/integrations/exa",
    waitSelector: ".integration-settings",
    viewport: { width: 600, height: 800 },
    fullPage: true,
  },
  {
    name: "system-mcp-integration-detail",
    hash: "#/system/integrations/mcp-cad",
    waitSelector: ".mcp-integration-settings",
    action: "show-mcp-timeouts",
    viewport: { width: 1280, height: 1100 },
  },
  {
    name: "system-mcp-integration-detail-narrow",
    hash: "#/system/integrations/mcp-cad",
    waitSelector: ".mcp-integration-settings",
    action: "show-mcp-timeouts",
    viewport: { width: 600, height: 900 },
    fullPage: true,
  },
  {
    name: "skills",
    hash: "#/skills",
    action: "create-skill",
    viewport: { width: 1280, height: 800 },
  },
  {
    name: "skills-narrow",
    hash: "#/skills",
    viewport: { width: 600, height: 800 },
    fullPage: true,
  },
  {
    name: "projects",
    hash: "#/projects",
    projectSettings: true,
    waitSelector: ".backends-layout",
    viewport: { width: 1280, height: 800 },
  },
  {
    name: "projects-narrow",
    hash: "#/projects",
    projectSettings: true,
    waitSelector: ".backends-layout",
    viewport: { width: 600, height: 800 },
    fullPage: true,
  },
  {
    name: "project-detail",
    hash: "#/projects/release-plan",
    projectSettings: true,
    waitSelector: ".project-detail",
    viewport: { width: 1280, height: 1000 },
  },
  {
    name: "project-detail-narrow",
    hash: "#/projects/release-plan",
    projectSettings: true,
    waitSelector: ".project-detail",
    viewport: { width: 600, height: 800 },
    fullPage: true,
  },
  {
    name: "project-delete-confirmation",
    hash: "#/projects/release-plan",
    projectSettings: true,
    action: "confirm-project-delete",
    viewport: { width: 1280, height: 900 },
  },
  {
    name: "project-delete-confirmation-narrow",
    hash: "#/projects/release-plan",
    projectSettings: true,
    action: "confirm-project-delete",
    viewport: { width: 390, height: 844 },
  },
  {
    name: "agents",
    hash: "#/agents",
    waitSelector: ".backend-list",
    viewport: { width: 1280, height: 800 },
  },
  {
    name: "roles",
    hash: "#/roles",
    action: "select-role",
    waitSelector: ".backends-layout",
    viewport: { width: 1280, height: 1000 },
    fullPage: true,
  },
  {
    name: "roles-narrow",
    hash: "#/roles",
    action: "select-role",
    waitSelector: ".backends-layout",
    viewport: { width: 390, height: 800 },
    fullPage: true,
  },
  {
    name: "agent-selection",
    hash: "#/agents",
    action: "create-agent",
    viewport: { width: 1280, height: 800 },
  },
  {
    name: "agent-edit-affected-chats",
    hash: "#/agents/agent-writer",
    action: "edit-agent",
    viewport: { width: 1280, height: 800 },
  },
  {
    name: "agent-edit-no-workspace",
    hash: "#/agents/agent-writer",
    action: "edit-agent",
    workspaceId: null,
    viewport: { width: 1280, height: 800 },
  },
  {
    name: "agent-edit-affected-chats-narrow",
    hash: "#/agents/agent-writer",
    action: "edit-agent",
    viewport: { width: 600, height: 800 },
  },
  {
    name: "session-skills",
    hash: "#/sessions/sess-conv",
    action: "open-session-skills",
    viewport: { width: 1280, height: 800 },
  },
  {
    name: "narrow",
    hash: "#/sessions/sess-conv",
    viewport: { width: 600, height: 800 },
  },
];

async function main() {
  const subjects = process.env.AODEV_SHOTS_SUBJECT
    ? SUBJECTS.filter((subject) =>
        subject.name.startsWith(process.env.AODEV_SHOTS_SUBJECT),
      )
    : SUBJECTS;
  await mkdir(OUT, { recursive: true });
  const server = createServer(serveStatic);
  await new Promise((resolve) => server.listen(PORT, "127.0.0.1", resolve));

  const browser = await chromium.launch();
  try {
    for (const subject of subjects) {
      currentShot = subject.name;
      info.capabilities = info.capabilities.filter(
        (capability) =>
          ![
            "session-commands",
            "session-branching",
            "projects",
            "project-kanban-board",
            "project-board-runs",
            "project-board-session-summaries",
            "task-result-history",
            "task-run-skill",
            "task-session-links",
            "task-artifact-references",
            "session-panel",
            "openspec",
            "openspec-artifact-references",
            "agent-roles",
          ].includes(capability),
      );
      if (subject.taskLinks) info.capabilities.push("task-session-links");
      if (subject.history) info.capabilities.push("task-result-history");
      if (subject.relations) info.capabilities.push("task-relations");
      if (subject.runSkill)
        info.capabilities.push("task-result-history", "task-run-skill");
      if (
        subject.action === "open-board-run" ||
        subject.action === "open-board-skill-history"
      )
        info.capabilities.push("project-board-runs");
      if (subject.action === "branch-draft")
        info.capabilities.push("session-branching");
      if (subject.action === "show-commands")
        info.capabilities.push("session-commands");
      if (subject.name.startsWith("roles"))
        info.capabilities.push("agent-roles");
      if (subject.name.startsWith("board-edit-review"))
        info.capabilities.push("tool-approvals", "project-board-edit-approval");
      if (subject.name.startsWith("artifact-edit-review"))
        info.capabilities.push(
          "tool-approvals",
          "project-board-edit-approval",
          "task-artifact-references",
        );
      if (subject.artifacts)
        info.capabilities.push(
          "task-artifact-references",
          "project-kanban-board",
        );
      if (subject.projectBoard)
        info.capabilities.push(
          "projects",
          "project-kanban-board",
          "session-panel",
          "openspec",
        );
      else if (subject.projectOpenSpec)
        info.capabilities.push("projects", "openspec");
      else if (subject.projectSettings) info.capabilities.push("projects");
      if (subject.openspecReferences)
        info.capabilities.push("openspec-artifact-references");
      if (subject.projectNavigation)
        info.capabilities.push(
          "projects",
          "session-project-move",
          "project-kanban-board",
        );
      info.active_workspace_id =
        subject.workspaceId === undefined
          ? "workspace-main"
          : subject.workspaceId;
      agent.workspace_id = info.active_workspace_id;
      for (const palette of PALETTES) {
        for (const theme of ["light", "dark"]) {
          const context = await browser.newContext({
            ...CONTEXT,
            viewport: subject.viewport,
            colorScheme: theme,
          });
          const page = await context.newPage();
          await page.clock.install({ time: NOW });
          await page.addInitScript(
            ([url, token]) => {
              localStorage.setItem("aodev.url", url);
              localStorage.setItem("aodev.token", token);
            },
            [BASE, "shots-token"],
          );
          await page.route("**/v1/**", (route) => {
            const url = new URL(route.request().url());
            const body = fixtures(url);
            if (body === null)
              return route.fulfill({ status: 404, body: "{}" });
            if (
              url.pathname === `${openspecPath}/resolve` &&
              body.status >= 400
            )
              return route.fulfill({
                status: body.status,
                contentType: "application/problem+json",
                body: JSON.stringify(body),
              });
            return route.fulfill({
              status: 200,
              contentType: "application/json",
              body: JSON.stringify(body),
              ...(url.pathname === "/v1/system/config"
                ? { headers: { ETag: '"shots-revision-1"' } }
                : {}),
            });
          });
          await page.route("**/web-config.js", (route) =>
            route.fulfill({
              contentType: "application/javascript",
              body: `document.documentElement.dataset.palette = "${palette}";`,
            }),
          );
          await page.goto(`${BASE}/${subject.hash}`, { waitUntil: "load" });
          if (subject.action === "open-board-run") {
            await page
              .getByRole("button", { name: "Run", exact: true })
              .click();
            const run = page.getByRole("region", { name: "Run" });
            await run.getByRole("button", { name: "Add agent" }).waitFor();
            if (subject.runSkill)
              await run.locator(".board-run-skill-options").waitFor();
            await run.locator(".final-actions").scrollIntoViewIfNeeded();
          } else if (subject.action === "open-board-skill-history") {
            await page.locator(".board-run-history").waitFor();
            await page.getByRole("button", { name: /^Results \(/ }).click();
            await page.locator(".board-result-list").waitFor();
          } else if (subject.action === "select-openspec-tasks") {
            await page.getByRole("tab", { name: /Tasks/ }).click();
          } else if (subject.action === "confirm-project-delete") {
            await page.getByRole("button", { name: /Delete project/ }).click();
            await page
              .getByRole("dialog", { name: "Delete project" })
              .waitFor();
          } else if (subject.action === "show-mcp-timeouts") {
            await page
              .getByLabel("Tool call timeout (seconds)")
              .scrollIntoViewIfNeeded();
          } else if (subject.action === "create-skill") {
            await page.getByRole("button", { name: "Create Skill" }).click();
          } else if (subject.action === "create-agent") {
            await page.getByRole("button", { name: "Create agent" }).click();
          } else if (subject.action === "edit-agent") {
            await page.getByRole("heading", { name: "Edit agent" }).waitFor();
            await page.getByText("Earlier: 3 chats").waitFor();
            await page.evaluate(() => window.scrollTo(0, 0));
          } else if (subject.action === "select-role") {
            await page
              .getByRole("link", { name: "Reviewer", exact: true })
              .click();
            await page.locator(".page-content").evaluate((element) => {
              element.style.height = "auto";
              element.style.maxHeight = "none";
              element.style.overflow = "visible";
            });
          } else if (subject.action === "show-commands") {
            await page.locator(".transcript-template-command summary").click();
            await page
              .getByText("Retry only after a transient network failure.")
              .waitFor();
            await page.getByRole("textbox", { name: "Message" }).fill("/");
            await page
              .getByRole("listbox", { name: "Session commands" })
              .waitFor();
          } else if (subject.action === "branch-draft") {
            const composer = page.getByRole("textbox", { name: "Message" });
            await composer.fill(
              "Explore the alternative approach.\nKeep the shared context.\nWhat changes would be needed?",
            );
            await composer.press("Tab");
            await page
              .getByRole("button", { name: "Send", exact: true })
              .press("Tab");
            await page
              .getByRole("tooltip")
              .filter({ hasText: "Send in new branch" })
              .waitFor();
          } else if (subject.action === "expand-exec") {
            await page.locator("summary", { hasText: "exec: OK" }).click();
            await page.locator(".exec-result .structured-tree").waitFor();
          } else if (subject.action === "open-session-skills") {
            await page
              .getByRole("heading", { name: convSession.title })
              .waitFor();
            await page
              .getByRole("button", { name: "More actions", exact: true })
              .click();
            await page.getByRole("menuitem", { name: "Details" }).click();
            await page.waitForSelector(".session-skill summary");
            await page.evaluate(() => {
              const disclosure = document.querySelector(".session-skill");
              if (disclosure instanceof HTMLDetailsElement)
                disclosure.open = true;
            });
          } else if (subject.action === "open-sidebar") {
            await page.getByRole("button", { name: "Sessions" }).click();
            await page.getByRole("navigation", { name: "Sessions" }).waitFor();
          } else if (subject.action === "open-task-overflow") {
            await page
              .getByRole("button", { name: "Show all linked tasks (+2)" })
              .click();
            await page.waitForSelector(".linked-task-menu");
          } else if (subject.action === "open-linked-sessions") {
            await page
              .getByRole("button", { name: "Show linked sessions (+2)" })
              .click();
            await page.waitForSelector(".board-linked-sessions");
          } else if (subject.action === "open-board-history") {
            const card = page.getByRole("article", {
              name: "Confirm release dates",
            });
            await card
              .getByRole("button", { name: "2 active workers" })
              .click();
            await card.getByRole("button", { name: "Results (3)" }).click();
            await card.locator(".board-worker-list").waitFor();
            await card.locator(".board-result-list").waitFor();
          } else if (subject.action === "open-board-artifacts") {
            const card = page.getByRole("article", {
              name: "Draft launch notes",
            });
            await card.getByRole("button", { name: /Artifacts \(/ }).click();
            await card.locator(".board-artifact-groups").waitFor();
            await card.getByRole("button", { name: /^Results \(/ }).click();
            await card.locator(".board-result-list").waitFor();
          } else if (subject.action === "open-linked-tasks") {
            await page
              .getByRole("button", { name: /^Linked tasks \(/ })
              .click();
          } else if (subject.action === "open-board-links") {
            const card = page.getByRole("article", {
              name: "Draft launch notes",
            });
            await card.getByRole("button", { name: /Links \(/ }).click();
            await card.locator(".board-link-list").waitFor();
          } else if (subject.action === "open-board-finish") {
            const card = page.getByRole("article", {
              name: "Confirm release dates",
            });
            await card
              .getByRole("button", { name: "Finish", exact: true })
              .click();
            await page.locator(".board-finish-dialog").waitFor();
          }
          // Wait for the app shell to render, then let layout settle (fonts).
          await page.waitForSelector("main", { timeout: 10_000 });
          if (subject.waitSelector)
            await page.waitForSelector(subject.waitSelector, {
              timeout: 10_000,
            });
          await page.waitForTimeout(250);
          const name = `${subject.name}-${palette}-${theme}.png`;
          await page.screenshot({
            path: join(OUT, name),
            fullPage:
              subject.action === "edit-agent" || subject.fullPage === true,
          });
          console.log(`web-shots: wrote ${name}`);
          await context.close();
        }
      }
    }
  } finally {
    await browser.close();
    server.close();
  }
  console.log(
    `web-shots: ${subjects.length * PALETTES.length * 2} images in ${OUT}`,
  );
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
