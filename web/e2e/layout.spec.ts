import { AxeBuilder } from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

import { resetSessions, seedSessions } from "./helpers";

test.beforeEach(async ({ request }) => {
  await resetSessions(request);
});

test("layout metrics at 1280x800", async ({ page, request }) => {
  const ids = await seedSessions(request, 16);
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  // Open the newest conversation directly: sidebar rows, page header, composer.
  await page.goto(`/#/sessions/${ids[ids.length - 1]}`);
  await expect(page.getByLabel("Message", { exact: true })).toBeVisible();

  const metrics = await page.evaluate(() => {
    const round = (n: number) => Math.round(n * 100) / 100;
    const rows = Array.from(
      document.querySelectorAll<HTMLLIElement>("li.session-row"),
    );
    const rowRects = rows.map((r) => r.getBoundingClientRect());
    const nav = document.querySelector("nav");
    const navRect = nav?.getBoundingClientRect() ?? null;
    const fullyVisible = rowRects.filter(
      (r) =>
        navRect &&
        r.top >= navRect.top - 0.5 &&
        r.bottom <= navRect.bottom + 0.5 &&
        r.height > 0,
    ).length;
    const rect = (sel: string) =>
      document.querySelector(sel)?.getBoundingClientRect() ?? null;
    const pageHeader = rect(".page-header");
    const pageHeading = rect(".page-heading");
    const textarea = rect(".composer textarea");
    const composer = rect(".composer");
    const sendButton = rect(".composer-action-icon");
    const ta =
      document.querySelector<HTMLTextAreaElement>(".composer textarea");
    const cs = ta ? getComputedStyle(ta) : null;
    const oneLinePlusPadding = cs
      ? round(
          parseFloat(cs.lineHeight) +
            parseFloat(cs.paddingTop) +
            parseFloat(cs.paddingBottom) +
            parseFloat(cs.borderTopWidth) +
            parseFloat(cs.borderBottomWidth),
        )
      : null;
    return {
      rowCount: rows.length,
      maxRowHeight: round(Math.max(...rowRects.map((r) => r.height))),
      fullyVisibleRows: fullyVisible,
      pageHeaderHeight: pageHeader ? round(pageHeader.height) : null,
      pageHeadingHeight: pageHeading ? round(pageHeading.height) : null,
      composerTextareaHeight: textarea ? round(textarea.height) : null,
      sendButtonHeight: sendButton ? round(sendButton.height) : null,
      composerBlockHeight: composer ? round(composer.height) : null,
      oneLinePlusPadding,
      lineHeight: cs?.lineHeight ?? null,
    };
  });
  console.log("LAYOUT_METRICS", JSON.stringify(metrics));

  // Design density targets at 1280x800.
  expect(metrics.fullyVisibleRows).toBeGreaterThanOrEqual(14);
  expect(metrics.maxRowHeight).toBeLessThanOrEqual(44);
  expect(metrics.pageHeadingHeight ?? 999).toBeLessThanOrEqual(48);
  // Resting composer is one line plus padding, not a multi-line block.
  expect(metrics.composerTextareaHeight ?? 999).toBeLessThanOrEqual(
    (metrics.oneLinePlusPadding ?? 45) + 6,
  );
  // The action button sits in the input row and matches the field's size.
  expect(metrics.sendButtonHeight).toBe(metrics.composerTextareaHeight);
});

test("hover does not resize a session row", async ({ page, request }) => {
  await seedSessions(request, 3);
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  await page.goto("/#");
  await expect(page.getByLabel("Message", { exact: true })).toBeVisible();
  const row = page.locator("li.session-row").first();
  const before = await row.boundingBox();
  await row.hover();
  // Hover reveals the overflow button (opacity only) and must not change the
  // row's height or width, so the list never shifts.
  await page.waitForTimeout(200);
  const after = await row.boundingBox();
  expect(after?.height).toBe(before?.height);
  expect(after?.width).toBe(before?.width);
});

const contrastScan = (page: import("@playwright/test").Page) =>
  new AxeBuilder({ page })
    .withRules(["color-contrast"])
    .analyze()
    .then((r) => r.violations);

for (const theme of ["light", "dark"] as const) {
  test(`AA contrast in ${theme} theme`, async ({ page, request }) => {
    await seedSessions(request, 3);
    await page.setViewportSize({ width: 1280, height: 800 });
    // The app follows the system colour scheme, so emulate it per theme.
    await page.emulateMedia({ colorScheme: theme });
    await page.goto("/#token=e2e-secret");
    await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
    // Include compact controls and an open overlay in the scan.
    await page
      .getByRole("button", { name: "More actions", exact: true })
      .click();
    await expect(page.getByRole("menuitem", { name: "Delete" })).toBeVisible();
    const violations = await contrastScan(page);
    expect(violations.map((v) => `${v.id}: ${v.nodes.length}`)).toEqual([]);
  });
}
