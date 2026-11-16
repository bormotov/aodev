import { accessibilityChecker } from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

test.describe("Accessibility checks", () => {
  test("Shell has no critical accessibility violations", async ({ page }) => {
    await page.goto("/");
    const accessibilityChecks = await accessibilityChecker.run();
    const criticalViolations = accessibilityChecks.violations.filter(
      (v) => v.impact === "critical" || v.impact === "serious",
    );
    expect(criticalViolations).toHaveLength(0);
  });

  test("System page has no critical accessibility violations", async ({
    page,
  }) => {
    await page.goto("/#system");
    const accessibilityChecks = await accessibilityChecker.run();
    const criticalViolations = accessibilityChecks.violations.filter(
      (v) => v.impact === "critical" || v.impact === "serious",
    );
    expect(criticalViolations).toHaveLength(0);
  });
});
