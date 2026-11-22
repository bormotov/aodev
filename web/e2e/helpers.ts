import { type APIRequestContext, expect } from "@playwright/test";

export const AUTH = { Authorization: "Bearer e2e-secret" };

export async function seedAgent(
  request: APIRequestContext,
  name = `E2E agent ${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
): Promise<{ id: string; name: string }> {
  const res = await request.post("/v1/agents", {
    headers: AUTH,
    data: {
      name,
      backend_id: "conformance",
      model: null,
      system_prompt: "",
      max_steps: 8,
    },
  });
  expect(res.ok()).toBeTruthy();
  return (await res.json()) as { id: string; name: string };
}

/** Delete every session through the API so a spec starts from a clean store. */
export async function resetSessions(request: APIRequestContext): Promise<void> {
  const ids: string[] = [];
  let cursor: string | undefined;
  do {
    const res = await request.get("/v1/sessions", {
      headers: AUTH,
      params: cursor ? { cursor } : {},
    });
    expect(res.ok()).toBeTruthy();
    const body = (await res.json()) as {
      items: { id: string }[];
      next_cursor: string | null;
    };
    ids.push(...body.items.map((s) => s.id));
    cursor = body.next_cursor ?? undefined;
  } while (cursor);
  for (const id of ids) {
    await request.delete(`/v1/sessions/${id}`, { headers: AUTH });
  }
}

/** Create one session on the conformance backend and return its id. */
export async function seedSession(
  request: APIRequestContext,
): Promise<{ id: string }> {
  const agent = await seedAgent(request);
  const res = await request.post("/v1/sessions", {
    headers: AUTH,
    data: { agent_id: agent.id },
  });
  expect(res.ok()).toBeTruthy();
  return (await res.json()) as { id: string };
}

/** Create several sessions and return their ids (for density measurements). */
export async function seedSessions(
  request: APIRequestContext,
  count: number,
): Promise<string[]> {
  const ids: string[] = [];
  for (let i = 0; i < count; i += 1) {
    ids.push((await seedSession(request)).id);
  }
  return ids;
}
