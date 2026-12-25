import { type ChildProcess, spawn } from "node:child_process";
import { mkdtemp, rm } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { type APIRequestContext, expect, test } from "@playwright/test";

import { AUTH, seedAgent } from "./helpers";

const repoRoot = fileURLToPath(new URL("../..", import.meta.url));
const port = Number(process.env.AODEV_E2E_RESTART_PORT ?? 18767);
const baseURL = `http://127.0.0.1:${port}`;

function startServer(dataDir: string): ChildProcess {
  const server = spawn(
    "uv",
    [
      "run",
      "python",
      "scripts/conformance_py.py",
      "--serve-authenticated",
      String(port),
    ],
    {
      cwd: repoRoot,
      detached: process.platform !== "win32",
      env: {
        ...process.env,
        CONFORMANCE_TOKEN: "e2e-secret",
        AODEV_CONFORMANCE_DATA_DIR: dataDir,
        AODEV_SERVER_WEB_DIR: path.join(repoRoot, "web/dist"),
        AODEV_LOG_LEVEL: "WARNING",
        AODEV_E2E_COMMANDS: "1",
        AODEV_E2E_PROJECTS: "1",
        AODEV_CONFORMANCE_OPENSPEC: "1",
      },
      stdio: "ignore",
    },
  );
  return server;
}

async function stopServer(server: ChildProcess): Promise<void> {
  if (server.exitCode !== null || server.signalCode !== null) return;
  if (server.pid === undefined) throw new Error("Server process did not start");

  if (process.platform === "win32") server.kill("SIGKILL");
  else process.kill(-server.pid, "SIGKILL");

  await new Promise<void>((resolve) => {
    server.once("exit", () => resolve());
  });
}

async function waitForServer(server: ChildProcess): Promise<void> {
  const deadline = Date.now() + 30_000;
  while (Date.now() < deadline) {
    if (server.exitCode !== null || server.signalCode !== null) {
      throw new Error(
        `Server exited before becoming ready (${server.exitCode})`,
      );
    }
    try {
      const response = await fetch(`${baseURL}/v1/info`);
      if (response.ok) return;
    } catch {
      // The process is still starting; retry until it responds or exits.
    }
    await new Promise((resolve) => setTimeout(resolve, 100));
  }
  throw new Error("Server did not become ready within 30 seconds");
}

test("reconnects a group chat after server restart and keeps its draft", async ({
  page,
  playwright,
}) => {
  test.setTimeout(60_000);
  const dataDir = await mkdtemp(
    path.join(process.env.TMPDIR ?? "/tmp", "aodev-group-restart-"),
  );
  let server: ChildProcess | undefined;
  let client: APIRequestContext | undefined;
  try {
    server = startServer(dataDir);
    await waitForServer(server);
    client = await playwright.request.newContext({
      baseURL,
      extraHTTPHeaders: AUTH,
    });

    const first = await seedAgent(client, "Restart Reviewer");
    const second = await seedAgent(client, "Restart Editor");
    const created = await client.post("/v1/sessions", {
      data: {
        title: "Restart comparison",
        agent_participants: [
          { agent_id: first.id, display_name: "Reviewer" },
          { agent_id: second.id, display_name: "Editor" },
        ],
      },
    });
    expect(
      created.ok(),
      created.ok() ? "" : `${created.status()} ${await created.text()}`,
    ).toBeTruthy();
    const group = (await created.json()) as { id: string };

    await page.goto(`http://127.0.0.1:${port}/#token=e2e-secret`);
    await page.getByRole("link", { name: /Restart comparison/ }).click();
    await page
      .getByRole("button", { name: "More actions", exact: true })
      .click();
    await page.getByRole("menuitem", { name: "Responders" }).click();
    await expect(page.getByRole("group", { name: "Responders" })).toBeVisible();
    await page.getByRole("button", { name: "Close" }).click();
    const composer = page.getByLabel("Message", { exact: true });
    await composer.fill("//approval echo-a");
    await composer.press("Enter");
    const approval = page.getByRole("region", {
      name: "Tool approval request",
    });
    await expect(approval).toContainText("Allow echo?");
    await composer.fill("send this after restart");
    const beforeRestartResponse = await client.get(`/v1/sessions/${group.id}`);
    const beforeRestart = (await beforeRestartResponse.json()) as {
      active_turn_id: string | null;
    };
    expect(beforeRestart.active_turn_id).toBeTruthy();

    await stopServer(server);
    server = undefined;
    server = startServer(dataDir);
    await waitForServer(server);

    await expect(approval).toHaveCount(0, { timeout: 15_000 });
    const recovered = await client.get(`/v1/sessions/${group.id}`);
    expect(recovered.ok()).toBeTruthy();
    const recoveredSession = (await recovered.json()) as {
      active_turn_id: string | null;
      pending_turns: { status: string }[];
    };
    expect(recoveredSession.active_turn_id).toBeNull();
    expect(
      recoveredSession.pending_turns.every(
        (turn) => turn.status === "cancelled",
      ),
    ).toBe(true);
    const interruptedTurn = await client.get(
      `/v1/sessions/${group.id}/turns/${beforeRestart.active_turn_id}`,
    );
    expect(interruptedTurn.ok()).toBeTruthy();
    expect((await interruptedTurn.json()).status).toBe("failed");

    await expect(page.getByRole("button", { name: "Stop all" })).toHaveCount(0);
    await expect(composer).toHaveValue("send this after restart");
    await composer.press("Enter");
    await expect(composer).toHaveValue("");
    await expect
      .poll(async () => {
        const response = await client?.get(`/v1/sessions/${group.id}`);
        if (!response?.ok()) return false;
        const session = (await response.json()) as {
          active_turn_id: string | null;
        };
        return session.active_turn_id === null;
      })
      .toBe(true);
    const history = await client.get(`/v1/sessions/${group.id}/messages`);
    expect(await history.text()).toContain("send this after restart");

    const singleAgent = await seedAgent(client, "Restart Single Agent");
    const single = await client.post("/v1/sessions", {
      data: { title: "Classic chat", agent_id: singleAgent.id },
    });
    expect(single.ok()).toBeTruthy();
    const singleSession = (await single.json()) as { id: string };
    await page.goto(`http://127.0.0.1:${port}/#/sessions/${singleSession.id}`);
    await expect(
      page.getByRole("heading", { name: "Classic chat" }),
    ).toBeVisible();
    await expect(page.getByRole("group", { name: "Responders" })).toHaveCount(
      0,
    );
    await expect(page.getByLabel("Message", { exact: true })).toBeEnabled();
  } finally {
    if (server) await stopServer(server);
    await client?.dispose();
    await rm(dataDir, { recursive: true, force: true });
  }
});
