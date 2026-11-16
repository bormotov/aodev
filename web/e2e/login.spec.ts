import { expect, test } from "@playwright/test";

test("login link overrides stale credentials, survives reload, and signs out", async ({
  page,
}) => {
  await page.goto("/");
  await page.evaluate(() => {
    localStorage.setItem("aodev.url", "http://127.0.0.1:1");
    localStorage.setItem("aodev.token", "stale-token");
  });
  await page.goto("about:blank");
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  expect(new URL(page.url()).hash).toBe("");
  await expect.poll(() =>
    page.evaluate(() => localStorage.getItem("aodev.token")),
  );
  await page.reload();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  expect(new URL(page.url()).hash).toBe("");
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("button", { name: "Connect" })).toBeVisible();
  expect(
    await page.evaluate(() => [
      localStorage.getItem("aodev.token"),
      localStorage.getItem("aodev.url"),
    ]),
  ).toEqual([null, null]);
});

test("wrong login token is rejected by a protected request", async ({
  page,
}) => {
  await page.goto("/#token=wrong");
  await expect(page.getByRole("alert")).toContainText("Unauthorized");
  await expect(page.getByRole("button", { name: "Sign out" })).toHaveCount(0);
  expect(new URL(page.url()).hash).toBe("");
  await page.getByLabel("Token (optional)").fill("e2e-secret");
  await page.getByRole("button", { name: "Connect" }).click();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
});

test("System navigation works", async ({ page }) => {
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();

  // Click on System
  await page.getByRole("link", { name: "System" }).click();
  await expect(page.getByRole("heading", { name: "System" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
});

test("Drawer opens and closes", async ({ page }) => {
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();

  // Open drawer
  await page.getByRole("button", { name: "Menu" }).click();
  await expect(page.getByRole("complementary")).toBeVisible();

  // Close drawer
  await page.getByRole("button", { name: "Menu" }).click();
  await expect(page.getByRole("complementary")).not.toBeVisible();
});
