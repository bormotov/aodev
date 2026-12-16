import { AxeBuilder } from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

async function criticalViolations(page: import("@playwright/test").Page) {
  const results = await new AxeBuilder({ page }).analyze();
  return results.violations.filter(
    (v) => v.impact === "critical" || v.impact === "serious",
  );
}

test.describe("Accessibility checks", () => {
  test("Sign-in screen has no critical accessibility violations", async ({
    page,
  }) => {
    await page.goto("/");
    expect(await criticalViolations(page)).toHaveLength(0);
  });

  test("System page has no critical accessibility violations", async ({
    page,
  }) => {
    await page.goto("/#token=e2e-secret");
    await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
    await page.getByRole("link", { name: /\bSystem$/ }).click();
    await expect(page.getByRole("heading", { name: "System" })).toBeVisible();
    expect(await criticalViolations(page)).toHaveLength(0);
  });
});
