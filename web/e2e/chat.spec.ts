import { expect, test } from "@playwright/test";

test("session lifecycle and streaming recovery", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("alert")).toContainText("Unauthorized");
  await page.getByLabel("Token (optional)").fill("e2e-secret");
  await page.getByRole("button", { name: "Connect" }).click();
  await page.getByText("New session").click();
  await page.getByRole("button", { name: "Create", exact: true }).click();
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
  await expect(
    page.locator("article small").filter({ hasText: "conformance" }).first(),
  ).toBeVisible();
  await composer.fill("/tool echo hello");
  await page.keyboard.press("Enter");
  await expect(page.getByText("Tool: echo").first()).toBeVisible();
  await composer.fill("/fail");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("alert")).toContainText("backend_error");
  await composer.fill("/slow");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("button", { name: "Stop" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("button", { name: "Stop" })).toBeVisible();
  await page.getByRole("button", { name: "Stop" }).click();
  await expect(
    page.getByRole("paragraph").filter({ hasText: "Turn cancelled." }),
  ).toBeVisible();
  page.once("dialog", (dialog) => dialog.accept("Named session"));
  await page.getByRole("button", { name: /^Rename / }).click();
  await expect(
    page.getByRole("button", { name: /Named session/ }).first(),
  ).toBeVisible();
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: /^Delete / }).click();
  await expect(page.getByText("No sessions yet.")).toBeVisible();
});

test("composer is focused by default", async ({ page }) => {
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  await page.goto("/#");
  await expect(page.getByLabel("Message", { exact: true })).toBeFocused();
});

test("navigating to a session from the list", async ({ page }) => {
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();

  // Click on a session in the list
  await page.getByRole("link", { name: "Previous session" }).click();
  await expect(page.url()).toContain("/sessions/");
});

test("shows 'No sessions yet' when database is empty", async ({ page }) => {
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  await page.goto("/#");
  await expect(page.getByText("No sessions yet.")).toBeVisible();
});
