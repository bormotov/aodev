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
  await expect
    .poll(() => page.evaluate(() => localStorage.getItem("aodev.token")))
    .toBe("e2e-secret");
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

test("unknown routes and missing sessions provide navigation", async ({
  page,
}) => {
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  await page.goto("/#/not-a-route");
  await expect(
    page.getByRole("heading", { name: "Page not found" }),
  ).toBeVisible();
  await page.getByRole("link", { name: "Back to sessions" }).click();
  await expect(
    page.getByRole("heading", { name: "Your conversations" }),
  ).toBeVisible();
  await page.goto("/#/sessions/does-not-exist");
  await expect(
    page.getByRole("heading", { name: "Session not found" }),
  ).toBeVisible();
  await page.getByRole("link", { name: "Back to sessions" }).click();
  await expect(
    page.getByRole("heading", { name: "Your conversations" }),
  ).toBeVisible();
  const response = await page.goto("/not-a-static-file");
  expect(response?.status()).toBe(404);
  await expect(
    page.getByRole("link", { name: "Return to the application" }),
  ).toBeVisible();
});
