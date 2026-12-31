import { expect, type Page, test } from "@playwright/test";

import { AUTH } from "./helpers";

async function seedOpenSpecProject(
  request: import("@playwright/test").APIRequestContext,
) {
  const info = await (await request.get("/v1/info", { headers: AUTH })).json();
  expect(info.capabilities).toContain("openspec");
  const workspace = info.active_workspace_id;
  const collection = `/v1/workspaces/${workspace}/projects`;
  const created = await request.post(collection, {
    headers: AUTH,
    data: {
      name: `OpenSpec panel ${Date.now()}`,
      directory: "openspec-fixture",
    },
  });
  expect(created.ok()).toBeTruthy();
  const project = await created.json();
  const path = `${collection}/${project.id}`;
  const enabled = await request.patch(path, {
    headers: { ...AUTH, "Content-Type": "application/merge-patch+json" },
    data: { openspec_enabled: true },
  });
  expect(enabled.ok()).toBeTruthy();
  const sessionResponse = await request.post("/v1/sessions", {
    headers: AUTH,
    data: { backend_id: "conformance", project_id: project.id },
  });
  expect(sessionResponse.ok()).toBeTruthy();
  const session = await sessionResponse.json();
  return { project, projectPath: path, session };
}

test("opens the OpenSpec tab, selects a change, and starts an action", async ({
  page,
  request,
}) => {
  const { session } = await seedOpenSpecProject(request);

  await page.goto("/#token=e2e-secret");
  await page.goto(`/#/sessions/${session.id}`);
  await page.getByRole("button", { name: "Open panel" }).click();
  await page.getByRole("tab", { name: "OpenSpec" }).click();
  await expect(page).toHaveURL(/\/panel\/openspec$/);

  const panel = page.getByRole("tabpanel");
  const change = panel
    .locator(".openspec-changes")
    .getByRole("button", { name: "add-greeting" });
  await expect(change).toBeVisible();
  await change.focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/panel\/openspec\/changes\/add-greeting$/);
  await expect(
    panel.getByRole("heading", { name: "add-greeting" }),
  ).toBeVisible();
  await expect(panel.getByText("First step")).toHaveCount(0);
  await panel.getByRole("tab", { name: /Tasks/ }).click();
  await expect(panel.getByText("First step")).toBeVisible();

  await panel.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByText("/opsx-continue add-greeting")).toBeVisible();

  await page.reload();
  await expect(page.getByRole("tab", { name: "OpenSpec" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await expect(
    page.getByRole("tabpanel").getByRole("heading", { name: "add-greeting" }),
  ).toBeVisible();
});

test("uses buttons by keyboard, copies, refreshes, archives, submits once and retains chat context", async ({
  page,
  request,
}) => {
  const { project, projectPath, session } = await seedOpenSpecProject(request);
  await page.context().grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto("/#token=e2e-secret");
  await page.goto(`/#/sessions/${session.id}`);
  const composer = page.getByRole("textbox", { name: "Message", exact: true });
  await composer.fill("Keep this draft");
  await page.getByRole("button", { name: "Open panel" }).click();
  await page.getByRole("tab", { name: "OpenSpec" }).click();
  const panel = page.getByRole("tabpanel");

  const change = panel
    .locator(".openspec-changes")
    .getByRole("button", { name: "add-greeting" });
  await expect(change).toBeVisible();
  await change.focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/panel\/openspec\/changes\/add-greeting$/);
  await expect(
    panel.getByRole("heading", { name: "add-greeting" }),
  ).toBeVisible();

  const continueButton = panel.getByRole("button", { name: "Continue" });
  await expect(continueButton).toHaveText("");
  await expect(continueButton).toHaveAttribute(
    "title",
    "Continue: /opsx-continue add-greeting",
  );
  await expect(continueButton.locator(".material-symbol")).toBeVisible();
  const archiveAction = panel.getByRole("button", {
    name: "Archive",
    exact: true,
  });
  await expect(archiveAction).toBeDisabled();
  await expect(archiveAction).toHaveAttribute(
    "title",
    /Unavailable: No command template named opsx-archive\./,
  );
  await expect(
    panel.getByText(/No command template named opsx-archive/),
  ).toBeVisible();

  const back = panel.getByRole("button", { name: "All changes" });
  await back.focus();
  await expect(back).toBeFocused();
  await page.keyboard.press("Tab");
  const refresh = panel.getByRole("button", { name: "Refresh" });
  await expect(refresh).toBeFocused();
  await page.keyboard.press("Tab");
  const copy = panel.getByRole("button", { name: "Copy change link" });
  await expect(copy).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(panel.getByText("Change link copied.")).toBeVisible();
  const copied = await page.evaluate(() => navigator.clipboard.readText());
  expect(copied).toContain(
    `#/sessions/${session.id}/panel/openspec/changes/add-greeting`,
  );

  await refresh.focus();
  const refreshed = page.waitForResponse(
    (response) =>
      response.url().includes("/artifacts/proposal") && response.ok(),
  );
  await page.keyboard.press("Enter");
  await refreshed;

  await back.focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/panel\/openspec$/);
  await expect(panel.locator(".openspec-list")).toBeFocused();

  const archived = panel.getByRole("button", { name: /old-change/ });
  await expect(archived).toHaveAttribute(
    "title",
    "2026-12-20-old-change — created 2026-12-09",
  );
  await archived.focus();
  await page.keyboard.press("Enter");
  await expect(
    panel.getByRole("heading", { name: "2026-12-20-old-change" }),
  ).toBeVisible();
  await expect(panel.getByText("Old proposal")).toBeVisible();
  await expect(panel.getByRole("heading", { name: "Actions" })).toHaveCount(0);
  await expect(panel.getByRole("button", { name: "Continue" })).toHaveCount(0);
  await panel.getByRole("button", { name: "All changes" }).focus();
  await page.keyboard.press("Enter");
  await expect(
    panel
      .locator(".openspec-changes")
      .getByRole("button", { name: "add-greeting" }),
  ).toBeVisible();

  await panel
    .locator(".openspec-changes")
    .getByRole("button", { name: "add-greeting" })
    .focus();
  await page.keyboard.press("Enter");
  await expect(
    panel.getByRole("heading", { name: "add-greeting" }),
  ).toBeVisible();

  const turnPosts: string[] = [];
  page.on("request", (call) => {
    if (
      call.method() === "POST" &&
      new URL(call.url()).pathname.endsWith(`/sessions/${session.id}/turns`)
    )
      turnPosts.push(call.url());
  });
  let releaseEvents = () => {};
  const gate = new Promise<void>((resolve) => {
    releaseEvents = resolve;
  });
  let holdEvents = true;
  const eventsPattern = `**/v1/sessions/${session.id}/turns/*/events`;
  await page.route(eventsPattern, async (route) => {
    if (holdEvents) await gate;
    await route.continue().catch(() => {});
  });
  await panel.getByRole("button", { name: "Continue" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("button", { name: "Stop" })).toBeVisible();
  await expect(composer).toHaveValue("Keep this draft");
  await expect(page.getByText("/opsx-continue add-greeting")).toHaveCount(1);
  expect(turnPosts).toHaveLength(1);
  releaseEvents();
  holdEvents = false;
  await page.unroute(eventsPattern);
  await expect(composer).toBeEnabled();
  await expect(composer).toHaveValue("Keep this draft");

  await panel.getByRole("button", { name: "All changes" }).focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/panel\/openspec$/);
  const refreshedState = page.waitForResponse((response) => {
    return (
      response.request().method() === "GET" &&
      new URL(response.url()).pathname.endsWith(
        `/projects/${project.id}/openspec`,
      ) &&
      response.ok()
    );
  });
  await request.patch(projectPath, {
    headers: { ...AUTH, "Content-Type": "application/merge-patch+json" },
    data: { openspec_enabled: false },
  });
  await request.patch(projectPath, {
    headers: { ...AUTH, "Content-Type": "application/merge-patch+json" },
    data: { openspec_enabled: true },
  });
  await refreshedState;
  await expect(
    panel
      .locator(".openspec-changes")
      .getByRole("button", { name: "add-greeting" }),
  ).toBeVisible();
});

function observeChatSubmissions(page: Page) {
  const submissions: string[] = [];
  page.on("request", (request) => {
    const path = new URL(request.url()).pathname;
    if (
      request.method() === "POST" &&
      /\/sessions(?:\/[^/]+\/(?:turns|messages|commands|inputs)(?:\/.*)?)?$/.test(
        path,
      )
    ) {
      submissions.push(path);
    }
  });
  return submissions;
}

test("restores an exact project archive delta through reload and browser history", async ({
  page,
  request,
}) => {
  const { project } = await seedOpenSpecProject(request);
  const submissions = observeChatSubmissions(page);
  const base = `/#/projects/${project.id}/openspec/archive`;
  const first = "2026-12-20-add-greeting";
  const later = "2026-12-22-add-greeting";
  const delta = `${base}/${first}/specs/welcome`;
  const design = `${base}/${later}/design`;

  await page.goto("/#token=e2e-secret");
  await page.goto(delta);
  const navigator = page.getByRole("complementary", { name: "Changes" });
  const firstRow = navigator.getByTitle(`${first} — created 2026-12-05`);
  const laterRow = navigator.getByTitle(`${later} — created 2026-12-07`);
  const welcome = page.getByRole("heading", { name: "Welcome delta" });
  await expect(welcome).toBeVisible();
  await expect(firstRow).toHaveAttribute("aria-current", "true");
  await expect(
    page.getByRole("button", { name: "welcome", exact: true }),
  ).toHaveAttribute("aria-pressed", "true");

  await page.reload();
  await expect(page).toHaveURL(delta);
  await expect(welcome).toBeVisible();

  await laterRow.click();
  await expect(page).toHaveURL(`${base}/${later}`);
  await expect(laterRow).toHaveAttribute("aria-current", "true");
  await page.getByRole("tab", { name: /Design/ }).click();
  await expect(page).toHaveURL(design);
  await expect(
    page.getByRole("heading", { name: "Later greeting design" }),
  ).toBeVisible();

  await page.goBack();
  await expect(page).toHaveURL(`${base}/${later}`);
  await page.goBack();
  await expect(page).toHaveURL(delta);
  await expect(firstRow).toHaveAttribute("aria-current", "true");
  await expect(welcome).toBeVisible();
  await page.goForward();
  await expect(page).toHaveURL(`${base}/${later}`);
  await page.goForward();
  await expect(page).toHaveURL(design);
  await expect(laterRow).toHaveAttribute("aria-current", "true");
  await expect(
    page.getByRole("heading", { name: "Later greeting design" }),
  ).toBeVisible();
  expect(submissions).toEqual([]);
});

test("restores panel Tasks sections and dismisses the panel without submitting a turn", async ({
  page,
  request,
}) => {
  const { session } = await seedOpenSpecProject(request);
  const submissions = observeChatSubmissions(page);
  const chat = `/#/sessions/${session.id}`;
  const tasks = `${chat}/panel/openspec/changes/add-greeting/tasks`;
  const unicode = `${tasks}/${encodeURIComponent("Проверка")}`;

  await page.goto("/#token=e2e-secret");
  await page.goto(unicode);
  const panel = page.getByRole("tabpanel", { name: "OpenSpec" });
  const sections = panel.getByRole("navigation", { name: "Sections" });
  const verification = sections.getByRole("link", { name: "Проверка" });
  const implementation = sections.getByRole("link", { name: "1. Implement" });
  await expect(verification).toHaveAttribute("aria-current", "location");
  await expect(
    panel.getByRole("heading", { name: "Проверка" }),
  ).toBeInViewport();
  await page.reload();
  await expect(page).toHaveURL(unicode);
  await expect(verification).toHaveAttribute("aria-current", "location");

  const composer = page.getByRole("textbox", { name: "Message", exact: true });
  await composer.fill("Draft before section navigation");
  await implementation.focus();
  await expect(implementation).toBeFocused();
  await implementation.press("Enter");
  await expect(page).toHaveURL(`${tasks}/1`);
  await expect(implementation).toHaveAttribute("aria-current", "location");
  await expect(
    panel.getByRole("heading", { name: "1. Implement" }),
  ).toBeInViewport();
  await page.goBack();
  await expect(page).toHaveURL(unicode);
  await expect(verification).toHaveAttribute("aria-current", "location");
  await page.goForward();
  await expect(page).toHaveURL(`${tasks}/1`);
  await expect(implementation).toHaveAttribute("aria-current", "location");

  await page.locator(".session-panel-close").click();
  await expect(page).toHaveURL(chat);
  await expect(panel).toHaveCount(0);
  await expect(composer).toHaveValue("Draft before section navigation");
  expect(submissions).toEqual([]);
});
