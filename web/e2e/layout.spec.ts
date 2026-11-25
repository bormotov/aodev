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
  await expect(page.locator("li.session-row")).toHaveCount(16);

  const metrics = await page.evaluate(() => {
    const round = (n: number) => Math.round(n * 100) / 100;
    const rows = Array.from(
      document.querySelectorAll<HTMLLIElement>("li.session-row"),
    );
    const rowRects = rows.map((r) => r.getBoundingClientRect());
    const nav = document.querySelector("nav.sidebar");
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
    const appHeader = rect(".app-header");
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
      appHeaderHeight: appHeader ? round(appHeader.height) : null,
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
  expect(metrics.appHeaderHeight ?? 999).toBeLessThanOrEqual(41);
  // Resting composer is one line plus padding, not a multi-line block.
  expect(metrics.composerTextareaHeight ?? 999).toBeLessThanOrEqual(
    (metrics.oneLinePlusPadding ?? 45) + 6,
  );
  // The action button sits in the input row and matches the field's size.
  expect(metrics.sendButtonHeight).toBe(metrics.composerTextareaHeight);
});

test("conversation header stays compact at a narrow viewport", async ({
  page,
  request,
}) => {
  const ids = await seedSessions(request, 1);
  await page.setViewportSize({ width: 600, height: 800 });
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  await expect(
    page.getByRole("navigation", { name: "Primary navigation" }),
  ).toBeVisible();
  await expect(page.getByRole("link", { name: "Skills" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Agents" })).toBeVisible();
  await expect(page.getByRole("link", { name: "System" })).toBeVisible();
  await page.goto(`/#/sessions/${ids[0]}`);
  await expect(
    page.getByRole("button", { name: "More actions", exact: true }),
  ).toBeVisible();
  const heights = await page.evaluate(() => ({
    app: document.querySelector(".app-header")?.getBoundingClientRect().height,
    page: document.querySelector(".page-header")?.getBoundingClientRect()
      .height,
    headerScrollWidth: document.querySelector(".app-header")?.scrollWidth,
    headerClientWidth: document.querySelector(".app-header")?.clientWidth,
  }));
  expect(heights.app).toBeLessThanOrEqual(120);
  expect(heights.headerScrollWidth).toBeLessThanOrEqual(
    heights.headerClientWidth ?? 0,
  );
  expect(heights.page).toBeLessThanOrEqual(48);
});

for (const width of [600, 1280]) {
  test(`transcript bands form one continuous document at ${width}px`, async ({
    page,
    request,
  }) => {
    await seedSessions(request, 1);
    await page.setViewportSize({ width, height: 800 });
    await page.goto("/#token=e2e-secret");
    const composer = page.getByLabel("Message", { exact: true });
    await composer.fill("/think First paragraph.\n\nSecond paragraph.");
    await composer.press("Enter");
    await expect(page.locator(".transcript article small")).toBeVisible();

    await page.locator(".transcript").evaluate((transcript) => {
      const column = transcript.getBoundingClientRect();
      const articles = Array.from(transcript.querySelectorAll("article"));
      const bands = articles.flatMap((article) => Array.from(article.children));
      const boxes = bands.map((band) => band.getBoundingClientRect());
      for (const [index, box] of boxes.entries()) {
        if (
          box.left !== column.left ||
          box.right !== column.right ||
          (index > 0 && box.top !== boxes[index - 1].bottom)
        ) {
          throw new Error(`Band ${index} does not meet the document edges`);
        }
      }
      for (const element of [...articles, ...bands]) {
        const style = getComputedStyle(element);
        if (style.padding !== "0px" || style.borderWidth !== "0px") {
          throw new Error(
            `Unexpected padding or border on ${element.outerHTML}`,
          );
        }
      }
    });

    const prose = page.locator(".transcript-block-assistant");
    const paragraphs = prose.locator("p");
    await expect(paragraphs).toHaveCount(2);
    const [first, second] = await paragraphs.evaluateAll((nodes) =>
      nodes.map((node) => {
        const { top, bottom } = node.getBoundingClientRect();
        return { top, bottom };
      }),
    );
    expect(second.top).toBeGreaterThan(first.bottom);
  });
}

test("loads the configured palette before the application module", async ({
  page,
}) => {
  await page.route("**/web-config.js", (route) =>
    route.fulfill({
      contentType: "application/javascript",
      body: 'document.documentElement.dataset.palette = "brown";',
    }),
  );
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  const state = await page.evaluate(() => {
    const scripts = Array.from(document.scripts);
    return {
      palette: document.documentElement.dataset.palette,
      configIndex: scripts.findIndex((script) =>
        script.src.endsWith("/web-config.js"),
      ),
      moduleIndex: scripts.findIndex((script) => script.type === "module"),
    };
  });
  expect(state.palette).toBe("brown");
  expect(state.configIndex).toBeGreaterThanOrEqual(0);
  expect(state.moduleIndex).toBeGreaterThan(state.configIndex);
});

test("uses the blue palette when the runtime bootstrap is unavailable", async ({
  page,
}) => {
  await page.route("**/web-config.js", (route) => route.abort());
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  const palette = await page.evaluate(() => ({
    name: document.documentElement.dataset.palette,
    userTone: getComputedStyle(document.documentElement).getPropertyValue(
      "--chat-user-bg",
    ),
  }));
  expect(palette.name).toBeUndefined();
  expect(palette.userTone.trim()).toBe("#e8efff");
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

for (const palette of ["blue", "brown", "sand"] as const) {
  for (const theme of ["light", "dark"] as const) {
    test(`AA contrast in ${palette} palette with ${theme} system theme`, async ({
      page,
      request,
    }) => {
      await page.route("**/web-config.js", (route) =>
        route.fulfill({
          contentType: "application/javascript",
          body: `document.documentElement.dataset.palette = "${palette}";`,
        }),
      );
      await seedSessions(request, 1);
      await page.setViewportSize({ width: 1280, height: 800 });
      // Palette colors remain readable in either system color scheme.
      await page.emulateMedia({ colorScheme: theme });
      await page.goto("/#token=e2e-secret");
      await expect(
        page.getByRole("button", { name: "Sign out" }),
      ).toBeVisible();
      await expect(page.locator("html")).toHaveAttribute(
        "data-palette",
        palette,
      );
      const composer = page.getByLabel("Message", { exact: true });
      await composer.fill("/think palette contrast");
      await page.keyboard.press("Enter");
      await expect(
        page.locator(".transcript-block-assistant").filter({
          hasText: "palette contrast",
        }),
      ).toBeVisible();
      await composer.fill("/tool echo palette");
      await page.keyboard.press("Enter");
      await expect(
        page.locator(".transcript-block-tool").first(),
      ).toBeVisible();
      // Include compact controls and an open overlay in the scan.
      await page
        .getByRole("button", { name: "More actions", exact: true })
        .click();
      await expect(
        page.getByRole("menuitem", { name: "Delete" }),
      ).toBeVisible();
      const violations = await contrastScan(page);
      expect(
        violations.flatMap((violation) =>
          violation.nodes.map((node) => ({
            target: node.target,
            failureSummary: node.failureSummary,
          })),
        ),
      ).toEqual([]);
    });
  }
}
