import { expect, test } from "@playwright/test";

test("Skills selection follows keyboard, history and reload with an independent width", async ({
  page,
}) => {
  const skills = [
    {
      id: "skill-a",
      name: "Alpha",
      description: "First guide",
      body: "Alpha instructions",
      project_label: null,
    },
    {
      id: "skill-b",
      name: "Beta",
      description: "Second guide",
      body: "Beta instructions",
      project_label: null,
    },
  ];
  await page.route("**/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === "/v1/info") {
      await route.fulfill({
        json: {
          version: "1.0.0",
          implementation: "skills-layout-fixture",
          capabilities: [
            "sessions",
            "turns",
            "backends",
            "turn-events-resume",
            "skills",
          ],
          active_workspace_id: null,
        },
      });
    } else if (path === "/v1/sessions" && request.method() === "GET") {
      await route.fulfill({ json: { items: [], next_cursor: null } });
    } else if (path === "/v1/skills" && request.method() === "GET") {
      await route.fulfill({ json: { items: skills, next_cursor: null } });
    } else if (path.startsWith("/v1/skills/")) {
      const skill = skills.find((item) => path.endsWith(item.id));
      if (skill) await route.fulfill({ json: skill });
      else await route.fulfill({ status: 404, json: { title: "Not found" } });
    } else {
      await route.fulfill({ status: 404, json: { title: "Not found" } });
    }
  });

  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  await page.goto("/#/skills");

  const alpha = page.getByRole("link", { name: /Alpha Global/ });
  await alpha.focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/#\/skills\/managed\/skill-a$/);
  await expect(page.getByLabel("Name")).toHaveValue("Alpha");

  const beta = page.getByRole("link", { name: /Beta Global/ });
  await beta.focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/#\/skills\/managed\/skill-b$/);
  await expect(page.getByLabel("Name")).toHaveValue("Beta");
  await page.goBack();
  await expect(page).toHaveURL(/#\/skills\/managed\/skill-a$/);
  await expect(page.getByLabel("Name")).toHaveValue("Alpha");
  await page.goForward();
  await expect(page).toHaveURL(/#\/skills\/managed\/skill-b$/);
  await page.reload();
  await expect(page.getByLabel("Name")).toHaveValue("Beta");

  await page.evaluate(() =>
    localStorage.setItem("aodev.projectListWidth", "200"),
  );
  const separator = page.getByRole("separator", { name: "Resize Skill list" });
  await separator.focus();
  await page.keyboard.press("ArrowRight");
  const widths = await page.evaluate(() => ({
    skill: localStorage.getItem("aodev.skillListWidth"),
    project: localStorage.getItem("aodev.projectListWidth"),
  }));
  expect(widths.skill).not.toBeNull();
  expect(widths.project).toBe("200");
  await separator.focus();
  await page.keyboard.press("Home");
  expect(
    await page.evaluate(() => localStorage.getItem("aodev.skillListWidth")),
  ).toBeNull();
});
