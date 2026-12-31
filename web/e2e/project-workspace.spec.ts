import { type APIRequestContext, expect, test } from "@playwright/test";
import { AUTH, seedAgent } from "./helpers";

async function createProject(
  request: APIRequestContext,
  name: string,
  allTabs = false,
) {
  const info = await (await request.get("/v1/info")).json();
  const collection = `/v1/workspaces/${info.active_workspace_id}/projects`;
  const response = await request.post(collection, {
    headers: AUTH,
    data: { name, ...(allTabs ? { directory: "openspec-fixture" } : {}) },
  });
  expect(response.ok()).toBeTruthy();
  const project: { id: string; name: string } = await response.json();
  const path = `${collection}/${project.id}`;
  if (allTabs) {
    const updated = await request.patch(path, {
      headers: { ...AUTH, "Content-Type": "application/merge-patch+json" },
      data: { board_enabled: true, openspec_enabled: true },
    });
    expect(updated.ok()).toBeTruthy();
  }
  return { ...project, path };
}

test("opens an empty project with all three tabs and restores its last visit", async ({
  page,
  request,
}) => {
  const project = await createProject(request, "Project with all tabs", true);
  const base = `/projects/${project.id}`;
  const sessionWrites: string[] = [];
  page.on("request", (call) => {
    if (
      call.method() === "POST" &&
      new URL(call.url()).pathname.startsWith("/v1/sessions")
    )
      sessionWrites.push(call.url());
  });
  await page.goto("/#token=e2e-secret");
  const sidebar = page.getByRole("navigation", {
    name: "Sessions",
    exact: true,
  });
  await sidebar.getByRole("link", { name: project.name, exact: true }).click();
  await expect(page).toHaveURL(new RegExp(`${base}/board$`));
  const tabs = page.getByRole("navigation", { name: "Project tabs" });
  await expect(tabs.getByRole("link")).toHaveText([
    "Board",
    "Sessions",
    "OpenSpec",
  ]);
  await expect(page.getByRole("heading", { name: "Backlog" })).toBeVisible();
  await tabs.getByRole("link", { name: "Sessions" }).click();
  await expect(
    page.getByRole("main").getByText("No sessions yet."),
  ).toBeVisible();
  await page.reload();
  await expect(tabs.getByRole("link", { name: "Sessions" })).toHaveAttribute(
    "aria-current",
    "page",
  );
  await sidebar
    .getByRole("link", { name: `Board for ${project.name}` })
    .click();
  await expect(page).toHaveURL(new RegExp(`${base}/board$`));

  await tabs.getByRole("link", { name: "OpenSpec" }).click();
  const main = page.getByRole("main");
  const currentChange = main
    .getByRole("region", { name: "Current" })
    .getByRole("link", { name: "add-greeting", exact: true });
  await currentChange.click();
  await expect(page).toHaveURL(
    new RegExp(`${base}/openspec/changes/add-greeting$`),
  );
  await main.getByRole("tab", { name: /Design/ }).click();
  await expect(main.getByText("Greet on startup.")).toBeVisible();
  const refreshed = page.waitForResponse(
    (response) => response.url().endsWith("/artifacts/design") && response.ok(),
  );
  await main.getByRole("button", { name: "Refresh" }).click();
  await refreshed;
  await expect(
    main.getByRole("button", { name: "Continue", exact: true }),
  ).toHaveCount(0);
  await page.reload();
  await expect(
    main.getByRole("heading", { name: "add-greeting" }),
  ).toBeVisible();
  await expect(main.getByText("Greet on startup.")).toBeVisible();
  await main.getByRole("link", { name: "old-change", exact: true }).click();
  const archived = new RegExp(
    `${base}/openspec/archive/2026-12-20-old-change$`,
  );
  await expect(page).toHaveURL(archived);
  await expect(
    main.getByRole("heading", { name: "Old proposal" }),
  ).toBeVisible();
  await expect(main.getByRole("heading", { name: "Actions" })).toHaveCount(0);
  await currentChange.click();
  await expect(
    main.getByRole("heading", { name: "add-greeting" }),
  ).toBeVisible();
  await page.goBack();
  await expect(page).toHaveURL(archived);
  await expect(
    main.getByRole("heading", { name: "Old proposal" }),
  ).toBeVisible();
  await page.goForward();
  await expect(
    main.getByRole("heading", { name: "add-greeting" }),
  ).toBeVisible();
  await sidebar.getByRole("link", { name: project.name, exact: true }).click();
  await expect(page).toHaveURL(new RegExp(`${base}/openspec$`));
  const longWord = "wide-cell-".repeat(80);
  await page.route("**/changes/add-greeting/artifacts/proposal", (route) =>
    route.fulfill({
      json: {
        path: "proposal.md",
        text: [
          "# Long artifact",
          "",
          `Long URL: https://example.test/${"segment-".repeat(60)}`,
          "",
          "| Left | Right |",
          "| --- | --- |",
          `| ${longWord} | done |`,
          "",
          "~~~text",
          `${"long-code-line-".repeat(80)}`,
          "~~~",
        ].join("\n"),
      },
    }),
  );
  await page.setViewportSize({ width: 390, height: 840 });
  await currentChange.click();
  const heading = main.getByRole("heading", { name: "Long artifact" });
  await expect(heading).toBeVisible();
  const reader = heading.locator(
    "xpath=ancestor::div[contains(@class,'openspec-reader')]",
  );
  const table = reader.locator(".markdown-table");
  const code = reader.locator(".code-block pre");
  await expect(table).toBeVisible();
  await expect(code).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  expect(
    await main.evaluate((element) => element.scrollWidth),
  ).toBeLessThanOrEqual(390);
  expect(
    await table.evaluate((element) => ({
      overflowX: getComputedStyle(element).overflowX,
      overflows: element.scrollWidth > element.clientWidth,
    })),
  ).toEqual({ overflowX: "auto", overflows: true });
  expect(
    await code.evaluate((element) => ({
      overflowX: getComputedStyle(element).overflowX,
      overflows: element.scrollWidth > element.clientWidth,
    })),
  ).toEqual({ overflowX: "auto", overflows: true });
  expect(sessionWrites).toEqual([]);
});

test("keeps Sessions independent of the mobile sidebar and opens project Settings", async ({
  page,
  request,
}) => {
  const project = await createProject(request, "Sessions-only project");
  const agent = await seedAgent(request);
  const created = await request.post("/v1/sessions", {
    headers: AUTH,
    data: {
      project_id: project.id,
      title: "Project conversation",
      agent_participants: [
        { agent_id: agent.id, display_name: "First-member" },
        { agent_id: agent.id, display_name: "Second-member" },
      ],
    },
  });
  expect(created.ok(), await created.text()).toBeTruthy();
  const base = `/projects/${project.id}`;
  await page.setViewportSize({ width: 390, height: 840 });
  await page.goto("/#token=e2e-secret");
  await page.goto("/#/projects");
  await expect(
    page
      .getByRole("main")
      .getByRole("heading", { name: "Projects", exact: true }),
  ).toBeVisible();
  const drawer = page.getByRole("button", { name: "Sessions", exact: true });
  const sidebar = page.getByRole("navigation", {
    name: "Sessions",
    exact: true,
  });
  await drawer.click();
  await expect(
    sidebar.getByRole("link", { name: `Board for ${project.name}` }),
  ).toHaveCount(0);
  await sidebar
    .getByRole("button", { name: `Collapse ${project.name}` })
    .click();
  await sidebar.getByRole("link", { name: project.name, exact: true }).click();
  await expect(drawer).toHaveAttribute("aria-expanded", "false");
  await expect(page).toHaveURL(new RegExp(`${base}/sessions$`));

  const tabs = page.getByRole("navigation", { name: "Project tabs" });
  await expect(tabs.getByRole("link")).toHaveText(["Sessions"]);
  const main = page.getByRole("main");
  const row = main.getByRole("row", { name: /Project conversation/ });
  await expect(row.getByRole("cell").nth(1).getByRole("link")).toHaveText([
    "First-member",
    "Second-member",
  ]);
  await drawer.click();
  await expect(
    sidebar.getByRole("button", { name: `Expand ${project.name}` }),
  ).toBeVisible();
  await sidebar
    .getByRole("searchbox", { name: "Filter sessions" })
    .fill("no matching session");
  await page.keyboard.press("Escape");
  await expect(drawer).toHaveAttribute("aria-expanded", "false");
  await expect(
    row.getByRole("link", { name: "Project conversation" }),
  ).toBeVisible();
  await expect(main.getByRole("link", { name: "New chat" })).toHaveAttribute(
    "href",
    `#/new/${project.id}`,
  );

  await main
    .getByRole("button", { name: `Project actions for ${project.name}` })
    .click();
  await page.getByRole("menuitem", { name: "Project settings" }).click();
  await expect(page).toHaveURL(new RegExp(`${base}$`));
  await page.goBack();
  await expect(row).toBeVisible();
  await page.goto(`/#${base}/openspec`);
  await expect(main.getByRole("alert")).toContainText(
    /OpenSpec support is unavailable/,
  );
});

test("closes the mobile drawer when opening Board or settings for a collapsed empty project", async ({
  page,
  request,
}) => {
  const project = await createProject(request, "Mobile empty project", true);
  const base = `/projects/${project.id}`;
  await page.setViewportSize({ width: 390, height: 840 });
  await page.goto("/#token=e2e-secret");
  await page.goto("/#/projects");
  await expect(
    page
      .getByRole("main")
      .getByRole("heading", { name: "Projects", exact: true }),
  ).toBeVisible();
  const drawer = page.getByRole("button", { name: "Sessions", exact: true });
  const sidebar = page.getByRole("navigation", {
    name: "Sessions",
    exact: true,
  });
  await drawer.click();
  await sidebar
    .getByRole("button", { name: `Collapse ${project.name}` })
    .click();
  await sidebar
    .getByRole("link", { name: `Board for ${project.name}` })
    .click();
  await expect(page).toHaveURL(new RegExp(`${base}/board$`));
  await expect(drawer).toHaveAttribute("aria-expanded", "false");
  await drawer.click();
  await expect(
    sidebar.getByRole("button", { name: `Expand ${project.name}` }),
  ).toBeVisible();
  await sidebar
    .getByRole("button", { name: `Project actions for ${project.name}` })
    .click();
  await page.getByRole("menuitem", { name: "Project settings" }).click();
  await expect(page).toHaveURL(new RegExp(`${base}$`));
  await expect(drawer).toHaveAttribute("aria-expanded", "false");
});
