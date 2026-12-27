import { expect, test } from "@playwright/test";
import { AUTH, seedAgent } from "./helpers";

test("role reset restores inheritance without moving the switch", async ({
  page,
}) => {
  await page.setViewportSize({ width: 600, height: 900 });
  await page.goto("/#token=e2e-secret");
  await page.getByRole("link", { name: "Roles", exact: true }).click();
  await page.getByRole("button", { name: "Create role" }).click();
  await page
    .getByRole("textbox", { name: "Role name" })
    .fill(`Review ${Date.now()}`);
  await page
    .getByRole("region", { name: "Role details" })
    .getByRole("button", { name: "Create role" })
    .click();

  const inherited = page.getByRole("switch", {
    name: "System information System defaults",
  });
  const current = page.getByRole("switch", {
    name: "System information Role value",
  });
  const reset = page.getByRole("button", {
    name: "Reset System information Role value",
  });
  const track = page
    .locator(".ui-switch")
    .filter({ has: current })
    .locator(".ui-switch-track");
  await expect(inherited).toBeDisabled();
  await expect(reset).toBeHidden();
  const initialValue = await inherited.isChecked();
  await expect(current).toBeChecked({ checked: initialValue });
  const initialX = (await track.boundingBox())?.x;

  await current.focus();
  await page.keyboard.press("Space");
  await expect(current).toBeChecked({ checked: !initialValue });
  await expect(reset).toBeVisible();
  await reset.click();

  await expect(current).toBeChecked({ checked: initialValue });
  await expect(reset).toBeHidden();
  expect((await track.boundingBox())?.x).toBe(initialX);

  const proposal = page.getByRole("switch", {
    name: "Propose change plans Role value",
  });
  const resetProposal = page.getByRole("button", {
    name: "Reset Propose change plans Role value",
  });
  await expect(proposal).not.toBeChecked();
  await proposal.focus();
  await page.keyboard.press("Space");
  await expect(proposal).toBeChecked();
  await expect(current).toBeChecked({ checked: initialValue });
  await resetProposal.click();
  await expect(proposal).not.toBeChecked();
  await expect(resetProposal).toBeHidden();

  await page.setViewportSize({ width: 1280, height: 900 });
  const actions = page.locator(".final-actions-container").filter({
    has: page.getByRole("button", { name: "Archive role" }),
  });
  const save = actions.getByRole("button", { name: "Save role" });
  const archive = actions.getByRole("button", { name: "Archive role" });
  const duplicate = actions.getByRole("button", { name: "Duplicate" });
  const more = actions.getByRole("button", { name: "More actions" });
  await actions.evaluate((element) => {
    element.style.width = "300px";
  });
  await expect(save.locator(".compact-action-label")).toBeHidden();
  await expect(duplicate).toBeVisible();
  await expect(more).toBeHidden();
  await actions.evaluate((element) => {
    element.style.width = "210px";
  });
  await expect(save).toBeVisible();
  await expect(archive).toBeVisible();
  await expect(duplicate).toBeHidden();
  await more.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("menuitem", { name: "Duplicate" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(more).toBeFocused();
  await actions.evaluate((element) => {
    element.style.width = "100%";
  });
  await expect(save.locator(".compact-action-label")).toBeVisible();
});

test("Agents list and detail render at desktop and narrow widths in both themes", async ({
  page,
  request,
}, testInfo) => {
  const name = `Visual ${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
  const agent = await seedAgent(request, name);
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();

  for (const width of [1280, 600]) {
    await page.setViewportSize({ width, height: 900 });
    for (const colorScheme of ["light", "dark"] as const) {
      await page.emulateMedia({ colorScheme });
      await page.goto("/#/agents");
      await expect(page.locator(".sidebar")).not.toHaveClass(/\bopen\b/);
      if (width === 600) {
        await page.waitForFunction(
          () =>
            (document.querySelector(".sidebar")?.getBoundingClientRect()
              .right ?? 1) <= 0,
        );
      }
      const row = page.getByRole("link", { name: new RegExp(agent.name) });
      await expect(row).toBeVisible();
      await row.click();
      await expect(page).toHaveURL(new RegExp(`#/agents/${agent.id}$`));
      await expect(
        page.getByRole("textbox", { name: "Name", exact: true }),
      ).toHaveValue(agent.name);
      await expect(row).toHaveAttribute("aria-current", "true");
      if (width === 600) {
        const list = await page.locator(".backend-list-pane").boundingBox();
        const detail = await page.locator(".backend-detail-pane").boundingBox();
        expect(list).not.toBeNull();
        expect(detail).not.toBeNull();
        expect(list?.y ?? 0).toBeLessThan(detail?.y ?? 0);
        await expect(
          page.getByRole("separator", { name: "Resize agent list" }),
        ).toBeHidden();
      }
      await page.screenshot({
        path: testInfo.outputPath(`agents-${width}-${colorScheme}.png`),
        fullPage: true,
      });
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth > window.innerWidth,
      );
      expect(overflow).toBe(false);
      await page.goto("/#/new");
      await expect(page.locator(".sidebar")).not.toHaveClass(/\bopen\b/);
      if (width === 600) {
        await page.waitForFunction(
          () =>
            (document.querySelector(".sidebar")?.getBoundingClientRect()
              .right ?? 1) <= 0,
        );
      }
      await expect(page.getByLabel("Agent")).toBeVisible();
      await expect(page.getByRole("option", { name: agent.name })).toHaveCount(
        1,
      );
      await page.screenshot({
        path: testInfo.outputPath(`new-chat-${width}-${colorScheme}.png`),
        fullPage: true,
      });
    }
  }
});

test("Agents selection follows keyboard, history and reload with an independent width", async ({
  page,
  request,
}) => {
  const first = await seedAgent(request, `Keyboard ${Date.now()}-A`);
  const second = await seedAgent(request, `Keyboard ${Date.now()}-B`);
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  await page.goto("/#/agents");

  const firstRow = page.getByRole("link", { name: new RegExp(first.name) });
  await firstRow.focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(new RegExp(`#/agents/${first.id}$`));
  await expect(
    page.getByRole("textbox", { name: "Name", exact: true }),
  ).toHaveValue(first.name);

  const secondRow = page.getByRole("link", { name: new RegExp(second.name) });
  await secondRow.focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(new RegExp(`#/agents/${second.id}$`));
  await expect(
    page.getByRole("textbox", { name: "Name", exact: true }),
  ).toHaveValue(second.name);

  await page.goBack();
  await expect(page).toHaveURL(new RegExp(`#/agents/${first.id}$`));
  await expect(
    page.getByRole("textbox", { name: "Name", exact: true }),
  ).toHaveValue(first.name);
  await page.goForward();
  await expect(page).toHaveURL(new RegExp(`#/agents/${second.id}$`));
  await expect(
    page.getByRole("textbox", { name: "Name", exact: true }),
  ).toHaveValue(second.name);
  await page.reload();
  await expect(
    page.getByRole("textbox", { name: "Name", exact: true }),
  ).toHaveValue(second.name);

  await page.evaluate(() =>
    localStorage.setItem("aodev.integrationListWidth", "200"),
  );
  const separator = page.getByRole("separator", { name: "Resize agent list" });
  await separator.focus();
  await page.keyboard.press("ArrowRight");
  const widths = await page.evaluate(() => ({
    agent: localStorage.getItem("aodev.agentListWidth"),
    backend: localStorage.getItem("aodev.backendListWidth"),
    integration: localStorage.getItem("aodev.integrationListWidth"),
  }));
  expect(Number(widths.agent)).toBeGreaterThan(0);
  expect(widths.backend).toBeNull();
  expect(widths.integration).toBe("200");

  await page.reload();
  await expect(page.locator(".backends-layout")).toBeVisible();
  await expect
    .poll(() =>
      page.evaluate(() => {
        const layout = document.querySelector(
          ".backends-layout",
        ) as HTMLElement | null;
        return Number.parseInt(
          layout?.style.getPropertyValue("--backend-list-width") ?? "",
          10,
        );
      }),
    )
    .toBe(Number(widths.agent));
});

test("Agent create inherits the role's memory read and clears the other permissions", async ({
  page,
  request,
}) => {
  const roleResponse = await request.post("/v2/roles", {
    headers: AUTH,
    data: {
      name: `Memory role ${Date.now()}`,
      overrides: { tools: { memory_read: false } },
    },
  });
  expect(roleResponse.status()).toBe(201);
  const role = (await roleResponse.json()) as { id: string };
  await page.goto("/#token=e2e-secret");
  await page.getByRole("link", { name: "Agents", exact: true }).click();
  await page.getByRole("button", { name: "Create agent" }).click();
  await page
    .getByRole("textbox", { name: "Name", exact: true })
    .fill(`Memory agent ${Date.now()}`);
  await page
    .getByRole("combobox", { name: "Backend", exact: true })
    .selectOption("conformance");
  await page
    .getByRole("combobox", { name: "Role", exact: true })
    .selectOption(role.id);

  const permissions = page.getByRole("group", { name: "Memory tools" });
  const read = permissions.getByRole("checkbox", {
    name: "List, search and read memory",
  });
  await expect(permissions.getByRole("checkbox")).toHaveCount(4);
  await expect(read).not.toBeChecked();
  for (const name of [
    "Add memory entry",
    "Update memory entry",
    "Delete memory entry",
  ]) {
    await permissions.getByRole("checkbox", { name }).uncheck();
  }
  const created = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === "/v2/agents" &&
      response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Save", exact: true }).click();
  const response = await created;
  expect(response.status()).toBe(201);
  const settings = response.request().postDataJSON().settings;
  expect(settings.role_id).toBe(role.id);
  expect(settings.overrides.tools).toEqual({
    memory_add: false,
    memory_update: false,
    memory_delete: false,
  });
  expect((await response.json()).memory_tools).toEqual([]);

  const location = response.headers().location;
  expect(location).toMatch(/^\/v1\/agents\//);
  const updated = await request.patch(`/v2/roles/${role.id}`, {
    headers: { ...AUTH, "Content-Type": "application/merge-patch+json" },
    data: { overrides: { tools: { memory_read: true } } },
  });
  expect(updated.status()).toBe(200);
  const agent = await request.get(location, { headers: AUTH });
  expect((await agent.json()).memory_tools).toEqual(["memory_read"]);
});

test("names are ordered in the agent directory and chat picker", async ({
  page,
  request,
}) => {
  const prefix = `Ordering ${Date.now()}`;
  const agents = [];
  for (const name of ["Tool 10", "apple", "Tool 2"]) {
    agents.push(await seedAgent(request, `${prefix} ${name}`));
  }
  try {
    await page.goto("/#token=e2e-secret");
    await page.goto("/#/agents");
    await expect(
      page.getByRole("link", { name: agents[0].name }),
    ).toBeVisible();
    const names = page.getByRole("link").filter({ hasText: prefix });
    await expect(names).toHaveCount(3);
    expect(await names.locator(".backend-list-name").allTextContents()).toEqual(
      [agents[1].name, agents[2].name, agents[0].name],
    );
    await page.getByRole("link", { name: "New chat", exact: true }).click();
    const picker = page.getByRole("combobox", { name: "Agent", exact: true });
    const options = picker.locator("option").filter({ hasText: prefix });
    await expect(options).toHaveText([
      agents[1].name,
      agents[2].name,
      agents[0].name,
    ]);
    await picker.selectOption(agents[0].id);
    await expect(picker).toHaveValue(agents[0].id);
  } finally {
    for (const agent of agents)
      await request.post(`/v1/agents/${agent.id}/archive`, { headers: AUTH });
  }
});
