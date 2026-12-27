// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  cleanup,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { text as ui } from "../../strings";
import { Chat } from "../chat/Chat";
import type { ConnectionInfo } from "../connection/Connection";
import { Sessions } from "../sessions/Sessions";
import type { ChangePlan } from "./queries";

const baseConnection: ConnectionInfo = {
  baseUrl: "http://localhost/v1",
  token: "test-reviewer",
  implementation: "test",
  version: "1.0.0",
  capabilities: ["sessions", "change-plans", "change-plan-review"],
};

function plan(id: string, overrides: Partial<ChangePlan> = {}): ChangePlan {
  return {
    id,
    session_id: "s1",
    turn_id: "turn",
    proposer_id: "agent",
    created_at: "2026-12-04T00:00:00Z",
    validation_state: "validated",
    status: "pending_review",
    ...overrides,
  };
}

function page(items: ChangePlan[], cursor: string | null = null) {
  return Response.json({ items, next_cursor: cursor });
}

function deferredResponse() {
  let resolve!: (response: Response) => void;
  const promise = new Promise<Response>((done) => {
    resolve = done;
  });
  return { promise, resolve };
}

const onUnauthorized = vi.fn();

function sessionRecord(id: string) {
  return {
    id,
    title: id === "s1" ? "Project chat" : "Other chat",
    agent_id: "agent",
    participants: [{ id: "agent", kind: "agent", label: "Planner" }],
    message_count: 0,
    updated_at: "2026-12-04T00:00:00Z",
  };
}

function defaultResponse(url: URL) {
  if (url.pathname.endsWith("/messages")) return page([]);
  if (url.pathname.endsWith("/backends"))
    return Response.json({ backends: [] });
  if (/\/sessions\/[^/]+$/.test(url.pathname)) {
    return Response.json(sessionRecord(url.pathname.split("/").at(-1) ?? ""));
  }
  if (url.pathname === "/v1/sessions") {
    return Response.json({
      items: [sessionRecord("s1"), sessionRecord("s2")],
      next_cursor: null,
    });
  }
  throw new Error(`Unexpected request: ${url.pathname}`);
}

function mockFetch(
  respond: (url: URL, request: Request) => Response | Promise<Response>,
) {
  const fetcher = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(input, init);
    return Promise.resolve(respond(new URL(request.url), request));
  });
  vi.stubGlobal("fetch", fetcher);
  return fetcher;
}

function openStream(signal: AbortSignal) {
  let controller!: ReadableStreamDefaultController<Uint8Array>;
  let closed = false;
  const body = new ReadableStream<Uint8Array>({
    start: (value) => {
      controller = value;
    },
  });
  const close = () => {
    if (!closed) controller.close();
    closed = true;
  };
  signal.addEventListener("abort", close, { once: true });
  return {
    close,
    response: new Response(body, {
      headers: { "content-type": "text/event-stream" },
    }),
    send(id: string, plan: ChangePlan) {
      const suffix =
        plan.status === "pending_review" ? "submitted" : plan.status;
      const type = `change_plan.${suffix}`;
      const data = JSON.stringify({
        type,
        plan_id: plan.id,
        session_id: plan.session_id,
        turn_id: plan.turn_id,
        status: plan.status,
      });
      controller.enqueue(
        new TextEncoder().encode(
          `id: ${id}\nevent: ${type}\ndata: ${data}\n\n`,
        ),
      );
    },
  };
}

function renderChat(
  connection = baseConnection,
  sessionId = "s1",
  onSelect?: (id: string) => void,
) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  const tree = (value: ConnectionInfo, id: string) => (
    <QueryClientProvider client={client}>
      {onSelect && (
        <nav aria-label="Sessions">
          <Sessions
            connection={value}
            selected={id}
            onSelect={onSelect}
            onUnauthorized={onUnauthorized}
          />
        </nav>
      )}
      <Chat connection={value} sessionId={id} onUnauthorized={onUnauthorized} />
    </QueryClientProvider>
  );
  const view = render(tree(connection, sessionId));
  return {
    ...view,
    client,
    switchChat: (value: ConnectionInfo, id = sessionId) =>
      view.rerender(tree(value, id)),
  };
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

it("keeps chat and session navigation usable without plan requests on a legacy server", async () => {
  const fetcher = mockFetch(defaultResponse);
  renderChat(
    { ...baseConnection, capabilities: ["sessions", "change-plans"] },
    "s1",
    vi.fn(),
  );
  await screen.findByRole("link", { name: /Project chat/ });
  await waitFor(() =>
    expect(screen.getByRole("textbox", { name: "Message" })).toBeEnabled(),
  );
  expect(screen.queryByRole("region", { name: "Change plans" })).toBeNull();
  const paths = fetcher.mock.calls.map(([request]) =>
    request instanceof Request
      ? new URL(request.url).pathname
      : String(request),
  );
  expect(
    paths.every(
      (path) => !path.includes("change-plans") && !path.endsWith("/events"),
    ),
  ).toBe(true);
});

it("pages history on request, deduplicates pending plans, and isolates the reviewer's detail cache", async () => {
  const current = plan("current");
  const previous = plan("older", {
    status: "declined",
    created_at: "2026-12-03T00:00:00Z",
  });
  mockFetch((url, request) => {
    const owned =
      request.headers.get("Authorization") === "Bearer test-reviewer";
    if (url.pathname.endsWith("/events"))
      return openStream(request.signal).response;
    if (url.pathname === "/v1/change-plans")
      return page(owned ? [current] : []);
    if (url.pathname === "/v1/sessions/s1/change-plans") {
      expect(url.searchParams.get("status")).toBe("all");
      if (!owned) return page([]);
      return url.searchParams.has("cursor")
        ? page([previous])
        : page([current], "next");
    }
    if (url.pathname === "/v1/change-plans/current") {
      return owned
        ? Response.json({ ...current, summary: "A plan" })
        : new Response(null, { status: 404 });
    }
    if (url.pathname === "/v1/change-plans/older") {
      return Response.json({ ...previous, summary: "An older plan" });
    }
    return defaultResponse(url);
  });
  const view = renderChat();
  const region = await screen.findByRole("region", { name: "Change plans" });
  expect(within(region).getAllByRole("listitem")).toHaveLength(1);
  (
    await within(region).findByRole("button", { name: "Load older plans" })
  ).click();
  expect(
    await within(region).findByText("Proposed by Planner · Declined"),
  ).toBeVisible();
  expect(within(region).getAllByRole("listitem")).toHaveLength(2);

  view.switchChat({ ...baseConnection, token: "another-reviewer" });
  expect(screen.queryByRole("region", { name: "Change plans" })).toBeNull();
  expect(screen.getByRole("textbox", { name: "Message" })).toBeEnabled();
});

it("reads history after subscribing and recovers the gap on a reconnect without a cursor", async () => {
  const connection = deferredResponse();
  let current: ChangePlan[] = [];
  let firstStream: ReturnType<typeof openStream> | undefined;
  let historyReads = 0;
  const cursors: (string | null)[] = [];
  mockFetch((url, request) => {
    if (url.pathname.endsWith("/events")) {
      expect(request.headers.get("Authorization")).toBe("Bearer test-reviewer");
      cursors.push(request.headers.get("Last-Event-ID"));
      const stream = openStream(request.signal);
      if (cursors.length === 1) {
        firstStream = stream;
        return connection.promise;
      }
      return stream.response;
    }
    if (url.pathname === "/v1/change-plans") return page(current);
    if (url.pathname === "/v1/sessions/s1/change-plans") {
      historyReads += 1;
      return page(current);
    }
    if (url.pathname === "/v1/change-plans/one") {
      return Response.json({ ...current[0], summary: "New plan" });
    }
    return defaultResponse(url);
  });
  renderChat();
  await waitFor(() => expect(firstStream).toBeDefined());
  expect(historyReads).toBe(0);
  current = [plan("one")];
  const stream = firstStream;
  if (!stream) throw new Error("Missing stream");
  await act(async () => connection.resolve(stream.response));
  await screen.findByText("Proposed by Planner · Awaiting review");
  current = [plan("one", { status: "applied" })];
  stream.close();
  await screen.findByText("Proposed by Planner · Applied");
  expect(cursors).toEqual([null, null]);
});

it("resumes by event ID, reopens expired streams, and aborts on session switch", async () => {
  const streams: {
    request: Request;
    stream?: ReturnType<typeof openStream>;
  }[] = [];
  const current = plan("one");
  let history: ChangePlan[] = [];
  let historyReads = 0;
  mockFetch((url, request) => {
    if (url.pathname.endsWith("/events")) {
      if (streams.length === 1) {
        streams.push({ request });
        history = [{ ...current, status: "declined" }];
        return new Response(null, { status: 410 });
      }
      const stream = openStream(request.signal);
      streams.push({ request, stream });
      return stream.response;
    }
    if (url.pathname === "/v1/change-plans") {
      return page(history.filter((item) => item.status === "pending_review"));
    }
    if (url.pathname === "/v1/sessions/s1/change-plans") {
      historyReads += 1;
      return page(history);
    }
    if (url.pathname === "/v1/sessions/s2/change-plans") return page([]);
    if (url.pathname === "/v1/change-plans/one") {
      return Response.json({ ...history[0], summary: "New plan" });
    }
    return defaultResponse(url);
  });
  const view = renderChat();
  await waitFor(() => expect(historyReads).toBeGreaterThan(0));
  const initial = streams[0].stream;
  if (!initial) throw new Error("Missing stream");
  history = [current];
  await act(async () => initial.send("event-1", current));
  await screen.findByText("Proposed by Planner · Awaiting review");
  await waitFor(() => expect(view.client.isFetching()).toBe(0));
  const readsAfterEvent = historyReads;
  await act(async () => initial.send("event-1", current));
  expect(historyReads).toBe(readsAfterEvent);

  initial.close();
  await screen.findByText("Proposed by Planner · Declined");
  expect(
    streams
      .slice(0, 3)
      .map(({ request }) => request.headers.get("Last-Event-ID")),
  ).toEqual([null, "event-1", null]);
  view.switchChat(baseConnection, "s2");
  await waitFor(() => expect(streams).toHaveLength(4));
  expect(streams[2].request.signal.aborted).toBe(true);
  expect(new URL(streams[3].request.url).pathname).toBe(
    "/v1/sessions/s2/events",
  );
  expect(streams[3].request.headers.get("Last-Event-ID")).toBeNull();
  expect(screen.queryByText("Proposed by Planner · Declined")).toBeNull();
});

it("discards an older detail response that finishes after a terminal event", async () => {
  const old = deferredResponse();
  const pending = plan("one");
  let current = pending;
  let stream: ReturnType<typeof openStream> | undefined;
  let firstDetailSignal: AbortSignal | undefined;
  mockFetch((url, request) => {
    if (url.pathname.endsWith("/events")) {
      stream = openStream(request.signal);
      return stream.response;
    }
    if (url.pathname === "/v1/change-plans") {
      return page(current.status === "pending_review" ? [current] : []);
    }
    if (url.pathname === "/v1/sessions/s1/change-plans") return page([current]);
    if (url.pathname === "/v1/change-plans/one") {
      if (!firstDetailSignal) {
        firstDetailSignal = request.signal;
        return old.promise;
      }
      return Response.json({ ...current, summary: "Fresh detail" });
    }
    return defaultResponse(url);
  });
  renderChat();
  await waitFor(() => expect(firstDetailSignal).toBeDefined());
  current = { ...pending, status: "applied" };
  await act(async () => stream?.send("event-1", current));
  await screen.findByText("Proposed by Planner · Applied");
  expect(firstDetailSignal?.aborted).toBe(true);
  await act(async () =>
    old.resolve(Response.json({ ...pending, summary: "Old detail" })),
  );
  expect(screen.getByText("Proposed by Planner · Applied")).toBeVisible();
  expect(
    screen.queryByText("Proposed by Planner · Awaiting review"),
  ).toBeNull();
});

it("updates both indicators from every pending page and refreshes background sessions on focus", async () => {
  const active = plan("active");
  const olderPending = plan("older", { created_at: "2026-12-01T00:00:00Z" });
  const background = plan("background", { session_id: "s2" });
  const records = new Map(
    [active, olderPending].map((item) => [item.id, item]),
  );
  let stream: ReturnType<typeof openStream> | undefined;
  let pendingReads = 0;
  mockFetch((url, request) => {
    if (url.pathname.endsWith("/events")) {
      stream = openStream(request.signal);
      return stream.response;
    }
    if (url.pathname === "/v1/change-plans") {
      pendingReads += 1;
      // The first page belongs to a session outside the loaded sidebar.
      return url.searchParams.has("cursor")
        ? page(
            [...records.values()].filter(
              (item) => item.status === "pending_review",
            ),
          )
        : page([plan("unlisted", { session_id: "s3" })], "next");
    }
    if (url.pathname === "/v1/sessions/s1/change-plans")
      return page([records.get("active") ?? active]);
    const detail = records.get(url.pathname.split("/").at(-1) ?? "");
    if (detail && url.pathname.startsWith("/v1/change-plans/")) {
      return Response.json({ ...detail, summary: "Plan details" });
    }
    return defaultResponse(url);
  });
  const view = renderChat(baseConnection, "s1", vi.fn());
  const sidebar = within(screen.getByRole("navigation", { name: "Sessions" }));
  const row = await sidebar.findByRole("link", {
    name: /Project chat.*Plan awaiting review/,
  });
  expect(within(row).getByText("Plan pending")).toBeVisible();
  const indicator = await screen.findByRole("button", {
    name: "Plan awaiting review",
  });
  indicator.click();
  expect(screen.getByRole("region", { name: "Change plans" })).toHaveFocus();
  await waitFor(() => expect(view.client.isFetching()).toBe(0));
  const readsBeforeDecision = pendingReads;
  const applied: ChangePlan = { ...active, status: "applied" };
  records.set(applied.id, applied);
  await act(async () => stream?.send("one", applied));
  await waitFor(() =>
    expect(pendingReads).toBeGreaterThan(readsBeforeDecision + 1),
  );
  await screen.findByText("Proposed by Planner · Applied");
  expect(indicator).toBeVisible();
  expect(row).toHaveAccessibleName(/Plan awaiting review/);

  const declined: ChangePlan = { ...olderPending, status: "declined" };
  records.set(declined.id, declined);
  await act(async () => stream?.send("two", declined));
  await waitFor(() => expect(indicator).not.toBeInTheDocument());
  expect(row).not.toHaveAccessibleName(/Plan awaiting review/);
  expect(
    await screen.findByText("Proposed by Planner · Declined"),
  ).toBeVisible();

  records.set(background.id, background);
  expect(
    sidebar.getByRole("link", { name: /Other chat/ }),
  ).not.toHaveAccessibleName(/Plan awaiting review/);
  await act(async () => window.dispatchEvent(new Event("focus")));
  expect(
    await sidebar.findByRole("link", {
      name: /Other chat.*Plan awaiting review/,
    }),
  ).toBeVisible();
});

it("keeps normal session navigation and chat usable when plan reads fail", async () => {
  const onSelect = vi.fn();
  let plansFail = true;
  mockFetch((url, request) => {
    if (url.pathname.endsWith("/events"))
      return openStream(request.signal).response;
    if (url.pathname.endsWith("/change-plans")) {
      if (plansFail) return new Response(null, { status: 500 });
      return page([]);
    }
    return defaultResponse(url);
  });
  renderChat(baseConnection, "s1", onSelect);
  const sidebar = within(screen.getByRole("navigation", { name: "Sessions" }));
  expect(await sidebar.findByRole("alert")).toHaveTextContent(
    "Could not check for plans awaiting review.",
  );
  expect(
    await sidebar.findByText(ui.pendingChangePlansErrorStatus),
  ).toBeVisible();
  expect(await screen.findByText("Could not load change plans.")).toBeVisible();
  sidebar.getByRole("link", { name: /Other chat/ }).click();
  expect(onSelect).toHaveBeenCalledWith("s2");
  expect(screen.getByRole("textbox", { name: "Message" })).toBeEnabled();

  // A successful retry recovers the pending-plans read and removes its dot,
  // leaving the rest of the sidebar usable.
  plansFail = false;
  await userEvent
    .setup()
    .click(sidebar.getByRole("button", { name: /^Retry$/ }));
  await waitFor(() =>
    expect(screen.queryByText(ui.pendingChangePlansErrorStatus)).toBeNull(),
  );
  expect(sidebar.queryByRole("alert")).toBeNull();
  sidebar.getByRole("link", { name: /Other chat/ }).click();
  expect(onSelect).toHaveBeenLastCalledWith("s2");
});

it("renders related proposal items and advisory conflict checks as inert content", async () => {
  const proposal = plan("review");
  const markup = '<button onclick="alert(1)">Apply now</button>';
  mockFetch((url, request) => {
    if (url.pathname.endsWith("/events"))
      return openStream(request.signal).response;
    if (url.pathname.endsWith("/change-plans")) return page([proposal]);
    if (url.pathname.endsWith("/change-plans/review")) {
      return Response.json({
        ...proposal,
        summary: "Preview",
        proposed_items: [
          {
            key: "room",
            kind: "workspace",
            name: "Studio",
            directory: "work/studio",
          },
          {
            key: "drafts",
            kind: "project",
            name: "Drafts",
            workspace: { kind: "item", key: "room" },
            directory: null,
          },
          {
            key: "helper",
            kind: "agent",
            name: "Helper",
            workspace: { kind: "existing", id: "workspace-123" },
            backend_id: "stub",
            model: null,
            system_prompt: markup,
            skills: [
              { kind: "item", key: "guide" },
              { kind: "existing", id: "existing-guide" },
              { kind: "qualified", path: "/!/writing" },
            ],
          },
          {
            key: "guide",
            kind: "skill",
            name: "Guide",
            description: "Write clearly",
            body: markup,
          },
        ],
        conflict_preview: [
          { key: "room", state: "conflict", reason: "directory_exists" },
          {
            key: "drafts",
            state: "skipped_dependency",
            missing_dependencies: ["room"],
          },
          { key: "helper", state: "unavailable" },
          { key: "guide", state: "no_conflict_detected" },
        ],
      });
    }
    return defaultResponse(url);
  });
  renderChat();
  const card = await screen.findByRole("region", {
    name: "Proposed by Planner · Awaiting review",
  });
  await within(card).findByRole("heading", { name: "Workspace · Studio" });
  for (const title of ["Project · Drafts", "Agent · Helper", "Skill · Guide"]) {
    expect(within(card).getByRole("heading", { name: title })).toBeVisible();
  }
  for (const text of [
    "work/studio",
    "Backend default",
    "stub",
    "Existing resource · workspace-123",
    "Existing resource · existing-guide",
    "Qualified Skill · /!/writing",
    "Conflict check unavailable",
    "The target directory already exists.",
    "Depends on",
    "Write clearly",
  ]) {
    expect(within(card).getByText(text)).toBeVisible();
  }
  expect(within(card).getAllByText("Expected to skip")).toHaveLength(2);
  within(card).getByRole("button", { name: "New · Guide" }).click();
  expect(
    within(card).getByRole("heading", { name: "Skill · Guide" }),
  ).toHaveFocus();
  for (const label of ["System prompt", "Skill instructions"]) {
    const disclosure = within(card).getByText(label);
    expect(disclosure.closest("details")).not.toHaveAttribute("open");
    disclosure.click();
  }
  expect(within(card).getAllByText(markup)).toHaveLength(2);
  expect(within(card).queryByRole("button", { name: "Apply now" })).toBeNull();
});

it("sends one bodyless Apply and displays mixed results on the card", async () => {
  const reply = deferredResponse();
  const proposal = plan("decision");
  let current: ChangePlan["status"] = proposal.status;
  const requests: Request[] = [];
  const appliedItems = [
    {
      key: "one",
      kind: "skill",
      state: "created",
      resource_id: "skill-created",
    },
    {
      key: "two",
      kind: "workspace",
      state: "conflict",
      reason: "directory_exists",
    },
    {
      key: "three",
      kind: "project",
      state: "skipped_dependency",
      missing_dependencies: ["two"],
    },
    {
      key: "four",
      kind: "workspace",
      state: "failed",
      reason: "workspace_registration_conflict",
      residual_directory: "new/team",
    },
  ];
  const description = {
    summary: "Review proposal",
    proposed_items: [
      {
        key: "one",
        kind: "skill",
        name: "Guide",
        description: "",
        body: "Guide contents",
      },
      {
        key: "two",
        kind: "workspace",
        name: "Workspace B",
        directory: "existing",
      },
      {
        key: "three",
        kind: "project",
        name: "Project C",
        workspace: { kind: "item", key: "two" },
        directory: null,
      },
      {
        key: "four",
        kind: "workspace",
        name: "Workspace D",
        directory: "new/team",
      },
    ],
  };
  mockFetch((url, request) => {
    if (url.pathname.endsWith("/events"))
      return openStream(request.signal).response;
    if (url.pathname === "/v1/change-plans")
      return page(current === "pending_review" ? [proposal] : []);
    if (url.pathname.endsWith("/change-plans"))
      return page([{ ...proposal, status: current }]);
    if (request.method === "POST") {
      requests.push(request);
      return reply.promise;
    }
    if (url.pathname.endsWith("/decision"))
      return Response.json({ ...proposal, ...description, status: current });
    return defaultResponse(url);
  });
  renderChat();
  const apply = await screen.findByRole("button", { name: "Apply" });
  const decline = screen.getByRole("button", { name: "Decline" });
  expect(decline.closest(".action-opt-out")).toBeTruthy();
  expect(requests).toHaveLength(0);
  await act(async () => {
    apply.click();
    apply.click();
    decline.click();
  });
  expect(requests).toHaveLength(1);
  expect(requests[0].url).toMatch(/\/decision\/apply$/);
  expect(requests[0].body).toBeNull();
  expect(apply).toBeDisabled();
  expect(decline).toBeDisabled();
  current = "applied";
  await act(async () =>
    reply.resolve(
      Response.json({
        ...proposal,
        ...description,
        status: current,
        items: appliedItems,
      }),
    ),
  );
  const card = await screen.findByRole("region", {
    name: "Proposed by Planner · Applied",
  });
  for (const label of [
    "Applied with some items skipped or failed.",
    "Created",
    "Skipped: conflict",
    "Skipped: dependency",
    "Failed",
    "skill-created",
    "Directory left on disk ·",
  ]) {
    expect(within(card).getByText(label)).toBeVisible();
  }
  expect(within(card).getAllByText("new/team")).toHaveLength(2);
  expect(within(card).queryByRole("button", { name: "Apply" })).toBeNull();
});

it("requires a fresh read after a lost response and resumes only on explicit activation", async () => {
  const proposal = plan("recover");
  let status: ChangePlan["status"] = proposal.status;
  let failRead = false;
  let attempts = 0;
  const requests: Request[] = [];
  const detail = () =>
    Response.json({
      ...proposal,
      status,
      summary: "Review proposal",
      approver_id: status === "pending_review" ? undefined : "reviewer",
      items:
        status === "applied"
          ? [
              {
                key: "work",
                kind: "workspace",
                state: "failed",
                reason: "authority_revoked",
              },
            ]
          : undefined,
    });
  mockFetch((url, request) => {
    if (url.pathname.endsWith("/events"))
      return openStream(request.signal).response;
    if (url.pathname === "/v1/change-plans")
      return page(status === "pending_review" ? [proposal] : []);
    if (url.pathname.endsWith("/change-plans"))
      return page([{ ...proposal, status }]);
    if (request.method === "POST") {
      requests.push(request);
      attempts += 1;
      if (attempts === 1) {
        status = "applying";
        failRead = true;
        return Promise.reject(new TypeError("Lost response"));
      }
      status = "applied";
      return detail();
    }
    if (url.pathname.endsWith("/recover"))
      return failRead ? new Response(null, { status: 500 }) : detail();
    return defaultResponse(url);
  });
  renderChat();
  (await screen.findByRole("button", { name: "Apply" })).click();
  await screen.findByText("Could not load change plan details.");
  expect(requests).toHaveLength(1);
  expect(
    screen.queryByRole("button", {
      name: /^(Apply|Decline|Resume application)$/,
    }),
  ).toBeNull();
  failRead = false;
  screen.getByRole("button", { name: "Retry" }).click();
  const resume = await screen.findByRole("button", {
    name: "Resume application",
  });
  expect(screen.queryByRole("button", { name: "Decline" })).toBeNull();
  expect(requests).toHaveLength(1);
  resume.click();
  expect(await screen.findByText("No resources were created.")).toBeVisible();
  expect(
    screen.getByText("The proposer no longer has permission for this item."),
  ).toBeVisible();
  expect(requests).toHaveLength(2);
  expect(requests.every((request) => request.body === null)).toBe(true);
});

it.each([
  200, 409,
])("preserves a declined card after reload when Decline returns %i", async (responseStatus) => {
  const proposal = plan("declined");
  const declined: ChangePlan = { ...proposal, status: "declined" };
  let current = proposal;
  const decisions: Request[] = [];
  mockFetch((url, request) => {
    if (url.pathname.endsWith("/events"))
      return openStream(request.signal).response;
    if (url.pathname === "/v1/change-plans")
      return page(current.status === "pending_review" ? [current] : []);
    if (url.pathname.endsWith("/change-plans")) return page([current]);
    if (url.pathname.endsWith("/declined/decline")) {
      decisions.push(request);
      current = declined;
      return responseStatus === 200
        ? Response.json({ ...current, summary: "Proposal" })
        : new Response(null, { status: 409 });
    }
    if (url.pathname.endsWith("/declined"))
      return Response.json({ ...current, summary: "Proposal" });
    return defaultResponse(url);
  });
  const first = renderChat();
  (await screen.findByRole("button", { name: "Decline" })).click();
  await screen.findByRole("region", { name: "Proposed by Planner · Declined" });
  first.unmount();
  renderChat();
  await screen.findByRole("region", { name: "Proposed by Planner · Declined" });
  expect(
    screen.queryByRole("button", { name: /^(Apply|Decline)$/ }),
  ).toBeNull();
  expect(decisions).toHaveLength(1);
  expect(decisions[0].body).toBeNull();
});
