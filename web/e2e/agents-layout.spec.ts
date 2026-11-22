import { expect, test } from "@playwright/test";
import { seedAgent } from "./helpers";

test("Agents and New chat render at desktop and narrow widths in both themes", async ({
  page,
  request,
}, testInfo) => {
  const agent = await seedAgent(request, `Visual ${Date.now()}`);
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();

  for (const width of [1280, 600]) {
    await page.setViewportSize({ width, height: 900 });
    for (const colorScheme of ["light", "dark"] as const) {
      await page.emulateMedia({ colorScheme });
      await page.goto("/#/agents");
      await expect(page.locator(".sidebar")).not.toHaveClass(/\bopen\b/);
      if (width === 600) {
        await page.waitForFunction(
          () =>
            (document.querySelector(".sidebar")?.getBoundingClientRect()
              .right ?? 1) <= 0,
        );
      }
      await expect(page.getByText(agent.name, { exact: true })).toBeVisible();
      await page.screenshot({
        path: testInfo.outputPath(`agents-${width}-${colorScheme}.png`),
        fullPage: true,
      });
      await page.goto("/#/new");
      await expect(page.locator(".sidebar")).not.toHaveClass(/\bopen\b/);
      if (width === 600) {
        await page.waitForFunction(
          () =>
            (document.querySelector(".sidebar")?.getBoundingClientRect()
              .right ?? 1) <= 0,
        );
      }
      await expect(page.getByLabel("Agent")).toBeVisible();
      await expect(page.getByRole("option", { name: agent.name })).toHaveCount(
        1,
      );
      await page.screenshot({
        path: testInfo.outputPath(`new-chat-${width}-${colorScheme}.png`),
        fullPage: true,
      });
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth > window.innerWidth,
      );
      expect(overflow).toBe(false);
    }
  }
});
