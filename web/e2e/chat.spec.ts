import { expect, test } from "@playwright/test";

import { resetSessions, seedAgent, seedSession } from "./helpers";

let activeAgent: { id: string; name: string };

test.beforeEach(async ({ request }) => {
  await resetSessions(request);
  activeAgent = await seedAgent(request);
});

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

  await composer.fill("//think private\nsecond line");
  await page.keyboard.press("Enter");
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
    page.getByRole("alert").filter({ hasText: "backend_error" }),
  ).toBeVisible();

  await composer.fill("//slow");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("button", { name: "Stop" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("button", { name: "Stop" })).toBeVisible();
  await page.getByRole("button", { name: "Stop" }).click();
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
  await page.getByRole("button", { name: "Save" }).click();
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
  await page.getByRole("button", { name: "Save" }).click();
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
  await expect(page.getByText(name, { exact: true })).toBeVisible();

  await page.getByRole("link", { name: "Agents" }).click();
  await page.getByRole("button", { name: "Create agent" }).click();
  await page.getByLabel("Name").fill(`Attached ${name}`);
  await page.getByLabel(new RegExp(name)).check();
  await page.getByRole("button", { name: "Save" }).click();
  await expect(
    page.getByRole("textbox", { name: "Name", exact: true }),
  ).toHaveValue(`Attached ${name}`);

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
  const skillRow = page.locator(".skill-row").filter({ hasText: name });
  await skillRow.getByRole("button", { name: "Edit" }).click();
  await page.getByLabel("Markdown instructions").fill("# Updated instructions");
  await page.getByRole("button", { name: "Save" }).click();
  await skillRow.getByRole("button", { name: "Delete" }).click();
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
  await page.getByLabel(new RegExp(name)).uncheck();
  await page.getByRole("button", { name: "Save" }).click();
  await page.getByRole("link", { name: "Skills" }).click();
  await page
    .locator(".skill-row")
    .filter({ hasText: name })
    .getByRole("button", { name: "Delete" })
    .click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Delete" })
    .click();
  await expect(page.getByText(name, { exact: true })).toHaveCount(0);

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
