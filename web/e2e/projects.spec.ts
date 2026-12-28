import { expect, test } from "@playwright/test";

test("manages a project, starts a project chat, and groups the sidebar", async ({
  page,
}) => {
  let created = false;
  let projectName = "Research";
  let projectDirectory: string | null = "notes";
  await page.route("**/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    if (path === "/v1/info") {
      await route.fulfill({
        json: {
          version: "1.0.0",
          implementation: "project-fixture",
          capabilities: [
            "sessions",
            "turns",
            "backends",
            "turn-events-resume",
            "agents",
            "projects",
          ],
          active_workspace_id: "workspace-fixture",
        },
      });
    } else if (path === "/v1/agents" && request.method() === "GET") {
      await route.fulfill({
        json: {
          items: [{ id: "agent-1", name: "Helper", archived: false }],
          next_cursor: null,
        },
      });
    } else if (
      path === "/v1/workspaces/workspace-fixture/projects" &&
      request.method() === "GET"
    ) {
      await route.fulfill({
        json: {
          items: created
            ? [
                {
                  id: "project-1",
                  name: projectName,
                  directory: projectDirectory,
                },
              ]
            : [],
          next_cursor: null,
        },
      });
    } else if (
      path === "/v1/workspaces/workspace-fixture/projects" &&
      request.method() === "POST"
    ) {
      const body = request.postDataJSON() as {
        name: string;
        directory?: string | null;
      };
      projectName = body.name;
      projectDirectory = body.directory ?? null;
      created = true;
      await route.fulfill({
        status: 201,
        json: {
          id: "project-1",
          name: projectName,
          directory: projectDirectory,
        },
      });
    } else if (path === "/v1/workspaces/workspace-fixture/projects/project-1") {
      await route.fulfill({
        json: {
          id: "project-1",
          name: projectName,
          directory: projectDirectory,
        },
      });
    } else if (path === "/v1/sessions" && request.method() === "GET") {
      await route.fulfill({
        json: {
          items: created
            ? [
                {
                  id: "session-1",
                  title: "",
                  created_at: "2026-01-01T00:00:00Z",
                  updated_at: "2026-01-01T00:00:00Z",
                  message_count: 0,
                  participants: [
                    { kind: "agent", id: "agent-1", label: "Helper" },
                  ],
                  agent_id: "agent-1",
                  project_id: "project-1",
                  active_turn_id: null,
                },
              ]
            : [],
          next_cursor: null,
        },
      });
    } else if (path === "/v1/sessions" && request.method() === "POST") {
      const body = request.postDataJSON() as {
        agent_id: string;
        project_id?: string;
      };
      expect(body).toEqual({ agent_id: "agent-1", project_id: "project-1" });
      await route.fulfill({ status: 201, json: { id: "session-1" } });
    } else if (path === "/v1/sessions/session-1") {
      await route.fulfill({
        json: {
          id: "session-1",
          title: "Research chat",
          created_at: "2026-01-01T00:00:00Z",
          updated_at: "2026-01-01T00:00:00Z",
          message_count: 0,
          participants: [{ kind: "agent", id: "agent-1", label: "Helper" }],
          agent_id: "agent-1",
          project_id: "project-1",
          active_turn_id: null,
        },
      });
    } else if (path.endsWith("/messages")) {
      await route.fulfill({ json: { items: [], next_cursor: null } });
    } else if (path === "/v1/backends") {
      await route.fulfill({
        json: { backends: [{ id: "stub", kind: "stub" }] },
      });
    } else {
      await route.fulfill({ status: 404, json: { title: "Not found" } });
    }
  });

  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sessions" })).toBeVisible();
  await page.getByRole("button", { name: "Sessions", exact: true }).click();
  const projectsLink = page.getByRole("link", { name: "Projects" });
  await expect(projectsLink).toBeVisible();
  await projectsLink.click();
  await expect(
    page.getByRole("heading", { name: "Projects", exact: true }),
  ).toBeFocused();

  await page.getByRole("button", { name: "Create project" }).click();
  await page.getByLabel("Project name").fill(projectName);
  await page
    .getByLabel("Workspace-relative directory (optional)")
    .fill("notes");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(
    page.getByRole("main").getByRole("link", { name: "Research", exact: true }),
  ).toBeVisible();
  await expect(page).toHaveURL(/#\/projects\/project-1$/);
  await page.goBack();
  await expect(page).toHaveURL(/#\/projects$/);
  await expect(
    page.getByText("Select a project from the list to see its settings."),
  ).toBeVisible();
  await page.goForward();
  await expect(page).toHaveURL(/#\/projects\/project-1$/);
  await expect(page.getByLabel("Project name")).toHaveValue("Research");
  await page.reload();
  await expect(page.getByLabel("Project name")).toHaveValue("Research");
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.evaluate(() =>
    localStorage.setItem("aodev.skillListWidth", "200"),
  );
  const projectSeparator = page.getByRole("separator", {
    name: "Resize project list",
  });
  await projectSeparator.focus();
  await page.keyboard.press("ArrowRight");
  expect(
    await page.evaluate(() => localStorage.getItem("aodev.projectListWidth")),
  ).not.toBeNull();
  expect(
    await page.evaluate(() => localStorage.getItem("aodev.skillListWidth")),
  ).toBe("200");
  await projectSeparator.focus();
  await page.keyboard.press("Home");
  expect(
    await page.evaluate(() => localStorage.getItem("aodev.projectListWidth")),
  ).toBeNull();
  await page.setViewportSize({ width: 390, height: 844 });

  await page.getByRole("button", { name: "Sessions", exact: true }).click();
  await page.getByRole("link", { name: "New chat" }).click();
  await page.getByLabel("Agent").selectOption("agent-1");
  await page
    .getByRole("combobox", { name: "Project", exact: true })
    .selectOption("project-1");
  await page.getByRole("button", { name: "Create", exact: true }).click();
  await expect(page.getByLabel("Message", { exact: true })).toBeVisible();
  await expect(page.getByTitle("Project", { exact: true })).toHaveText(
    "Research",
  );

  await page.getByRole("button", { name: "Sessions", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Research", exact: true }),
  ).toBeVisible();
  await expect(page.getByRole("link", { name: /Untitled/ })).toBeVisible();
  const projectChat = page.getByRole("link", {
    name: "New session in Research",
  });
  await expect(projectChat).toHaveAttribute("href", "#/new/project-1");
  await projectChat.click();
  await expect(
    page.getByRole("combobox", { name: "Project", exact: true }),
  ).toHaveValue("project-1");
});
