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

test("narrow layout supports keyboard drawer and dark color scheme", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ colorScheme: "dark" });
  await page.goto("/");
  await expect(page.getByRole("alert")).toContainText("Unauthorized");
  await page.getByLabel("Token (optional)").fill("e2e-secret");
  await page.getByRole("button", { name: "Connect" }).click();
  const drawer = page.getByRole("button", { name: "Sessions", exact: true });
  await expect(drawer).toBeVisible();
  await drawer.click();
  await expect(page.getByText("New session")).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(drawer).toBeFocused();
  await expect(drawer).toHaveAttribute("aria-expanded", "false");
  expect(
    await page
      .locator("html")
      .evaluate((element) => getComputedStyle(element).backgroundColor),
  ).toBe("rgb(17, 23, 34)");
  await page.emulateMedia({ colorScheme: "light" });
  expect(
    await page
      .locator("html")
      .evaluate((element) => getComputedStyle(element).backgroundColor),
  ).toBe("rgb(245, 246, 248)");
});
