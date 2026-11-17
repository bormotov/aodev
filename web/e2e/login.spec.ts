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
  expect(page.url()).not.toContain("token=");
  await expect
    .poll(() => page.evaluate(() => localStorage.getItem("aodev.token")))
    .toBe("e2e-secret");
  await page.reload();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  expect(page.url()).not.toContain("token=");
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
  await page
    .getByRole("navigation", { name: "Primary navigation" })
    .getByRole("link", { name: /System/ })
    .click();
  await expect(page.getByRole("heading", { name: "System" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
});

test("Drawer opens and closes on a narrow viewport", async ({ page }) => {
  await page.setViewportSize({ width: 600, height: 800 });
  await page.goto("/#token=e2e-secret");
  const trigger = page.getByRole("button", { name: "Sessions" });
  await expect(trigger).toBeVisible();
  await trigger.click();
  await expect(trigger).toHaveAttribute("aria-expanded", "true");
  await expect(
    page.getByRole("button", { name: "Close navigation" }),
  ).toBeVisible();
  await trigger.click();
  await expect(trigger).toHaveAttribute("aria-expanded", "false");
});
