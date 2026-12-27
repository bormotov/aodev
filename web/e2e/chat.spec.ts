import { expect, test } from "@playwright/test";

import { AUTH, resetSessions, seedAgent, seedSession } from "./helpers";

let activeAgent: { id: string; name: string };

test.beforeEach(async ({ request }) => {
  await resetSessions(request);
  activeAgent = await seedAgent(request);
});

test("session entry focuses the composer before the first keystroke", async ({
  page,
  request,
}) => {
  const session = await seedSession(request);
  // Mutation observers run before React's passive effects. Recording the active
  // element when the composer first appears proves route focus is applied during
  // the commit rather than after the destination has painted.
  await page.addInitScript(() => {
    (
      window as unknown as { composerFocusedAtInsertion: boolean | null }
    ).composerFocusedAtInsertion = null;
    const observer = new MutationObserver(() => {
      const composer = document.querySelector<HTMLElement>(
        'textarea[aria-label="Message"]',
      );
      if (!composer || document.activeElement !== composer) return;
      (
        window as unknown as { composerFocusedAtInsertion: boolean | null }
      ).composerFocusedAtInsertion = true;
      observer.disconnect();
    });
    observer.observe(document, { childList: true, subtree: true });
  });

  await page.goto("/#token=e2e-secret");
  const composer = page.getByLabel("Message", { exact: true });
  await expect(composer).toBeVisible();
  await expect
    .poll(() =>
      page.evaluate(
        () =>
          (window as unknown as { composerFocusedAtInsertion: boolean | null })
            .composerFocusedAtInsertion,
      ),
    )
    .toBe(true);
  expect(new URL(page.url()).hash).toBe(`#/sessions/${session.id}`);

  await page.keyboard.press("k");
  await expect(composer).toHaveValue("k");
});

test("the composer regains focus after a turn so typing continues", async ({
  page,
  request,
}) => {
  await seedSession(request);
  await page.goto("/#token=e2e-secret");
  const composer = page.getByLabel("Message", { exact: true });
  await expect(composer).toBeVisible();
  await page.keyboard.type("hello");
  await page.keyboard.press("Enter");
  await expect(composer).toBeDisabled();
  await expect(composer).toBeEnabled({ timeout: 15_000 });

  await page.keyboard.press("w");
  await expect(composer).toHaveValue("w");
});

for (const branching of [true, false]) {
  test(`Stop keeps Send's position ${branching ? "with" : "without"} branching`, async ({
    page,
    request,
  }) => {
    await seedSession(request);
    if (!branching) {
      await page.route("**/v1/info", async (route) => {
        const response = await route.fetch();
        const info = await response.json();
        await route.fulfill({
          response,
          json: {
            ...info,
            capabilities: info.capabilities.filter(
              (capability: string) => capability !== "session-branching",
            ),
          },
        });
      });
    }
    await page.goto("/#token=e2e-secret");
    const field = page.getByRole("textbox", { name: "Message", exact: true });
    const row = page.locator(".composer-input");
    const send = row.getByRole("button", { name: "Send", exact: true });
    const branch = row.getByRole("button", { name: "Send in new branch" });
    const stop = row.getByRole("button", { name: "Stop", exact: true });
    const measure = () =>
      row.evaluate((element) => {
        const field = element
          .querySelector("textarea")
          ?.getBoundingClientRect();
        const button = element.querySelector("button")?.getBoundingClientRect();
        if (!field || !button)
          throw new Error("Missing composer field or action");
        return {
          fieldWidth: field.width,
          fieldHeight: field.height,
          gap: button.left - field.right,
          button: button.toJSON(),
          unusedWidth: element.getBoundingClientRect().right - button.right,
        };
      });

    await expect(branch).toHaveCount(branching ? 1 : 0);
    await expect(send).toHaveAttribute("title", "Send");
    if (branching) {
      await expect(branch).toHaveAttribute("title", "Send in new branch");
    }
    await field.fill("//slow");
    const before = await measure();
    expect(before.unusedWidth > 0).toBe(branching);
    await field.press("Enter");
    await expect(stop).toBeVisible();
    await expect(row.getByRole("button")).toHaveCount(1);
    await expect(send).toHaveCount(0);
    await expect(branch).toHaveCount(0);
    await expect(field).toBeDisabled();
    expect
      .soft(await measure(), "composer geometry while waiting")
      .toEqual(before);

    await stop.click();
    await expect(field).toBeEnabled();
    await expect(send).toBeVisible();
    await expect(branch).toHaveCount(branching ? 1 : 0);
    expect(await measure(), "composer geometry after cancellation").toEqual(
      before,
    );
  });
}

test("session lifecycle and streaming recovery", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("alert")).toContainText("Unauthorized");
  await page.getByLabel("Token (optional)").fill("e2e-secret");
  await page.getByRole("button", { name: "Connect" }).click();

  // Empty database: the landing route opens the new-chat composer form.
  const create = page.getByRole("button", { name: "Create", exact: true });
  await page
    .getByRole("combobox", { name: "Agent" })
    .selectOption(activeAgent.id);
  await expect(create).toBeEnabled();
  await create.click();

  const composer = page.getByLabel("Message", { exact: true });
  await composer.fill("hello");
  await page.keyboard.press("Enter");
  await expect(page.getByText("hello", { exact: true })).toHaveCount(2);

  const restingHeight = (await composer.boundingBox())?.height ?? 0;
  await composer.fill("//think private\nsecond line");
  await expect
    .poll(async () => (await composer.boundingBox())?.height ?? 0)
    .toBeGreaterThan(restingHeight);
  await page.keyboard.press("Enter");
  await expect(composer).toHaveValue("");
  await expect
    .poll(async () => (await composer.boundingBox())?.height ?? 0)
    .toBeLessThanOrEqual(restingHeight + 2);
  const thinking = page
    .locator("details")
    .filter({ has: page.getByTitle("Thinking", { exact: true }) })
    .first();
  await expect(thinking).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Send", exact: true }),
  ).toBeVisible();
  await expect(thinking).not.toHaveAttribute("open", "");
  const thinkingControl = thinking.getByTitle("Thinking");
  await expect(thinkingControl).toHaveAccessibleName("Thinking");
  await expect(thinkingControl).toHaveText("");
  await expect(thinkingControl.locator(".transcript-chevron")).toBeVisible();
  await expect(thinkingControl).not.toHaveAttribute("data-pulsing");
  const lightbulb = thinkingControl.locator(".transcript-activity-icon");
  await expect(lightbulb).toHaveCSS("animation-name", "none");
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme, reducedMotion: "no-preference" });
    for (const palette of ["blue", "brown", "sand"]) {
      for (const open of [false, true]) {
        // Sample the existing disclosure without waiting for a live turn.
        const { resting, peak, trough } = await lightbulb.evaluate(
          (icon, { palette, open }) => {
            const summary = icon.closest("summary");
            const details = icon.closest("details");
            if (!summary || !details) throw new Error("Missing disclosure");
            const root = document.documentElement;
            const previousPalette = root.getAttribute("data-palette");
            root.setAttribute("data-palette", palette);
            details.open = open;
            const readStyle = () => {
              const { stroke, opacity, filter } = getComputedStyle(icon);
              return { stroke, opacity, filter };
            };
            try {
              const resting = readStyle();
              summary.setAttribute("data-pulsing", "true");
              const [pulse] = icon.getAnimations();
              if (
                !(pulse instanceof CSSAnimation) ||
                pulse.animationName !== "transcript-thinking-pulse"
              ) {
                throw new Error("Missing Thinking pulse");
              }
              pulse.pause();
              pulse.currentTime = 0;
              const peak = readStyle();
              pulse.currentTime = 1400;
              return { resting, peak, trough: readStyle() };
            } finally {
              summary.removeAttribute("data-pulsing");
              details.open = false;
              if (previousPalette === null) {
                root.removeAttribute("data-palette");
              } else {
                root.setAttribute("data-palette", previousPalette);
              }
            }
          },
          { palette, open },
        );
        expect(resting.filter).toBe("none");
        expect(peak.filter).toContain("drop-shadow(");
        expect(peak.opacity).toBe("1");
        expect(trough.opacity).toBe("0.65");
        expect(trough.stroke).toBe(resting.stroke);
        expect(trough.filter).toContain("rgba(0, 0, 0, 0)");
        if (!open) expect(peak.stroke).not.toBe(resting.stroke);
      }
    }
  }
  await page.emulateMedia({ colorScheme: null, reducedMotion: "reduce" });
  const reducedMotion = await lightbulb.evaluate((icon) => {
    const summary = icon.closest("summary");
    summary?.setAttribute("data-pulsing", "true");
    const { animationName, filter, opacity } = getComputedStyle(icon);
    summary?.removeAttribute("data-pulsing");
    return { animationName, filter, opacity };
  });
  expect(reducedMotion).toEqual({
    animationName: "none",
    filter: "none",
    opacity: "1",
  });
  await page.emulateMedia({ reducedMotion: null });
  const reasoning = thinking.locator(".transcript-reasoning");
  await expect(reasoning).toBeHidden();
  await thinkingControl.click();
  await expect(reasoning).toBeVisible();
  await expect(reasoning).toHaveText("private second line");
  await expect(reasoning).toHaveCSS("white-space", "pre-wrap");
  // The generation label reports more than the backend id: the model and the
  // token usage the stub reports (finish_reason is covered by the data-level
  // tests in py/ — the label shows backend, model and usage). Generation
  // details start collapsed, so open them before reading the metadata.
  const generationDetails = page
    .getByTitle("Generation details", { exact: true })
    .first();
  await expect(generationDetails).toBeVisible();
  await expect(generationDetails).toHaveAccessibleName("Generation details");
  await expect(generationDetails).toHaveText("");
  await generationDetails.press("Enter");
  await expect(
    page
      .locator("article small")
      .filter({
        hasText:
          "conformance · stub-1 · stop · 12 input tokens · 24 output tokens",
      })
      .first(),
  ).toBeVisible();

  await composer.fill("//tool echo hello");
  await page.keyboard.press("Enter");
  await expect(page.getByTitle("Tool", { exact: true }).first()).toBeVisible();

  await composer.fill("//fail");
  await page.keyboard.press("Enter");
  await expect(
    page.getByRole("alert").filter({
      hasText: "The inference backend could not complete the request.",
    }),
  ).toBeVisible();

  await composer.fill("//slow");
  await page.keyboard.press("Enter");
  const stop = page.getByRole("button", { name: "Stop" });
  await expect(stop).toBeVisible();
  await expect(stop).toHaveAttribute("title", "Stop");
  await expect(stop.locator("svg")).toBeVisible();
  for (const appearance of [
    { width: 375, height: 800, colorScheme: "light" as const },
    { width: 1280, height: 800, colorScheme: "dark" as const },
  ]) {
    await page.setViewportSize({
      width: appearance.width,
      height: appearance.height,
    });
    await page.emulateMedia({ colorScheme: appearance.colorScheme });
    const geometry = await stop.evaluate((button) => {
      const buttonRect = button.getBoundingClientRect();
      const textarea = button
        .closest(".composer-input")
        ?.querySelector("textarea");
      if (!textarea) throw new Error("Composer textarea not found");
      const textareaRect = textarea.getBoundingClientRect();
      const danger = getComputedStyle(document.documentElement)
        .getPropertyValue("--danger")
        .trim();
      const colorProbe = document.createElement("span");
      colorProbe.style.color = danger;
      document.documentElement.append(colorProbe);
      const dangerColor = getComputedStyle(colorProbe).color;
      colorProbe.remove();
      return {
        buttonHeight: buttonRect.height,
        textareaHeight: textareaRect.height,
        fitsViewport: buttonRect.right <= window.innerWidth,
        buttonColor: getComputedStyle(button).color,
        dangerColor,
      };
    });
    expect(
      Math.abs(geometry.buttonHeight - geometry.textareaHeight),
    ).toBeLessThanOrEqual(2);
    expect(geometry.fitsViewport).toBe(true);
    expect(geometry.buttonColor).toBe(geometry.dangerColor);
  }
  await page.reload();
  const reloadedStop = page.getByRole("button", { name: "Stop" });
  await expect(reloadedStop).toBeVisible();
  await expect(reloadedStop).toHaveAttribute("title", "Stop");
  await expect(reloadedStop.locator("svg")).toBeVisible();
  await reloadedStop.click();
  await expect(
    page.getByRole("paragraph").filter({ hasText: "Turn cancelled." }),
  ).toBeVisible();

  // Rename via the inline title editor in the conversation header.
  await page.locator("h1 button").click();
  await page.locator("h1 input").fill("Named session");
  await page.keyboard.press("Enter");
  await expect(page.locator("h1 button")).toHaveText("Named session");

  // Delete via the header overflow menu and the in-page confirmation dialog.
  await page.getByRole("button", { name: "More actions", exact: true }).click();
  await page.getByRole("menuitem", { name: "Delete" }).click();
  await page.getByRole("button", { name: "Delete" }).click();
  await expect(page.getByText("No sessions yet.")).toBeVisible();
});

test("keeps each failed attempt inline after retry, success, and reload", async ({
  page,
  request,
}) => {
  await seedSession(request);
  await page.goto("/#token=e2e-secret");
  const composer = page.getByLabel("Message", { exact: true });
  await expect(composer).toBeVisible();

  for (const expectedCount of [1, 2]) {
    await composer.fill("//fail");
    await page.keyboard.press("Enter");
    await expect(
      page.getByRole("alert").filter({
        hasText: "The inference backend could not complete the request.",
      }),
    ).toHaveCount(expectedCount);
    await expect(composer).toBeEnabled();
  }

  await composer.fill("retry succeeds");
  await page.keyboard.press("Enter");
  const reply = page
    .locator("article")
    .filter({ hasText: "retry succeeds" })
    .last();
  await expect(reply).toBeVisible();
  await expect(composer).toBeEnabled({ timeout: 15_000 });
  await expect(
    page.getByRole("alert").filter({
      hasText: "The inference backend could not complete the request.",
    }),
  ).toHaveCount(2);

  await page.reload();
  const restoredReply = page
    .locator("article")
    .filter({ hasText: "retry succeeds" })
    .last();
  const failures = page.getByRole("alert").filter({
    hasText: "The inference backend could not complete the request.",
  });
  await expect(restoredReply).toBeVisible();
  await expect(failures).toHaveCount(2);
  const failureBeforeReply = await failures
    .nth(1)
    .evaluate(
      (node, target) =>
        Boolean(
          node.compareDocumentPosition(target) &
            Node.DOCUMENT_POSITION_FOLLOWING,
        ),
      await restoredReply.elementHandle(),
    );
  expect(failureBeforeReply).toBe(true);
});

test("manages an agent and refreshes settings on existing sessions", async ({
  page,
}) => {
  const unique = `Managed ${Date.now()}`;
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  await page.getByRole("link", { name: "Agents" }).click();
  await page.getByRole("button", { name: "Create agent" }).click();
  await page.getByLabel("Name").fill(unique);
  await page.getByLabel("System prompt").fill("original prompt");
  await page.getByLabel("Maximum steps").fill("3");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(
    page.getByRole("textbox", { name: "Name", exact: true }),
  ).toHaveValue(unique);

  await page.getByRole("link", { name: "New chat" }).click();
  await expect(page).toHaveURL(/#\/new$/);
  await page
    .getByRole("combobox", { name: "Agent" })
    .selectOption({ label: unique });
  await page.getByRole("button", { name: "Create", exact: true }).click();
  await expect(page.getByLabel("Message", { exact: true })).toBeVisible();
  const oldUrl = page.url();
  await page.getByRole("button", { name: "More actions", exact: true }).click();
  await page.getByRole("menuitem", { name: "Details" }).click();
  await expect(page.getByText("original prompt")).toBeVisible();
  await page.keyboard.press("Escape");

  await page.getByRole("link", { name: "Agents" }).click();
  await page.getByRole("link", { name: new RegExp(unique) }).click();
  await page.getByLabel("System prompt").fill("updated prompt");
  await page.getByLabel("Maximum steps").fill("5");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await page.getByRole("link", { name: "New chat" }).click();
  await expect(page).toHaveURL(/#\/new$/);
  await page.getByRole("button", { name: "Create", exact: true }).click();
  await page.getByRole("button", { name: "More actions", exact: true }).click();
  await page.getByRole("menuitem", { name: "Details" }).click();
  await expect(page.getByText("updated prompt")).toBeVisible();
  await page.keyboard.press("Escape");

  await page.getByRole("link", { name: "Agents" }).click();
  await page.getByRole("link", { name: new RegExp(unique) }).click();
  await page.getByRole("button", { name: "Archive", exact: true }).click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Archive", exact: true })
    .click();
  await expect(
    page.getByRole("link", { name: new RegExp(unique) }),
  ).toContainText("Archived");
  await page.goto(oldUrl);
  await page.getByRole("button", { name: "More actions", exact: true }).click();
  await page.getByRole("menuitem", { name: "Details" }).click();
  await expect(page.getByText("updated prompt")).toBeVisible();
});

test("manages Skills and refreshes attached values in existing sessions", async ({
  page,
}) => {
  const name = `Skill ${Date.now()}`;
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  await page.getByRole("link", { name: "Skills" }).click();
  await page.getByRole("button", { name: "Create Skill" }).click();
  await page.getByLabel("Name").fill(name);
  await page.getByLabel("Description").fill("Instructions used by sessions");
  await page
    .getByLabel("Markdown instructions")
    .fill("# Original instructions\n\nKeep the source instructions clear.");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("heading", { name, exact: true })).toBeVisible();

  await page.getByRole("link", { name: "Agents" }).click();
  await page.getByRole("button", { name: "Create agent" }).click();
  await page.getByLabel("Name").fill(`Attached ${name}`);
  await expect(page.getByRole("button", { name: "Save" })).toBeEnabled();
  await page.getByLabel(new RegExp(name)).check();
  await page.getByRole("button", { name: "Save" }).click();
  await expect(
    page.getByRole("textbox", { name: "Name", exact: true }),
  ).toHaveValue(`Attached ${name}`);
  const agentSkill = page.getByRole("switch", { name: `${name} Agent value` });
  const resetSkill = page.getByRole("button", {
    name: `Reset ${name} Agent value`,
  });
  await expect(agentSkill).toBeChecked();
  await agentSkill.press("Space");
  await expect(agentSkill).not.toBeChecked();
  await expect(agentSkill).toBeEnabled();
  await agentSkill.press("Space");
  await expect(agentSkill).toBeChecked();
  await expect(resetSkill).toBeEnabled();

  await page.getByRole("link", { name: "New chat" }).click();
  await expect(page).toHaveURL(/#\/new$/);
  await page
    .getByRole("combobox", { name: "Agent" })
    .selectOption({ label: `Attached ${name}` });
  await page.getByRole("button", { name: "Create", exact: true }).click();
  await expect(page.getByLabel("Message", { exact: true })).toBeVisible();
  const originalUrl = page.url();
  await page.getByRole("button", { name: "More actions", exact: true }).click();
  await page.getByRole("menuitem", { name: "Details" }).click();
  const attachedSkill = page.locator(".session-skill").filter({
    has: page.getByText(name, { exact: true }),
  });
  const skillSummary = attachedSkill.locator("summary");
  await expect(skillSummary).toBeVisible();
  await skillSummary.focus();
  await page.keyboard.press("Space");
  await expect(attachedSkill).toHaveAttribute("open", "");
  await expect(page.getByText("Original instructions")).toBeVisible();
  await page.keyboard.press("Escape");

  await page.getByRole("link", { name: "Skills" }).click();
  await page.getByRole("link", { name: new RegExp(name) }).click();
  await page.getByLabel("Markdown instructions").fill("# Updated instructions");
  await page.getByRole("button", { name: "Save" }).click();
  await page
    .locator(".skill-detail")
    .getByRole("button", { name: "Delete", exact: true })
    .click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Delete" })
    .click();
  await expect(page.getByText(/including archived agents/)).toBeVisible();

  await page.goto(originalUrl);
  await page.getByRole("button", { name: "More actions", exact: true }).click();
  await page.getByRole("menuitem", { name: "Details" }).click();
  await expect(skillSummary).toBeVisible();
  await skillSummary.focus();
  await page.keyboard.press("Space");
  await expect(page.getByText("Updated instructions")).toBeVisible();
  await page.keyboard.press("Escape");

  await page.getByRole("link", { name: "Agents" }).click();
  await page
    .getByRole("link", { name: new RegExp(`Attached ${name}`) })
    .click();
  await resetSkill.click();
  await expect(resetSkill).toBeHidden();
  await page.getByRole("link", { name: "Skills" }).click();
  await page.getByRole("link", { name: new RegExp(name) }).click();
  await page
    .locator(".skill-detail")
    .getByRole("button", { name: "Delete", exact: true })
    .click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Delete" })
    .click();
  await expect(page.getByRole("link", { name: new RegExp(name) })).toHaveCount(
    0,
  );

  await page.goto(originalUrl);
  await page.getByRole("button", { name: "More actions", exact: true }).click();
  await page.getByRole("menuitem", { name: "Details" }).click();
  await expect(page.getByRole("dialog", { name: "Details" })).toBeVisible();
  await expect(attachedSkill).toHaveCount(0);

  await page.setViewportSize({ width: 600, height: 800 });
  await page.goto("/#/agents");
  const menu = page.getByRole("button", { name: "Sessions" });
  await menu.click();
  await page
    .getByRole("navigation")
    .getByRole("link", { name: "Skills" })
    .click();
  await expect(page.locator(".sidebar")).not.toHaveClass(/\bopen\b/);
  await expect(
    page.getByRole("heading", { name: "Skills", exact: true }),
  ).toBeFocused();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
});

test("composer is focused by default", async ({ page, request }) => {
  await seedSession(request);
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  // Landing resolves to the newest session, whose composer is auto-focused.
  await page.goto("/#");
  await expect(page.getByLabel("Message", { exact: true })).toBeFocused();
});

test("pauses a live chat and returns through the new messages divider", async ({
  page,
  request,
}) => {
  const { id } = await seedSession(request);
  const sessionPath = `/v1/sessions/${id}`;
  const streamPath = `${sessionPath}/turns/scroll-test/events`;
  await page.route(`**${sessionPath}`, async (route) => {
    const response = await route.fetch();
    await route.fulfill({
      response,
      json: { ...(await response.json()), active_turn_id: "scroll-test" },
    });
  });
  await page.route(`**${sessionPath}/messages`, async (route) => {
    await route.fulfill({
      json: {
        items: Array.from({ length: 36 }, (_, index) => ({
          id: `history-${index}`,
          role: "user",
          author: { kind: "human", id: "reader" },
          content: [{ type: "text", text: `History message ${index}` }],
        })),
        next_cursor: null,
      },
    });
  });
  await page.addInitScript((eventsPath) => {
    const original = window.fetch.bind(window);
    window.fetch = (input, init) => {
      const url = new URL(
        input instanceof Request ? input.url : input,
        location.href,
      );
      if (url.pathname !== eventsPath) return original(input, init);
      let sequence = 0;
      const encoder = new TextEncoder();
      const body = new ReadableStream({
        start(controller) {
          window.addEventListener("test-chat-delta", (event) => {
            if (!(event instanceof CustomEvent)) return;
            const data = JSON.stringify({
              type: "model.delta",
              step: 1,
              part: "text",
              text: event.detail,
            });
            controller.enqueue(
              encoder.encode(`id: ${++sequence}\ndata: ${data}\n\n`),
            );
          });
          document.documentElement.dataset.chatScrollStream = "ready";
        },
      });
      return Promise.resolve(
        new Response(body, {
          headers: { "Content-Type": "text/event-stream" },
        }),
      );
    };
  }, streamPath);
  await page.goto("/#token=e2e-secret");
  const pane = page.getByRole("region", { name: "Chat transcript" });
  const divider = pane.getByText("New messages", { exact: true });
  const enabled = page.getByText("Auto-scroll on", { exact: true });
  const paused = page.getByText("Auto-scroll paused", { exact: true });
  const jumpToNew = page.getByRole("button", { name: "Jump to new messages" });
  const jumpToEnd = page.getByRole("button", { name: "Jump to end of chat" });
  const position = () => pane.evaluate((node) => node.scrollTop);
  const remaining = () =>
    pane.evaluate((node) =>
      Math.round(node.scrollHeight - node.clientHeight - node.scrollTop),
    );
  const sendDelta = (text: string) =>
    page.evaluate(
      (detail) =>
        window.dispatchEvent(new CustomEvent("test-chat-delta", { detail })),
      text,
    );

  await expect(page.locator("html")).toHaveAttribute(
    "data-chat-scroll-stream",
    "ready",
  );
  await expect(pane.getByText("History message 35")).toBeInViewport();
  await expect.poll(remaining).toBe(0);
  await expect(enabled).toHaveCount(1);

  await sendDelta("Start of reply");
  await expect(pane.getByText("Start of reply")).toBeInViewport();
  await pane.hover();
  await page.mouse.wheel(0, -480);
  await expect(jumpToNew).toBeVisible();
  await expect(paused).toHaveCount(1);
  const readingPosition = await position();
  expect(await remaining()).toBeGreaterThan(0);
  await sendDelta(
    `\n\n${"A new paragraph in the live reply.\n\n".repeat(45)}A streamed checkpoint`,
  );
  await expect(pane.getByText("A streamed checkpoint")).toHaveCount(1);
  expect(await position()).toBe(readingPosition);

  for (const [width, colorScheme] of [
    [1280, "light"],
    [390, "dark"],
  ] as const) {
    await page.setViewportSize({ width, height: 720 });
    await page.emulateMedia({ colorScheme });
    const region = await pane.boundingBox();
    const arrow = await jumpToNew.boundingBox();
    if (!region || !arrow)
      throw new Error("Missing chat viewport or down arrow");
    expect(arrow.x).toBeGreaterThanOrEqual(region.x);
    expect(arrow.x - region.x).toBeLessThan(24);
    expect(
      region.y + region.height - arrow.y - arrow.height,
    ).toBeGreaterThanOrEqual(0);
    expect(region.y + region.height - arrow.y - arrow.height).toBeLessThan(24);
    await expect(paused).toBeAttached();
  }

  await pane.focus();
  await page.keyboard.press("Tab");
  await expect(jumpToNew).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(divider).toBeInViewport();
  await expect(jumpToEnd).toBeFocused();
  expect(await remaining()).toBeGreaterThan(0);
  const dividerPosition = await position();
  await sendDelta("\n\nOutput continues while paused");
  await expect(pane.getByText("Output continues while paused")).toBeAttached();
  expect(await position()).toBe(dividerPosition);

  await page.keyboard.press("Enter");
  await expect(jumpToEnd).toHaveCount(0);
  await expect(divider).toHaveCount(0);
  await expect(enabled).toHaveCount(1);
  await expect(pane).toBeFocused();
  await sendDelta("\n\nOutput after resuming");
  await expect(pane.getByText("Output after resuming")).toBeInViewport();
  await expect.poll(remaining).toBe(0);

  await page.keyboard.press("PageUp");
  await expect(jumpToNew).toBeVisible();
  await page.keyboard.press("End");
  await expect(enabled).toHaveCount(1);
  await expect(divider).toHaveCount(0);
});

test("resumes on the first arrow press when the newest content fits", async ({
  page,
  request,
}) => {
  const { id } = await seedSession(request);
  await page.route(`**/v1/sessions/${id}/messages`, async (route) => {
    await route.fulfill({
      json: {
        items: Array.from({ length: 36 }, (_, index) => ({
          id: `history-${index}`,
          role: "user",
          author: { kind: "human", id: "reader" },
          content: [{ type: "text", text: `Settled message ${index}` }],
        })),
        next_cursor: null,
      },
    });
  });
  await page.goto("/#token=e2e-secret");
  const pane = page.getByRole("region", { name: "Chat transcript" });
  await expect(pane.getByText("Settled message 35")).toBeInViewport();
  await pane.focus();
  await page.keyboard.press("PageUp");
  const jump = page.getByRole("button", { name: "Jump to new messages" });
  await expect(jump).toBeVisible();
  await jump.click();
  await expect(jump).toHaveCount(0);
  await expect(pane.getByText("New messages", { exact: true })).toHaveCount(0);
  await expect(page.getByText("Auto-scroll on", { exact: true })).toHaveCount(
    1,
  );
  await expect
    .poll(() =>
      pane.evaluate((node) =>
        Math.round(node.scrollHeight - node.clientHeight - node.scrollTop),
      ),
    )
    .toBe(0);
  await expect(pane.getByText("Settled message 35")).toBeInViewport();
});

test("navigating to a session from the list", async ({ page, request }) => {
  await seedSession(request);
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  await page.getByRole("link", { name: /Untitled/ }).click();
  await expect(page.url()).toContain("/sessions/");
});

test("shows 'No sessions yet' when database is empty", async ({ page }) => {
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  await page.goto("/#");
  await expect(page.getByText("No sessions yet.")).toBeVisible();
});

test("selects session roles in New chat by keyboard and recovers from a rejected role", async ({
  page,
  request,
}) => {
  const suffix = Date.now();
  const extraName = `Session role ${suffix}`;
  const inheritedName = `Inherited role ${suffix}`;
  const extraRole = await (
    await request.post("/v2/roles", {
      headers: AUTH,
      data: { name: extraName },
    })
  ).json();
  const inherited = await (
    await request.post("/v2/roles", {
      headers: AUTH,
      data: { name: inheritedName },
    })
  ).json();
  const agent = await seedAgent(request);
  const assigned = await request.patch(`/v2/agents/${agent.id}`, {
    headers: { ...AUTH, "Content-Type": "application/merge-patch+json" },
    data: { settings: { role_id: inherited.id } },
  });
  expect(assigned.ok()).toBeTruthy();

  await page.goto("/#token=e2e-secret");
  await page.getByRole("link", { name: "New chat" }).click();
  await page.getByRole("combobox", { name: "Agent" }).selectOption(agent.id);
  const picker = page.getByRole("group", { name: "Agent role in this chat" });
  await expect(picker.getByText(`Role: ${inheritedName}`)).toBeVisible();
  await expect(
    picker.getByRole("checkbox", { name: inheritedName }),
  ).toHaveCount(0);
  const extra = picker.getByRole("checkbox", { name: extraName });
  await extra.focus();
  await page.keyboard.press("Space");
  await expect(extra).toBeChecked();

  for (const width of [390, 1280]) {
    await page.setViewportSize({ width, height: 800 });
    await expect(picker).toBeVisible();
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    ).toBe(true);
  }

  const archived = await request.post(`/v1/roles/${extraRole.id}/archive`, {
    headers: AUTH,
  });
  expect(archived.ok()).toBeTruthy();
  await page.getByRole("button", { name: "Create", exact: true }).click();
  await expect(page.getByText("Role archived")).toBeVisible();
  await expect(page).toHaveURL(/#\/new$/);
  await expect(page.getByRole("checkbox", { name: extraName })).toHaveCount(0);

  await page.getByRole("button", { name: "Create", exact: true }).click();
  await expect(page.getByLabel("Message", { exact: true })).toBeVisible();
});
