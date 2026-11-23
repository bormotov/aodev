/**
 * Playwright end-to-end test server.
 *
 * Serves the built WebUI (web/dist) and an in-memory fake implementation of the
 * HTTP API contract in api/openapi.yaml on a single origin (127.0.0.1:18766),
 * so the real UI can be driven in a browser without a real backend.
 *
 * Turn behaviour is scripted from the user message text so e2e specs can assert
 * streaming, reasoning, tool calls, failures and cancellation deterministically:
 *   hello / <text>   -> echo the text back as one assistant reply
 *   /think <text>    -> a reasoning part plus a short reply
 *   /tool <name> <a> -> an assistant tool call plus a tool result
 *   /fail            -> the turn fails with reason "backend_error"
 *   /slow            -> the turn stays running until cancelled
 *
 * This file is test-only tooling. It is not part of the product and speaks only
 * the contract; keep it dependency-free (Node built-ins only).
 */
import { createServer } from "node:http";
import { createReadStream, existsSync, statSync } from "node:fs";
import { extname, join, normalize, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const PORT = Number(process.env.AODEV_E2E_PORT ?? 18766);
const HOST = "127.0.0.1";
const TOKEN = "e2e-secret";
const VERSION = "1.0.0";
const IMPLEMENTATION = "e2e-server";
const CAPABILITIES = ["sessions", "turns", "turn-events-resume", "backends"];

const ROOT = resolve(fileURLToPath(new URL(".", import.meta.url)), "..");
const DIST = join(ROOT, "web", "dist");

const BACKENDS = [
  { id: "conformance", kind: "stub", model: "conformance" },
  { id: "stub", kind: "stub", model: "stub-model" },
];

// ---------------------------------------------------------------------------
// In-memory state.
// ---------------------------------------------------------------------------

let seq = 0;
const nextId = (prefix) => `${prefix}-${++seq}`;
const now = () => new Date().toISOString();

/** sessionId -> Session record (without the computed active_turn_id). */
const sessions = new Map();
/** sessionId -> Message[] in insertion order. */
const messages = new Map();
/** turnId -> Turn record. */
const turns = new Map();

function generation() {
  return {
    backend_id: "conformance",
    model: "conformance",
    finish_reason: "stop",
    usage: { prompt_tokens: 3, completion_tokens: 2 },
    duration_ms: 12,
  };
}

function computeActiveTurn(sessionId) {
  for (const turn of turns.values()) {
    if (turn.session_id === sessionId && turn.status === "running") return turn.id;
  }
  return null;
}

function publicSession(sessionId) {
  const s = sessions.get(sessionId);
  if (!s) return null;
  return {
    id: s.id,
    agent: s.agent,
    title: s.title,
    active_turn_id: computeActiveTurn(sessionId),
    created_at: s.created_at,
    updated_at: s.updated_at,
    message_count: (messages.get(sessionId) ?? []).length,
  };
}

// ---------------------------------------------------------------------------
// HTTP helpers.
// ---------------------------------------------------------------------------

function sendJson(res, status, body, headers = {}) {
  const payload = JSON.stringify(body);
  res.writeHead(status, {
    "content-type": "application/json; charset=utf-8",
    "content-length": Buffer.byteLength(payload),
    ...headers,
  });
  res.end(payload);
}

function problem(res, status, code, title, detail) {
  sendJson(
    res,
    status,
    {
      type: "about:blank",
      title,
      status,
      code,
      ...(detail ? { detail } : {}),
    },
    { "content-type": "application/problem+json; charset=utf-8" },
  );
}

function readBody(req) {
  return new Promise((resolveBody, reject) => {
    let data = "";
    req.on("data", (chunk) => {
      data += chunk;
    });
    req.on("end", () => resolveBody(data));
    req.on("error", reject);
  });
}

async function readJson(req) {
  const raw = await readBody(req);
  if (!raw) return {};
  try {
    return JSON.parse(raw);
  } catch {
    return {};
  }
}

function unauthorized(res) {
  problem(res, 401, "unauthorized", "Unauthorized", "Provide a valid bearer token.");
}

// ---------------------------------------------------------------------------
// Scripted turn planning.
// ---------------------------------------------------------------------------

/**
 * Turn a user message into the scripted behaviour: the messages to persist and
 * the SSE events to stream. Fast turns end with a terminal event; "slow" turns
 * return no events and are held open until cancelled.
 */
function planTurn(text, userMessageId) {
  const t = (text ?? "").trim();
  const userMessage = {
    id: userMessageId,
    role: "user",
    content: [{ type: "text", text }],
    created_at: now(),
  };
  const events = [];
  const extraMessages = [];
  let n = 0;
  const push = (event) => events.push({ id: ++n, event });

  // /fail -> terminal failure, no assistant reply.
  if (t === "/fail") {
    return {
      userMessage,
      extraMessages,
      events: [],
      fail: true,
      hold: false,
    };
  }

  // /slow -> hold the turn open (no events) until cancelled.
  if (t === "/slow") {
    return { userMessage, extraMessages, events: [], fail: false, hold: true };
  }

  const assistantId = nextId("m");

  // /tool <name> [args...] -> assistant tool call plus tool result.
  if (t.startsWith("/tool")) {
    const [, name = "tool", ...rest] = t.split(/\s+/);
    const args = rest.join(" ");
    const callId = nextId("c");
    const assistant = {
      id: assistantId,
      role: "assistant",
      content: [{ type: "text", text: `Calling ${name}` }],
      created_at: now(),
      tool_calls: [{ id: callId, name, arguments: args ? { input: args } : {} }],
      generation: generation(),
    };
    const toolMessage = {
      id: nextId("m"),
      role: "tool",
      content: [{ type: "text", text: args }],
      created_at: now(),
      tool_call_id: callId,
    };
    push({ type: "model.responded", step: 1, message: assistant });
    push({ type: "tool.called", tool_call: { id: callId, name, arguments: args ? { input: args } : {} } });
    push({ type: "tool.returned", tool_call_id: callId, tool_result: args });
    extraMessages.push(assistant, toolMessage);
    return { userMessage, extraMessages, events, fail: false, hold: false };
  }

  // /think <reasoning...> -> a reasoning part plus a short reply.
  if (t.startsWith("/think")) {
    const reasoning = t.slice("/think".length).trim();
    const assistant = {
      id: assistantId,
      role: "assistant",
      content: [
        { type: "reasoning", text: reasoning },
        { type: "text", text: "Understood." },
      ],
      created_at: now(),
      generation: generation(),
    };
    push({ type: "model.delta", step: 1, part: "reasoning", text: reasoning });
    push({ type: "model.delta", step: 1, part: "text", text: "Understood." });
    push({ type: "model.responded", step: 1, message: assistant });
    extraMessages.push(assistant);
    return { userMessage, extraMessages, events, fail: false, hold: false };
  }

  // Default: echo the text as a single assistant reply.
  const reply = text ?? "";
  const assistant = {
    id: assistantId,
    role: "assistant",
    content: [{ type: "text", text: reply }],
    created_at: now(),
    generation: generation(),
  };
  push({ type: "model.delta", step: 1, part: "text", text: reply });
  push({ type: "model.responded", step: 1, message: assistant });
  extraMessages.push(assistant);
  return { userMessage, extraMessages, events, fail: false, hold: false };
}

// ---------------------------------------------------------------------------
// SSE turn-event streaming.
// ---------------------------------------------------------------------------

function sseHeaders(res) {
  res.writeHead(200, {
    "content-type": "text/event-stream; charset=utf-8",
    "cache-control": "no-cache, no-transform",
    connection: "keep-alive",
    "x-accel-buffering": "no",
  });
}

function writeFrame(res, frame) {
  res.write(`id: ${frame.id}\n`);
  res.write(`event: ${frame.event.type}\n`);
  res.write(`data: ${JSON.stringify(frame.event)}\n\n`);
}

function streamTurnEvents(req, res, turn) {
  sseHeaders(res);

  const lastId = Number(req.headers["last-event-id"] ?? "0") || 0;
  const start = turn.events.findIndex((f) => f.id > lastId);
  const pending = start < 0 ? [] : turn.events.slice(start);

  for (const frame of pending) writeFrame(res, frame);

  const sawTerminal = pending.some((f) => f.event.type.startsWith("turn."));
  if (sawTerminal) {
    // Replaying an already-finished turn: the terminal was sent, close.
    res.end();
    return;
  }

  if (!turn.hold) {
    // Fast turn: synthesise the planned terminal now.
    const status = turn.fail ? "failed" : "finished";
    turn.status = status;
    turn.finished_at = now();
    if (turn.fail) {
      turn.reason = "backend_error";
      turn.detail = "The backend reported an error.";
    }
    const terminal = {
      id: turn._nextEventId++,
      event: { type: `turn.${status}`, turn: turnView(turn) },
    };
    turn.events.push(terminal);
    writeFrame(res, terminal);
    res.end();
    return;
  }

  // Slow turn: hold the connection open with heartbeats until cancelled.
  turn.clients.add(res);
  const heartbeat = setInterval(() => {
    res.write(": heartbeat\n\n");
  }, 10_000);
  const cleanup = () => {
    clearInterval(heartbeat);
    turn.clients.delete(res);
  };
  res.on("close", cleanup);
}

// ---------------------------------------------------------------------------
// API routing.
// ---------------------------------------------------------------------------

async function handleApi(req, res, url) {
  const path = url.pathname.replace(/\/+$/, "") || "/";
  const method = req.method ?? "GET";
  const segments = path.split("/").filter(Boolean); // ["v1", ...]

  if (segments[0] !== "v1") {
    problem(res, 404, "not_found", "Not Found");
    return;
  }

  // /v1/info is public (it is also the readiness probe).
  if (path === "/v1/info" && method === "GET") {
    sendJson(res, 200, {
      version: VERSION,
      implementation: IMPLEMENTATION,
      capabilities: CAPABILITIES,
    });
    return;
  }

  // Test-only: wipe the in-memory database so specs start from a clean slate.
  if (path === "/v1/_test/reset" && method === "POST") {
    sessions.clear();
    messages.clear();
    turns.clear();
    res.writeHead(204);
    return res.end();
  }

  const auth = req.headers.authorization ?? "";
  if (auth !== `Bearer ${TOKEN}`) {
    unauthorized(res);
    return;
  }

  // ---- backends ----
  if (path === "/v1/backends" && method === "GET") {
    sendJson(res, 200, { backends: BACKENDS });
    return;
  }
  let m = path.match(/^\/v1\/backends\/([^/]+)$/);
  if (m && method === "GET") {
    const backend = BACKENDS.find((b) => b.id === m[1]);
    if (!backend) return problem(res, 404, "backend_not_found", "Backend not found");
    return sendJson(res, 200, backend);
  }
  m = path.match(/^\/v1\/backends\/([^/]+)\/check$/);
  if (m && method === "POST") {
    const backend = BACKENDS.find((b) => b.id === m[1]);
    if (!backend) return problem(res, 404, "backend_not_found", "Backend not found");
    return sendJson(res, 200, { ok: true, detail: "Ready" });
  }

  // ---- sessions ----
  if (path === "/v1/sessions" && method === "GET") {
    const items = [...sessions.keys()]
      .map(publicSession)
      .sort((a, b) => (a.updated_at < b.updated_at ? 1 : -1));
    return sendJson(res, 200, { items, next_cursor: null });
  }
  if (path === "/v1/sessions" && method === "POST") {
    const body = await readJson(req);
    const id = nextId("s");
    const ts = now();
    sessions.set(id, {
      id,
      agent: {
        system_prompt: body.system_prompt ?? "",
        backend_id: body.backend_id ?? BACKENDS[0].id,
        max_steps: body.max_steps ?? 100,
      },
      title: "",
      created_at: ts,
      updated_at: ts,
    });
    messages.set(id, []);
    return sendJson(res, 201, publicSession(id), {
      Location: `/v1/sessions/${id}`,
    });
  }
  m = path.match(/^\/v1\/sessions\/([^/]+)$/);
  if (m) {
    const sessionId = m[1];
    if (!sessions.has(sessionId))
      return problem(res, 404, "session_not_found", "Session not found");
    if (method === "GET") return sendJson(res, 200, publicSession(sessionId));
    if (method === "PATCH") {
      const body = await readJson(req);
      const s = sessions.get(sessionId);
      if (body.title !== undefined) s.title = body.title ?? "";
      s.updated_at = now();
      return sendJson(res, 200, publicSession(sessionId));
    }
    if (method === "DELETE") {
      if (computeActiveTurn(sessionId))
        return problem(res, 409, "session_busy", "Session busy", "A turn is running.");
      sessions.delete(sessionId);
      messages.delete(sessionId);
      for (const [tid, t] of turns) if (t.session_id === sessionId) turns.delete(tid);
      res.writeHead(204);
      return res.end();
    }
  }

  // ---- messages ----
  m = path.match(/^\/v1\/sessions\/([^/]+)\/messages$/);
  if (m && method === "GET") {
    const sessionId = m[1];
    if (!sessions.has(sessionId))
      return problem(res, 404, "session_not_found", "Session not found");
    return sendJson(res, 200, { items: messages.get(sessionId) ?? [], next_cursor: null });
  }

  // ---- turns ----
  m = path.match(/^\/v1\/sessions\/([^/]+)\/turns$/);
  if (m && method === "POST") {
    const sessionId = m[1];
    const session = sessions.get(sessionId);
    if (!session) return problem(res, 404, "session_not_found", "Session not found");
    if (computeActiveTurn(sessionId))
      return problem(res, 409, "session_busy", "Session busy", "A turn is already running.");
    const body = await readJson(req);
    const text =
      body.text ??
      (Array.isArray(body.content)
        ? body.content.map((p) => (p && p.text) || "").join("")
        : "");
    const userMessageId = nextId("m");
    const plan = planTurn(text, userMessageId);
    const turnId = nextId("t");
    const started = now();

    messages.get(sessionId).push(plan.userMessage, ...plan.extraMessages);
    sessions.get(sessionId).updated_at = started;

    const turn = {
      id: turnId,
      session_id: sessionId,
      status: "running",
      started_at: started,
      finished_at: null,
      reason: null,
      detail: null,
      user_message_id: userMessageId,
      overrides: body.overrides,
      events: plan.events,
      hold: plan.hold,
      fail: plan.fail,
      clients: new Set(),
      _nextEventId: plan.events.length + 1,
    };
    turns.set(turnId, turn);
    return sendJson(
      res,
      202,
      {
        id: turnId,
        session_id: sessionId,
        status: "running",
        started_at: started,
        user_message_id: userMessageId,
        overrides: body.overrides,
      },
      { Location: `/v1/sessions/${sessionId}/turns/${turnId}` },
    );
  }

  m = path.match(/^\/v1\/sessions\/([^/]+)\/turns\/([^/]+)$/);
  if (m && method === "GET") {
    const turn = turns.get(m[2]);
    if (!turn || turn.session_id !== m[1])
      return problem(res, 404, "turn_not_found", "Turn not found");
    return sendJson(res, 200, turnView(turn));
  }

  m = path.match(/^\/v1\/sessions\/([^/]+)\/turns\/([^/]+)\/events$/);
  if (m && method === "GET") {
    const turn = turns.get(m[2]);
    if (!turn || turn.session_id !== m[1])
      return problem(res, 404, "turn_not_found", "Turn not found");
    return streamTurnEvents(req, res, turn);
  }

  m = path.match(/^\/v1\/sessions\/([^/]+)\/turns\/([^/]+)\/cancel$/);
  if (m && method === "POST") {
    const turn = turns.get(m[2]);
    if (!turn || turn.session_id !== m[1])
      return problem(res, 404, "turn_not_found", "Turn not found");
    if (turn.status === "running") {
      turn.status = "cancelled";
      turn.finished_at = now();
      const frame = {
        id: turn._nextEventId++,
        event: { type: "turn.cancelled", turn: turnView(turn) },
      };
      turn.events.push(frame);
      for (const client of turn.clients) {
        writeFrame(client, frame);
        client.end();
      }
      turn.clients.clear();
    }
    return sendJson(res, 200, turnView(turn));
  }

  problem(res, 404, "not_found", "Not Found");
}

function turnView(turn) {
  return {
    id: turn.id,
    session_id: turn.session_id,
    status: turn.status,
    started_at: turn.started_at,
    finished_at: turn.finished_at,
    reason: turn.reason,
    detail: turn.detail,
    user_message_id: turn.user_message_id,
    overrides: turn.overrides,
  };
}

// ---------------------------------------------------------------------------
// Static WebUI serving (web/dist).
// ---------------------------------------------------------------------------

const MIME = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".mjs": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".ico": "image/x-icon",
  ".woff": "font/woff",
  ".woff2": "font/woff2",
  ".map": "application/json; charset=utf-8",
};

function serveStatic(req, res, url) {
  const rel = decodeURIComponent(url.pathname);
  let filePath = join(DIST, normalize(rel).replace(/^(\.\.[/\\])+/, ""));
  if (!filePath.startsWith(DIST)) {
    problem(res, 404, "not_found", "Not Found");
    return;
  }
  if (rel === "/" || !existsSync(filePath) || statSync(filePath).isDirectory()) {
    filePath = join(DIST, "index.html");
  }
  if (!existsSync(filePath)) {
    res.writeHead(404, { "content-type": "text/plain" });
    res.end("Not found");
    return;
  }
  res.writeHead(200, {
    "content-type": MIME[extname(filePath)] ?? "application/octet-stream",
    "cache-control": "no-cache",
  });
  createReadStream(filePath).pipe(res);
}

// ---------------------------------------------------------------------------
// Server entry point.
// ---------------------------------------------------------------------------

const server = createServer(async (req, res) => {
  const url = new URL(req.url ?? "/", `http://${HOST}:${PORT}`);
  try {
    if (url.pathname.startsWith("/v1/")) {
      await handleApi(req, res, url);
    } else {
      serveStatic(req, res, url);
    }
  } catch (err) {
    // Never let a request crash the shared test server.
    if (!res.headersSent) {
      problem(res, 500, "internal_error", "Internal error", String(err));
    } else {
      res.end();
    }
  }
});

server.listen(PORT, HOST, () => {
  // eslint-disable-next-line no-console
  console.error(`e2e-server listening on http://${HOST}:${PORT}`);
});

for (const signal of ["SIGINT", "SIGTERM"]) {
  process.on(signal, () => {
    server.close(() => process.exit(0));
  });
}
