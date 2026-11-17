import { expect, test } from "@playwright/test";

import { resetSessions, seedSession } from "./helpers";

test.beforeEach(async ({ request }) => {
  await resetSessions(request);
});

test("session lifecycle and streaming recovery", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("alert")).toContainText("Unauthorized");
  await page.getByLabel("Token (optional)").fill("e2e-secret");
  await page.getByRole("button", { name: "Connect" }).click();

  // Empty database: the landing route opens the new-chat composer form.
  const create = page.getByRole("button", { name: "Create", exact: true });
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
