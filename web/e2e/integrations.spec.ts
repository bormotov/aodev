import { expect, test } from "@playwright/test";

test("Integrations navigate by keyboard, history and reload in a stacked narrow layout", async ({
  page,
}) => {
  let exaAgentIntegrations = ["exa"];
  await page.route("**/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/info")) {
      await route.fulfill({
        json: {
          implementation: "fixture",
          version: "1.0.0",
          capabilities: [
            "sessions",
            "turns",
            "turn-events-resume",
            "backends",
            "system-configuration",
            "integrations",
            "agents",
          ],
        },
      });
    } else if (path.endsWith("/sessions")) {
      await route.fulfill({ json: { items: [], next_cursor: null } });
    } else if (path.endsWith("/backends")) {
      await route.fulfill({ json: { backends: [] } });
    } else if (path.endsWith("/integrations")) {
      await route.fulfill({
        json: [
          {
            id: "exa",
            name: "Exa",
            endpoint: "https://api.exa.ai",
            skill_id: null,
            skill_body: null,
            has_api_key: true,
            status: "ready",
          },
          {
            id: "tavily",
            name: "Tavily",
            endpoint: "https://api.tavily.com",
            skill_id: null,
            skill_body: null,
            has_api_key: false,
            status: "needs_api_key",
          },
        ],
      });
    } else if (path.endsWith("/agents")) {
      await route.fulfill({
        json: {
          items: [
            {
              id: "agent-exa",
              name: "Exa agent",
              backend_id: "default",
              integration_ids: exaAgentIntegrations,
            },
            {
              id: "agent-tavily",
              name: "Tavily agent",
              backend_id: "default",
              integration_ids: ["tavily"],
            },
          ],
          next_cursor: null,
        },
      });
    } else if (
      path.endsWith("/agents/agent-exa") &&
      route.request().method() === "PATCH"
    ) {
      exaAgentIntegrations = (
        route.request().postDataJSON() as { integration_ids: string[] }
      ).integration_ids;
      await route.fulfill({
        json: {
          id: "agent-exa",
          name: "Exa agent",
          backend_id: "default",
          integration_ids: exaAgentIntegrations,
        },
      });
    } else {
      await route.fulfill({ status: 200, json: {} });
    }
  });

  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  await page.goto("/#/system");
  await page.getByRole("tab", { name: "Integrations" }).click();
  await expect(page).toHaveURL(/#\/system#integrations$/);
  await expect(
    page.getByText("Select an integration from the list to see its settings."),
  ).toBeVisible();

  const exa = page.getByRole("link", { name: /Exa/ });
  await exa.focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/#\/system\/integrations\/exa$/);
  await expect(page.getByRole("heading", { name: "Exa" })).toBeVisible();
  await expect(
    page.getByRole("heading", {
      name: "Agents selecting this integration (1)",
    }),
  ).toBeVisible();
  await expect(page.getByText("Exa agent")).toBeVisible();
  await page.evaluate(async () => {
    await fetch("/v1/agents/agent-exa", {
      method: "PATCH",
      headers: { "Content-Type": "application/merge-patch+json" },
      body: JSON.stringify({ integration_ids: ["tavily"] }),
    });
  });
  await expect(exa).toHaveAttribute("aria-current", "true");
  await expect(page.getByLabel("API key")).toHaveValue("");
  await expect(page.getByLabel("API key")).toHaveAttribute(
    "placeholder",
    "API key is stored",
  );

  await page.getByRole("link", { name: /Tavily/ }).click();
  await expect(page).toHaveURL(/#\/system\/integrations\/tavily$/);
  await expect(page.getByRole("heading", { name: "Tavily" })).toBeVisible();
  await expect(page.getByText("Tavily agent")).toBeVisible();
  await expect(
    page.getByRole("heading", {
      name: "Agents selecting this integration (2)",
    }),
  ).toBeVisible();
  await expect(page.getByText("Exa agent")).toBeVisible();
  await expect(page.getByLabel("Endpoint")).toHaveValue(
    "https://api.tavily.com",
  );

  await page.goBack();
  await expect(page).toHaveURL(/#\/system\/integrations\/exa$/);
  await expect(page.getByRole("heading", { name: "Exa" })).toBeVisible();
  await expect(
    page.getByRole("heading", {
      name: "Agents selecting this integration (1)",
    }),
  ).toHaveCount(0);
  await page.goForward();
  await expect(page).toHaveURL(/#\/system\/integrations\/tavily$/);
  await expect(page.getByRole("heading", { name: "Tavily" })).toBeVisible();

  await page.reload();
  await expect(page.getByRole("heading", { name: "Tavily" })).toBeVisible();
  await expect(
    page.getByRole("heading", {
      name: "Agents selecting this integration (2)",
    }),
  ).toBeVisible();
  await expect(page.getByText("Tavily agent")).toBeVisible();
  await expect(page.getByText("Exa agent")).toBeVisible();
  await expect(page.getByRole("link", { name: /Tavily/ })).toHaveAttribute(
    "aria-current",
    "true",
  );

  await page.setViewportSize({ width: 390, height: 844 });
  const list = await page.locator(".backend-list-pane").boundingBox();
  const detail = await page.locator(".backend-detail-pane").boundingBox();
  expect(list).not.toBeNull();
  expect(detail).not.toBeNull();
  expect(list?.y ?? 0).toBeLessThan(detail?.y ?? 0);
  await expect(page.getByRole("separator")).toBeHidden();
  await expect(page.getByRole("heading", { name: "Tavily" })).toBeVisible();
});
