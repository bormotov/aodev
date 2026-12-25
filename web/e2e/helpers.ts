import { type APIRequestContext, expect } from "@playwright/test";

export const AUTH = { Authorization: "Bearer e2e-secret" };

export async function seedAgent(
  request: APIRequestContext,
  name = `E2E agent ${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
): Promise<{ id: string; name: string }> {
  const res = await request.post("/v2/agents", {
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
    const detail = await request.get(`/v1/sessions/${id}`, { headers: AUTH });
    if (!detail.ok()) continue;
    const session = (await detail.json()) as {
      active_turn_id: string | null;
      session_participants?: { kind: string }[];
    };
    if (session.active_turn_id) {
      const turnResponse = await request.get(
        `/v1/sessions/${id}/turns/${session.active_turn_id}`,
        { headers: AUTH },
      );
      const turn = turnResponse.ok()
        ? ((await turnResponse.json()) as { user_message_id?: string | null })
        : undefined;
      const isGroup =
        (session.session_participants ?? []).filter(
          (item) => item.kind === "agent",
        ).length > 1;
      if (isGroup && turn?.user_message_id) {
        await request.post(
          `/v1/sessions/${id}/messages/${turn.user_message_id}/cancel`,
          { headers: AUTH },
        );
      } else {
        await request.post(
          `/v1/sessions/${id}/turns/${session.active_turn_id}/cancel`,
          { headers: AUTH },
        );
      }
      await expect
        .poll(async () => {
          const current = await request.get(`/v1/sessions/${id}`, {
            headers: AUTH,
          });
          if (!current.ok()) return null;
          return ((await current.json()) as { active_turn_id: string | null })
            .active_turn_id;
        })
        .toBeNull();
    }
    let deleted = await request.delete(`/v1/sessions/${id}`, {
      headers: AUTH,
    });
    if (deleted.status() === 409) {
      const preview = await request.get(`/v1/sessions/${id}/deletion-preview`, {
        headers: AUTH,
      });
      if (preview.ok()) {
        const { confirmation } = (await preview.json()) as {
          confirmation: string;
        };
        deleted = await request.delete(`/v1/sessions/${id}`, {
          headers: AUTH,
          params: { confirmation },
        });
      }
    }
    if (deleted.status() === 404) continue;
    expect(deleted.ok(), `Could not reset session ${id}`).toBeTruthy();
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
