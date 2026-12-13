import { expect, test } from "@playwright/test";
import type { components } from "../src/api/schema";
import { AUTH, seedAgent } from "./helpers";

type Message = components["schemas"]["Message"];

function script(
  commands: { name: string; arguments: Record<string, unknown> }[],
) {
  return `/delegation-fixture ${JSON.stringify(commands)}`;
}

test("observes multiple assignments, stops a worker, and reads separate parent results", async ({
  page,
  request,
}) => {
  test.skip(
    process.env.AODEV_CONFORMANCE_DELEGATION !== "1",
    "delegation fixture is opt-in",
  );

  const executor = await seedAgent(request, "Delegation worker");
  const parentAgent = await seedAgent(request, "Delegating architect");
  const configured = await request.patch(`/v1/agents/${parentAgent.id}`, {
    headers: { ...AUTH, "Content-Type": "application/merge-patch+json" },
    data: {
      delegation: {
        executors: [{ id: executor.id, description: "Analyze an assignment" }],
      },
    },
  });
  expect(configured.ok()).toBeTruthy();
  const started = await request.post("/v1/sessions", {
    headers: AUTH,
    data: { agent_id: parentAgent.id, title: "Architect session" },
  });
  expect(started.ok()).toBeTruthy();
  const session = (await started.json()) as components["schemas"]["Session"];
  const path = `/v1/sessions/${session.id}`;
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  await page.goto(`/#/sessions/${session.id}`);

  const tasks = [
    script([
      {
        name: "finish_assignment",
        arguments: { result: "Design analysis ready." },
      },
    ]),
    "/fail",
    "/slow",
  ];
  const composer = page.getByRole("textbox", { name: "Message", exact: true });
  await composer.fill(
    `/${script(
      tasks.map((task) => ({
        name: "delegate_task",
        arguments: { executor_id: executor.id, task },
      })),
    )}`,
  );
  await composer.press("Enter");
  await expect(
    page.getByRole("link", { name: "Open worker session", exact: true }),
  ).toHaveCount(2);

  await page.getByRole("button", { name: "More actions", exact: true }).click();
  await page.getByRole("menuitem", { name: "Delete", exact: true }).click();
  const blocker = page
    .getByRole("alert")
    .getByRole("link", { name: /Open worker session/ });
  await expect(blocker).toHaveCount(1);
  await blocker.click();
  await expect(
    page.getByText("Assignment active", { exact: true }),
  ).toBeVisible();
  await expect(composer).toHaveCount(0);
  await expect(page.getByText("/slow", { exact: true })).toBeVisible();
  await page
    .getByRole("button", { name: "Stop assignment", exact: true })
    .click();
  await expect(
    page.getByText("Assignment cancelled", { exact: true }),
  ).toBeVisible();
  await page.getByRole("link", { name: "Parent session", exact: true }).click();
  await expect(
    page.getByRole("link", { name: "Open worker session", exact: true }),
  ).toHaveCount(3);

  await expect
    .poll(async () => {
      const response = await request.get(`${path}/messages`, { headers: AUTH });
      const { items } = (await response.json()) as { items: Message[] };
      return items
        .flatMap((message, index) =>
          message.role === "user" &&
          message.delegation &&
          items[index + 1]?.role === "assistant"
            ? [message.delegation.status]
            : [],
        )
        .sort();
    })
    .toEqual(["cancelled", "completed", "failed"]);

  const preview = await request.get(`${path}/deletion-preview`, {
    headers: AUTH,
  });
  expect(preview.ok()).toBeTruthy();
  const { confirmation } =
    (await preview.json()) as components["schemas"]["SessionDeletionPreview"];
  const removed = await request.delete(path, {
    headers: AUTH,
    params: { confirmation },
  });
  expect(removed.status()).toBe(204);
});
