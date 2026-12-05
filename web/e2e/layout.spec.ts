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
  test(`transcript shows the user band and document surface at ${width}px`, async ({
    page,
    request,
  }) => {
    await seedSessions(request, 1);
    await page.setViewportSize({ width, height: 800 });
    await page.goto("/#token=e2e-secret");
    const composer = page.getByLabel("Message", { exact: true });
    await composer.fill("//think First paragraph.\n\nSecond paragraph.");
    await composer.press("Enter");
    // Generation details only render for persisted messages, so their visible
    // summary confirms history loaded (the disclosure itself starts collapsed).
    await expect(
      page.getByTitle("Generation details", { exact: true }),
    ).toBeVisible();

    const layout = await page.evaluate(() => {
      const transcript = document.querySelector(".transcript");
      if (!transcript) throw new Error("missing transcript");
      const surface = getComputedStyle(transcript).backgroundColor;
      const background = (selector: string) => {
        const node = transcript.querySelector(selector);
        return node ? getComputedStyle(node).backgroundColor : null;
      };
      // The persisted user message carries a distinct full-width band; agent
      // prose and activity sit on the document background (transparent over the
      // shared surface).
      const userBand =
        background("article.transcript-message-user") ??
        background(".transcript-block-user");
      const agentBg = background(".transcript-block-assistant");
      const activityBg = background(".transcript-block-auxiliary");
      const articles = Array.from(transcript.querySelectorAll("article"));
      // Articles and their rows carry no padding or border of their own, so the
      // band stays full width and the prose keeps the shared left edge.
      const padded = [
        ...articles,
        ...articles.flatMap((article) => Array.from(article.children)),
      ]
        .filter((element) => {
          const style = getComputedStyle(element);
          return style.padding !== "0px" || style.borderWidth !== "0px";
        })
        .map((element) => element.outerHTML.slice(0, 60));
      // User and agent prose share one left edge, type size and foreground.
      const userProse = transcript.querySelector(".transcript-block-user");
      const agentProse = transcript.querySelector(
        ".transcript-block-assistant",
      );
      const prose =
        userProse && agentProse
          ? {
              sameLeft:
                userProse.getBoundingClientRect().left ===
                agentProse.getBoundingClientRect().left,
              sameFont:
                getComputedStyle(userProse).fontSize ===
                getComputedStyle(agentProse).fontSize,
              sameColor:
                getComputedStyle(userProse).color ===
                getComputedStyle(agentProse).color,
            }
          : null;
      // Activity rows indent one level under the prose left edge.
      const auxiliary = transcript.querySelector(".transcript-block-auxiliary");
      const indent =
        userProse && auxiliary
          ? auxiliary.getBoundingClientRect().left -
            userProse.getBoundingClientRect().left
          : null;
      return {
        surface,
        userBand,
        agentBg,
        activityBg,
        padded,
        prose,
        indent,
      };
    });

    expect(layout.surface).not.toBe("rgba(0, 0, 0, 0)");
    // The persisted user message has a real band distinct from the surface.
    expect(layout.userBand).toBeTruthy();
    expect(layout.userBand).not.toBe("rgba(0, 0, 0, 0)");
    expect(layout.userBand).not.toBe(layout.surface);
    // Agent prose and activity use the document background.
    expect(
      [layout.agentBg, layout.activityBg].every(
        (bg) => bg === "rgba(0, 0, 0, 0)" || bg === layout.surface,
      ),
    ).toBe(true);
    expect(layout.padded).toEqual([]);
    expect(layout.prose?.sameLeft).toBe(true);
    expect(layout.prose?.sameFont).toBe(true);
    expect(layout.prose?.sameColor).toBe(true);
    expect(layout.indent ?? 0).toBeGreaterThan(0);

    // Contributions are separated by spacing, not borders.
    const tops = await page
      .locator(".transcript article")
      .evaluateAll((nodes) =>
        nodes.map((node) => node.getBoundingClientRect().top),
      );
    expect(tops.length).toBeGreaterThanOrEqual(2);
    expect(tops[1]).toBeGreaterThan(tops[0]);

    // Paragraph spacing inside one contribution is preserved.
    const paragraphs = await page
      .locator(".transcript-block-assistant p")
      .evaluateAll((nodes) =>
        nodes.map((node) => {
          const { top, bottom } = node.getBoundingClientRect();
          return { top, bottom };
        }),
      );
    expect(paragraphs.length).toBeGreaterThanOrEqual(2);
    expect(paragraphs[1].top).toBeGreaterThan(paragraphs[0].bottom);
  });
}

for (const width of [600, 1280]) {
  test(`activity chevron stays visible beside a clipped preview at ${width}px`, async ({
    page,
    request,
  }) => {
    await seedSessions(request, 1);
    await page.setViewportSize({ width, height: 800 });
    await page.goto("/#token=e2e-secret");
    const composer = page.getByLabel("Message", { exact: true });
    // A long tool name forces its one-line disclosure label to clip.
    await composer.fill(`//tool ${"a".repeat(200)}`);
    await composer.press("Enter");
    const summary = page
      .locator('summary.transcript-disclosure[title="Tool"]')
      .first();
    await expect(summary).toBeVisible();
    const preview = summary.locator(":scope > span");
    await expect(preview).toHaveCSS("text-overflow", "ellipsis");
    await expect(preview).toHaveCSS("overflow-x", "hidden");
    await expect
      .poll(() =>
        summary.evaluate((node) => {
          const chevron = node.querySelector(".transcript-chevron");
          const label = node.querySelector("span");
          if (!chevron || !label) throw new Error("missing chevron or label");
          const row = node.getBoundingClientRect();
          const chevronRect = chevron.getBoundingClientRect();
          const labelRect = label.getBoundingClientRect();
          return {
            labelClipped: label.scrollWidth > label.clientWidth,
            chevronVisible:
              chevronRect.width > 0 &&
              chevronRect.height > 0 &&
              chevronRect.right <= row.right + 0.5 &&
              chevronRect.left >= row.left,
            chevronAfterLabel: chevronRect.left >= labelRect.right - 1,
          };
        }),
      )
      .toEqual({
        labelClipped: true,
        chevronVisible: true,
        chevronAfterLabel: true,
      });
  });
}

/** Capture the transcript hierarchy that both live and reloaded views share. */
const captureTranscriptHierarchy = (page: import("@playwright/test").Page) =>
  page.evaluate(() => {
    const transcript = document.querySelector(".transcript");
    if (!transcript) throw new Error("missing transcript");
    const headings = Array.from(
      transcript.querySelectorAll(".transcript-author-heading"),
    ).map((node) => node.textContent?.trim() ?? "");
    const labels = Array.from(
      transcript.querySelectorAll(".transcript-disclosure > span"),
    ).map((node) => node.textContent?.trim() ?? "");
    const toolLabels = Array.from(
      transcript.querySelectorAll(
        'summary[title="Tool"], summary[title="Tool result"]',
      ),
    ).map((node) => node.textContent?.trim() ?? "");
    const proseTexts = Array.from(
      transcript.querySelectorAll(
        ".transcript-block-user, .transcript-block-assistant",
      ),
    ).map((node) => node.textContent?.trim() ?? "");
    const surface = getComputedStyle(transcript).backgroundColor;
    const userBlock = transcript.querySelector(".transcript-block-user");
    const userBg = userBlock
      ? getComputedStyle(userBlock).backgroundColor
      : null;
    const prose = transcript.querySelector(
      ".transcript-block-user, .transcript-block-assistant",
    );
    const activity = transcript.querySelector(".transcript-block-auxiliary");
    const proseRect = prose?.getBoundingClientRect();
    return {
      headings,
      toolLabels,
      labels: [...labels].sort(),
      proseTexts,
      surface,
      userBg,
      proseLeft: proseRect ? Math.round(proseRect.left) : null,
      indented:
        proseRect && activity
          ? activity.getBoundingClientRect().left > proseRect.left
          : false,
    };
  });

for (const [label, width] of [
  ["desktop", 1280],
  ["mobile", 600],
] as const) {
  test(`live tool turn matches the reloaded conversation at ${label} width`, async ({
    page,
    request,
  }) => {
    await seedSessions(request, 1);
    await page.setViewportSize({ width, height: 800 });
    // Hold the messages refetch that follows the turn so the live draft stays
    // rendered long enough to capture its hierarchy.
    let holdMessages = false;
    await page.route("**/messages*", async (route) => {
      if (holdMessages) {
        await new Promise((resolve) => setTimeout(resolve, 2500));
      }
      await route.continue();
    });
    await page.goto("/#token=e2e-secret");
    const composer = page.getByLabel("Message", { exact: true });
    holdMessages = true;
    await composer.fill("//tool echo hello");
    await composer.press("Enter");

    // The live draft renders the tool call and result directly under the
    // transcript (persisted ones always sit inside an article). The final
    // reply step is empty but carries generation details, so those appearing
    // twice (first step + final step) signal the whole turn has streamed.
    await expect(page.locator(".transcript > details")).toHaveCount(2);
    await expect(
      page.getByTitle("Generation details", { exact: true }),
    ).toHaveCount(2);
    const live = await captureTranscriptHierarchy(page);
    // The optimistic user message already carries the user band.
    expect(live.userBg).toBeTruthy();
    expect(live.userBg).not.toBe("rgba(0, 0, 0, 0)");
    expect(live.userBg).not.toBe(live.surface);

    // The delayed refetch lets the turn settle into persisted messages: the
    // optimistic user message reconciles with the stored one in place.
    await expect(page.locator(".transcript > details")).toHaveCount(0);
    const reconciled = await captureTranscriptHierarchy(page);
    expect(reconciled.userBg).toBe(live.userBg);
    holdMessages = false;

    await page.reload();
    await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
    // Wait for the persisted transcript to load before capturing.
    await expect(
      page.getByTitle("Tool", { exact: true }).first(),
    ).toBeVisible();
    await expect(
      page.getByTitle("Generation details", { exact: true }),
    ).toHaveCount(2);
    await expect(page.locator(".transcript > details")).toHaveCount(0);
    const persisted = await captureTranscriptHierarchy(page);

    expect(persisted).toEqual(live);
    // The band stays visible on the reloaded persisted message too.
    expect(persisted.userBg).toBe(live.userBg);

    // Legibility at this width: no horizontal overflow and a visible chevron.
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth > window.innerWidth,
      ),
    ).toBe(false);
    await expect(
      page.locator(".transcript-disclosure .transcript-chevron").first(),
    ).toBeVisible();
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
    surface: getComputedStyle(document.documentElement).getPropertyValue(
      "--chat-surface",
    ),
  }));
  expect(palette.name).toBeUndefined();
  expect(palette.surface.trim()).toBe("#fff");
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
      await composer.fill("//think palette contrast");
      await page.keyboard.press("Enter");
      await expect(
        page.locator(".transcript-block-assistant").filter({
          hasText: "palette contrast",
        }),
      ).toBeVisible();
      await composer.fill("//tool echo palette");
      await page.keyboard.press("Enter");
      // The result row starts collapsed; open it so the scan covers its output.
      const resultDisclosure = page
        .getByTitle("Tool result", { exact: true })
        .first();
      await expect(resultDisclosure).toBeVisible();
      await resultDisclosure.click();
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
