import { AxeBuilder } from "@axe-core/playwright";
import { expect, type Locator, test } from "@playwright/test";

import { AUTH, resetSessions, seedSession, seedSessions } from "./helpers";

test.beforeEach(async ({ request }) => {
  await resetSessions(request);
});

test("layout metrics at 1280x800", async ({ page, request }) => {
  const info = await (await request.get("/v1/info", { headers: AUTH })).json();
  const projectResponse = await request.post(
    `/v1/workspaces/${info.active_workspace_id}/projects`,
    {
      headers: AUTH,
      data: {
        name: `Sidebar density ${Date.now()}`,
        directory: null,
      },
    },
  );
  expect(projectResponse.ok()).toBeTruthy();
  const project = await projectResponse.json();
  const ids: string[] = [];
  for (let i = 0; i < 16; i += 1) {
    const response = await request.post("/v1/sessions", {
      headers: AUTH,
      data: { backend_id: "conformance", project_id: project.id },
    });
    expect(response.ok()).toBeTruthy();
    ids.push((await response.json()).id);
  }
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  // Open the newest conversation directly: sidebar rows, page header, composer.
  await page.goto(`/#/sessions/${ids[ids.length - 1]}`);
  await expect(page.getByLabel("Message", { exact: true })).toBeVisible();
  await expect(page.locator(".session-row")).toHaveCount(16);
  await expect(page.getByRole("heading", { name: project.name })).toBeVisible();

  const metrics = await page.evaluate(() => {
    const round = (n: number) => Math.round(n * 100) / 100;
    const rows = Array.from(
      document.querySelectorAll<HTMLElement>(".session-row"),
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
    const sendButton = rect(".composer-actions .chat-action-icon");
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

  const firstRowLink = page.locator(".session-open").first();
  await firstRowLink.focus();
  await expect(firstRowLink).toBeFocused();
  await page.setViewportSize({ width: 600, height: 800 });
  await page.getByRole("button", { name: "Sessions" }).click();
  await expect(page.locator("nav.sidebar")).toHaveClass(/\bopen\b/);
  await expect(page.locator(".session-open").first()).toBeVisible();
  await page.locator(".session-open").first().focus();
  await expect(page.locator(".session-open").first()).toBeFocused();
});

test("composer actions stay top-aligned as the draft expands", async ({
  page,
  request,
}) => {
  await seedSession(request);
  await page.goto("/#token=e2e-secret");
  const field = page.getByRole("textbox", { name: "Message", exact: true });
  const send = page.getByRole("button", { name: "Send", exact: true });
  const branch = page.getByRole("button", { name: "Send in new branch" });
  await expect(field).toBeFocused();
  await expect(send).toBeVisible();
  await expect(branch).toBeVisible();

  const rootFontSize = await page.evaluate(() =>
    parseFloat(getComputedStyle(document.documentElement).fontSize),
  );
  const bounds = async (locator: Locator) => {
    const box = await locator.boundingBox();
    if (!box) throw new Error(`Missing bounds for ${locator}`);
    return box;
  };
  const restingActions = await Promise.all([bounds(send), bounds(branch)]);
  for (const state of ["resting", "multiline", "resized"]) {
    const fieldBox = await bounds(field);
    const [sendBox, branchBox] = await Promise.all([send, branch].map(bounds));
    expect
      .soft(sendBox.x - fieldBox.x - fieldBox.width, `${state} field gap`)
      .toBeCloseTo(0.75 * rootFontSize, 1);
    for (const [index, box] of [sendBox, branchBox].entries()) {
      expect
        .soft(box.y - fieldBox.y, `${state} action ${index + 1} top offset`)
        .toBeCloseTo(0, 1);
      expect(box.width).toBe(restingActions[index]?.width);
      expect(box.height).toBe(restingActions[index]?.height);
    }

    if (state === "resting") {
      await field.fill("First line\nSecond line\nThird line");
      await expect
        .poll(async () => (await bounds(field)).height)
        .toBeGreaterThan(fieldBox.height);
    } else if (state === "multiline") {
      const x = fieldBox.x + fieldBox.width - 4;
      const y = fieldBox.y + fieldBox.height - 4;
      await page.mouse.move(x, y);
      await page.mouse.down();
      await page.mouse.move(x, y + 48, { steps: 4 });
      await page.mouse.up();
      await expect
        .poll(async () => (await bounds(field)).height)
        .toBeGreaterThan(fieldBox.height);
    }
  }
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
    const transcriptRect = transcript.getBoundingClientRect();
    let previousBottom = transcriptRect.top;
    const blockSpacing = Array.from(
      transcript.querySelectorAll(
        ".transcript-message > :is(.transcript-author-heading, .transcript-block)",
      ),
      (block) => {
        const rect = block.getBoundingClientRect();
        const spacing = {
          gap: Math.round((rect.top - previousBottom) * 100) / 100,
          indent: Math.round((rect.left - transcriptRect.left) * 100) / 100,
        };
        previousBottom = rect.bottom;
        return spacing;
      },
    );
    return {
      headings,
      toolLabels,
      labels,
      proseTexts,
      surface,
      userBg,
      blockSpacing,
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
    const { promise: historyRequested, resolve: markHistoryRequested } =
      Promise.withResolvers<void>();
    const { promise: historyGate, resolve: releaseHistory } =
      Promise.withResolvers<void>();
    let holdHistory = false;
    await page.route("**/messages*", async (route) => {
      if (holdHistory) {
        markHistoryRequested();
        await historyGate;
      }
      await route.continue();
    });
    await page.goto("/#token=e2e-secret");
    await expect(page.getByText("No messages yet.")).toBeVisible();
    const composer = page.getByLabel("Message", { exact: true });
    let live: Awaited<ReturnType<typeof captureTranscriptHierarchy>>;
    try {
      holdHistory = true;
      await composer.fill("//tool echo hello");
      await composer.press("Enter");
      // The terminal event has requested history, and the pending fetch
      // keeps the complete streamed turn available for this capture.
      await expect(
        page.getByTitle("Generation details", { exact: true }),
      ).toHaveCount(2);
      await expect(page.getByTitle("Tool", { exact: true })).toHaveCount(1);
      await expect(page.getByTitle("Tool result", { exact: true })).toHaveCount(
        1,
      );
      await historyRequested;
      live = await captureTranscriptHierarchy(page);
    } finally {
      holdHistory = false;
      releaseHistory();
    }
    // The optimistic user message already carries the user band.
    expect(live.userBg).toBeTruthy();
    expect(live.userBg).not.toBe("rgba(0, 0, 0, 0)");
    expect(live.userBg).not.toBe(live.surface);

    await expect(page.getByText("Assistant reply completed.")).toBeAttached();
    const reconciled = await captureTranscriptHierarchy(page);
    expect(reconciled).toEqual(live);

    await page.reload();
    await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
    // Wait for the persisted transcript to load before capturing.
    await expect(
      page.getByTitle("Tool", { exact: true }).first(),
    ).toBeVisible();
    await expect(
      page.getByTitle("Generation details", { exact: true }),
    ).toHaveCount(2);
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

/**
 * Capture one turn's ordered blocks and relative geometry.
 *
 * Every measured position is relative to the transcript surface so captures at
 * different scroll offsets remain comparable while the page auto-scrolls.
 */
const captureTurnGeometry = (page: import("@playwright/test").Page) =>
  page.evaluate(() => {
    const round = (value: number) => Math.round(value * 10) / 10;
    const transcript = document.querySelector(".transcript");
    if (!transcript) throw new Error("missing transcript");
    const transcriptRect = transcript.getBoundingClientRect();
    const blocks: {
      kind: string;
      text: string;
      paragraphs?: string[];
      left: number;
      top: number;
      bottom: number;
      gap: number;
    }[] = [];
    let previousBottom: number | null = null;
    for (const article of Array.from(
      transcript.querySelectorAll(".transcript-message"),
    )) {
      for (const node of Array.from(article.children)) {
        const heading = node.classList.contains("transcript-author-heading");
        const block = node.classList.contains("transcript-block");
        if (!heading && !block) continue;
        const rect = node.getBoundingClientRect();
        if (rect.height === 0) continue;
        const gap =
          previousBottom === null ? 0 : round(rect.top - previousBottom);
        previousBottom = rect.bottom;
        const geometry = {
          left: round(rect.left - transcriptRect.left),
          top: round(rect.top - transcriptRect.top),
          bottom: round(rect.bottom - transcriptRect.top),
          gap,
          text: node.textContent?.trim() ?? "",
        };
        if (heading) {
          blocks.push({ kind: "heading", ...geometry });
        } else if (node.classList.contains("transcript-block-user")) {
          blocks.push({ kind: "user", ...geometry });
        } else if (node.classList.contains("transcript-block-assistant")) {
          const paragraphs = Array.from(node.querySelectorAll("p"), (p) =>
            (p.textContent ?? "").trim(),
          );
          blocks.push({ kind: "prose", paragraphs, ...geometry });
        } else if (node.tagName === "DETAILS") {
          const title =
            node.querySelector(":scope > summary")?.getAttribute("title") ?? "";
          const kind =
            title === "Thinking"
              ? "thinking"
              : title === "Tool"
                ? "tool"
                : title === "Tool result"
                  ? "result"
                  : title === "Generation details"
                    ? "generation"
                    : "activity";
          blocks.push({ kind, ...geometry });
        } else {
          blocks.push({ kind: "activity", ...geometry });
        }
      }
    }
    return {
      blocks,
      paragraphTexts: Array.from(
        transcript.querySelectorAll(".transcript-block-assistant p"),
        (p) => (p.textContent ?? "").trim(),
      ),
      openDetails: transcript.querySelectorAll("details[open]").length,
    };
  });

const TRANSCRIPT_PARAGRAPHS = [
  "First paragraph assembled from two fragments and completed by the next delta.",
  "Second paragraph stays in the same text run.",
  "Prose after the Thinking row.",
  "Follow-up paragraph after the linked tool result.",
];

for (const [label, width] of [
  ["desktop", 1280],
  ["narrow", 600],
] as const) {
  test(`multi-paragraph live turn keeps its geometry when reconciled at ${label} width`, async ({
    page,
    request,
  }) => {
    await seedSessions(request, 1);
    await page.setViewportSize({ width, height: 800 });
    const { promise: historyRequested, resolve: markHistoryRequested } =
      Promise.withResolvers<void>();
    const { promise: historyGate, resolve: releaseHistory } =
      Promise.withResolvers<void>();
    let holdHistory = false;
    await page.route("**/messages*", async (route) => {
      if (holdHistory) {
        markHistoryRequested();
        await historyGate;
      }
      await route.continue();
    });
    await page.goto("/#token=e2e-secret");
    await expect(page.getByText("No messages yet.")).toBeVisible();
    const composer = page.getByLabel("Message", { exact: true });
    let live: Awaited<ReturnType<typeof captureTurnGeometry>>;
    let liveOpen: Awaited<ReturnType<typeof captureTurnGeometry>>;
    try {
      holdHistory = true;
      await composer.fill("//transcript-fixture");
      await composer.press("Enter");
      await expect(page.getByTitle("Thinking", { exact: true })).toHaveCount(1);
      await expect(page.getByTitle("Tool", { exact: true })).toHaveCount(1);
      await expect(page.getByTitle("Tool result", { exact: true })).toHaveCount(
        1,
      );
      await expect(
        page.getByTitle("Generation details", { exact: true }),
      ).toHaveCount(2);
      await expect(
        page.getByText(TRANSCRIPT_PARAGRAPHS[3], { exact: true }),
      ).toBeVisible();
      // The terminal event has requested history; holding that fetch keeps the
      // complete streamed turn available for the live capture.
      await historyRequested;
      await expect(page.locator(".transcript details[open]")).toHaveCount(0);
      live = await captureTurnGeometry(page);

      await page.locator(".transcript details").evaluateAll((nodes) => {
        for (const node of nodes) {
          if (node instanceof HTMLDetailsElement) node.open = true;
        }
      });
      liveOpen = await captureTurnGeometry(page);
    } finally {
      holdHistory = false;
      releaseHistory();
    }

    await expect(page.getByText("Assistant reply completed.")).toBeAttached();
    // React may reuse the same message nodes across reconciliation, so reset
    // disclosures explicitly before capturing the collapsed structure.
    await page.locator(".transcript details").evaluateAll((nodes) => {
      for (const node of nodes) {
        if (node instanceof HTMLDetailsElement) node.open = false;
      }
    });
    await expect(page.locator(".transcript details[open]")).toHaveCount(0);
    const reconciled = await captureTurnGeometry(page);
    expect(reconciled).toEqual(live);

    await page.locator(".transcript details").evaluateAll((nodes) => {
      for (const node of nodes) {
        if (node instanceof HTMLDetailsElement) node.open = true;
      }
    });
    const reconciledOpen = await captureTurnGeometry(page);
    expect(reconciledOpen).toEqual(liveOpen);

    // Paragraph count and text survive the in-place replacement.
    expect(live.paragraphTexts).toEqual(TRANSCRIPT_PARAGRAPHS);
    expect(reconciled.paragraphTexts).toEqual(TRANSCRIPT_PARAGRAPHS);
    const kinds = live.blocks.map((block) => block.kind);
    expect(kinds).toEqual([
      "user",
      "heading",
      "prose",
      "thinking",
      "prose",
      "tool",
      "generation",
      "result",
      "prose",
      "generation",
    ]);
    // Reasoning sits between prose runs, the call precedes its result, and the
    // follow-up prose comes after that result.
    const thinkingIndex = kinds.indexOf("thinking");
    expect(kinds.indexOf("prose")).toBeLessThan(thinkingIndex);
    expect(kinds.indexOf("prose", thinkingIndex + 1)).toBeGreaterThan(
      thinkingIndex,
    );
    expect(kinds.indexOf("tool")).toBeLessThan(kinds.indexOf("result"));
    expect(kinds.indexOf("result")).toBeLessThan(kinds.lastIndexOf("prose"));

    // Activity rows indent under the shared prose edge, and every block after
    // the first keeps a positive vertical gap.
    const proseLeft = live.blocks.find((block) => block.kind === "prose")?.left;
    expect(proseLeft).toBeDefined();
    for (const block of live.blocks.filter((block) =>
      ["thinking", "tool", "generation", "result"].includes(block.kind),
    )) {
      expect(block.left).toBeGreaterThan(proseLeft ?? 0);
    }
    for (const block of live.blocks.slice(1)) {
      expect(block.gap).toBeGreaterThan(0);
    }

    await page.reload();
    await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
    await expect(
      page.getByText(TRANSCRIPT_PARAGRAPHS[3], { exact: true }),
    ).toBeVisible();
    await expect(
      page.getByTitle("Generation details", { exact: true }),
    ).toHaveCount(2);
    const persisted = await captureTurnGeometry(page);
    expect(persisted).toEqual(live);
    expect(persisted.openDetails).toBe(0);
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
  const row = page.locator(".session-row").first();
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

test("wide Markdown tables scroll locally without widening the page", async ({
  page,
  request,
}) => {
  const { id } = await seedSession(request);
  const table = [
    "| Artifact | Owner | Status | Description | Verification |",
    "| --- | --- | --- | --- | --- |",
    "| specs/webui | platform | done | Rendering contract and scenarios | Unit tests |",
    "| web/components | platform | done | Shared GFM renderer wrapper | Vitest |",
  ].join("\n");
  await page.route(`**/v1/sessions/${id}/messages*`, (route) =>
    route.fulfill({
      json: {
        items: [
          {
            id: "table-message",
            role: "assistant",
            author: { kind: "agent", id: "agent-1" },
            content: [{ type: "text", text: table }],
          },
        ],
        next_cursor: null,
      },
    }),
  );

  await page.setViewportSize({ width: 600, height: 800 });
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  await page.goto(`/#/sessions/${id}`);
  const renderedTable = page.locator(".markdown-table table");
  await expect(renderedTable).toBeVisible();
  await expect(renderedTable.locator("th")).toHaveCount(5);

  const narrow = await page.evaluate(() => {
    const wrapper = document.querySelector<HTMLElement>(".markdown-table");
    return {
      clientWidth: wrapper?.clientWidth ?? 0,
      scrollWidth: wrapper?.scrollWidth ?? 0,
      pageOverflow: document.documentElement.scrollWidth > window.innerWidth,
    };
  });
  expect(narrow.scrollWidth).toBeGreaterThan(narrow.clientWidth);
  expect(narrow.pageOverflow).toBe(false);

  await page.setViewportSize({ width: 1280, height: 800 });
  await expect(renderedTable).toBeVisible();
  const wide = await page.evaluate(() => {
    const wrapper = document.querySelector<HTMLElement>(".markdown-table");
    const table = wrapper?.querySelector("table");
    return {
      wrapperWidth: wrapper?.getBoundingClientRect().width ?? 0,
      tableWidth: table?.getBoundingClientRect().width ?? 0,
    };
  });
  expect(wide.tableWidth).toBeCloseTo(wide.wrapperWidth, 0);
});
