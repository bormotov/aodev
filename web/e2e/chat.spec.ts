import { expect, test } from "@playwright/test";

import { resetSessions, seedAgent, seedSession } from "./helpers";

let activeAgent: { id: string; name: string };

test.beforeEach(async ({ request }) => {
  await resetSessions(request);
  activeAgent = await seedAgent(request);
});

test("session lifecycle and streaming recovery", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("alert")).toContainText("Unauthorized");
  await page.getByLabel("Token (optional)").fill("e2e-secret");
  await page.getByRole("button", { name: "Connect" }).click();

  // Empty database: the landing route opens the new-chat composer form.
  const create = page.getByRole("button", { name: "Create", exact: true });
  await page.getByLabel("Agent").selectOption(activeAgent.id);
  await expect(create).toBeEnabled();
  await create.click();

  const composer = page.getByLabel("Message", { exact: true });
  await composer.fill("hello");
  await page.keyboard.press("Enter");
  await expect(page.getByText("hello", { exact: true })).toHaveCount(2);

  await composer.fill("/think private");
  await page.keyboard.press("Enter");
  const thinking = page
    .locator("details")
    .filter({ has: page.getByText("Thinking", { exact: true }) })
    .first();
  await expect(thinking).toBeVisible();
  await expect(thinking).not.toHaveAttribute("open", "");
  // The generation label reports more than the backend id: the model and the
  // token usage the stub reports (finish_reason is covered by the data-level
  // tests in py/ — the label shows backend, model and usage).
  await expect(
    page
      .locator("article small")
      .filter({
        hasText:
          "conformance · stub-1 · stop · 12 input tokens · 24 output tokens",
      })
      .first(),
  ).toBeVisible();

  await composer.fill("/tool echo hello");
  await page.keyboard.press("Enter");
  await expect(page.getByText("Tool: echo").first()).toBeVisible();

  await composer.fill("/fail");
  await page.keyboard.press("Enter");
  await expect(
    page.getByRole("alert").filter({ hasText: "backend_error" }),
  ).toBeVisible();

  await composer.fill("/slow");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("button", { name: "Stop" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("button", { name: "Stop" })).toBeVisible();
  await page.getByRole("button", { name: "Stop" }).click();
  await expect(
    page.getByRole("paragraph").filter({ hasText: "Turn cancelled." }),
  ).toBeVisible();

  // Rename via the inline title editor in the conversation header.
  await page.locator("h1 button").click();
  await page.locator("h1 input").fill("Named session");
  await page.keyboard.press("Enter");
  await expect(page.locator("h1 button")).toHaveText("Named session");

  // Delete via the header overflow menu and the in-page confirmation dialog.
  await page.getByRole("button", { name: "More actions", exact: true }).click();
  await page.getByRole("menuitem", { name: "Delete" }).click();
  await page.getByRole("button", { name: "Delete" }).click();
  await expect(page.getByText("No sessions yet.")).toBeVisible();
});

test("manages an agent and keeps captured settings on existing sessions", async ({
  page,
}) => {
  const unique = `Managed ${Date.now()}`;
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  await page.getByRole("link", { name: "Agents" }).click();
  await page.getByRole("button", { name: "Create agent" }).click();
  await page.getByLabel("Name").fill(unique);
  await page.getByLabel("System prompt").fill("original snapshot");
  await page.getByLabel("Maximum steps").fill("3");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText(unique, { exact: true })).toBeVisible();

  await page.getByRole("link", { name: "New chat" }).click();
  await page.getByLabel("Agent").selectOption({ label: unique });
  await page.getByRole("button", { name: "Create", exact: true }).click();
  await expect(page.getByLabel("Message", { exact: true })).toBeVisible();
  const oldUrl = page.url();
  await page.getByRole("button", { name: "More actions", exact: true }).click();
  await page.getByRole("menuitem", { name: "Details" }).click();
  await expect(page.getByText("original snapshot")).toBeVisible();
  await page.keyboard.press("Escape");

  await page.getByRole("link", { name: "Agents" }).click();
  const row = page.locator(".agent-row").filter({ hasText: unique });
  await row.getByRole("button", { name: "Edit" }).click();
  await page.getByLabel("System prompt").fill("updated snapshot");
  await page.getByLabel("Maximum steps").fill("5");
  await page.getByRole("button", { name: "Save" }).click();
  await page.getByRole("link", { name: "New chat" }).click();
  await page.getByLabel("Agent").selectOption({ label: unique });
  await page.getByRole("button", { name: "Create", exact: true }).click();
  await page.getByRole("button", { name: "More actions", exact: true }).click();
  await page.getByRole("menuitem", { name: "Details" }).click();
  await expect(page.getByText("updated snapshot")).toBeVisible();
  await page.keyboard.press("Escape");

  await page.getByRole("link", { name: "Agents" }).click();
  await page
    .locator(".agent-row")
    .filter({ hasText: unique })
    .getByRole("button", { name: "Archive" })
    .click();
  await page
    .getByRole("button", { name: "Archive", exact: true })
    .last()
    .click();
  await expect(
    page.locator(".agent-row").filter({ hasText: unique }),
  ).toContainText("Archived");
  await page.goto(oldUrl);
  await page.getByRole("button", { name: "More actions", exact: true }).click();
  await page.getByRole("menuitem", { name: "Details" }).click();
  await expect(page.getByText("original snapshot")).toBeVisible();
});

test("composer is focused by default", async ({ page, request }) => {
  await seedSession(request);
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  // Landing resolves to the newest session, whose composer is auto-focused.
  await page.goto("/#");
  await expect(page.getByLabel("Message", { exact: true })).toBeFocused();
});

test("navigating to a session from the list", async ({ page, request }) => {
  await seedSession(request);
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  await page.getByRole("link", { name: /Untitled/ }).click();
  await expect(page.url()).toContain("/sessions/");
});

test("shows 'No sessions yet' when database is empty", async ({ page }) => {
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  await page.goto("/#");
  await expect(page.getByText("No sessions yet.")).toBeVisible();
});
