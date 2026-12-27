import { expect, test } from "@playwright/test";

type Transport =
  | {
      type: "stdio";
      command: string;
      args: string[];
      environment_names: string[];
    }
  | {
      type: "streamable_http";
      url: string;
      auth_mode: "anonymous" | "bearer" | "api_key" | "oauth";
      header_name: string | null;
      has_secret: boolean;
      authorization_status:
        | "not_required"
        | "unauthorized"
        | "authorized"
        | "expired";
    };

interface McpConnection {
  id: string;
  name: string;
  idle_timeout_seconds: number;
  call_timeout_seconds: number;
  skill_id: string | null;
  skill_body: string | null;
  transport: Transport;
  revision: number;
  status: "untested" | "ready" | "authorization_required" | "unavailable";
  diagnostic: string | null;
  discovered_at: string | null;
}

const native = {
  id: "exa",
  name: "Exa",
  endpoint: "https://api.exa.ai",
  skill_id: null,
  skill_body: null,
  has_api_key: true,
  status: "ready",
};

const tools = {
  revision: 2,
  discovered_at: "2026-01-15T10:00:00Z",
  items: [
    {
      name: "create_solid",
      description: "Create a solid body",
      input_schema: {
        type: "object",
        properties: { size: { type: "number" } },
      },
    },
    {
      name: "export_solid",
      description: "Export the final model",
      input_schema: {
        type: "object",
        properties: { format: { type: "string" } },
      },
    },
  ],
};

function stdioConnection(
  overrides: Partial<McpConnection> = {},
): McpConnection {
  return {
    id: "mcp-stdio",
    name: "CAD server",
    idle_timeout_seconds: 30,
    call_timeout_seconds: 330,
    skill_id: null,
    skill_body: "Use CAD carefully.",
    transport: {
      type: "stdio",
      command: "/usr/bin/cad",
      args: ["--stdio", "two words"],
      environment_names: ["CAD_TOKEN"],
    },
    revision: 2,
    status: "ready",
    diagnostic: null,
    discovered_at: "2026-01-15T10:00:00Z",
    ...overrides,
  };
}

test("catalogs group Native and MCP, edit a connection and search tools", async ({
  page,
}) => {
  let connections = [stdioConnection()];
  let toolCatalog = tools;
  const patched: unknown[] = [];

  await page.route("**/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    if (path === "/v1/info") {
      await route.fulfill({
        json: {
          implementation: "fixture",
          version: "1.0.0",
          capabilities: [
            "sessions",
            "turns",
            "turn-events-resume",
            "backends",
            "agents",
            "integrations",
            "mcp-integrations",
          ],
        },
      });
    } else if (path === "/v1/sessions" && request.method() === "GET") {
      await route.fulfill({ json: { items: [], next_cursor: null } });
    } else if (path === "/v1/backends") {
      await route.fulfill({ json: { backends: [] } });
    } else if (path === "/v1/integrations") {
      await route.fulfill({ json: [native] });
    } else if (path === "/v1/mcp-integrations" && request.method() === "GET") {
      await route.fulfill({ json: connections });
    } else if (
      path === "/v1/mcp-integrations/mcp-stdio" &&
      request.method() === "PATCH"
    ) {
      const body = request.postDataJSON();
      patched.push(body);
      connections = [
        {
          ...connections[0],
          name: body.name,
          idle_timeout_seconds: body.idle_timeout_seconds,
          call_timeout_seconds: body.call_timeout_seconds ?? 330,
          transport:
            body.transport.type === "stdio"
              ? {
                  type: "stdio",
                  command: body.transport.command,
                  args: body.transport.args,
                  environment_names: Object.entries(
                    body.transport.environment ?? {},
                  )
                    .filter(([, value]) => value !== null)
                    .map(([key]) => key),
                }
              : connections[0].transport,
        },
      ];
      await route.fulfill({ json: connections[0] });
    } else if (path === "/v1/mcp-integrations/mcp-stdio") {
      await route.fulfill({ json: connections[0] });
    } else if (path === "/v1/mcp-integrations/mcp-stdio/tools") {
      await route.fulfill({ json: toolCatalog });
    } else if (path === "/v1/mcp-integrations/mcp-stdio/test") {
      connections = [
        {
          ...connections[0],
          status: "ready",
          diagnostic: "Probe discovered every page.",
        },
      ];
      await route.fulfill({ json: connections[0] });
    } else if (path === "/v1/mcp-integrations/mcp-stdio/refresh") {
      toolCatalog = {
        revision: 3,
        discovered_at: "2026-01-15T10:05:00Z",
        items: [
          {
            name: "final_page_tool",
            description: "The final tool from the refreshed snapshot",
            input_schema: { type: "object", properties: {} },
          },
        ],
      };
      connections = [
        {
          ...connections[0],
          revision: 3,
          status: "ready",
          diagnostic: null,
        },
      ];
      await route.fulfill({ json: connections[0] });
    } else {
      await route.fulfill({ status: 404, json: { title: "Not found" } });
    }
  });

  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  await page.goto("/#/system#integrations");
  await expect(page.getByRole("region", { name: "Native" })).toBeVisible();
  await expect(page.getByRole("region", { name: "MCP" })).toBeVisible();
  await expect(page.getByRole("link", { name: /Exa/ })).toBeVisible();
  const cad = page.getByRole("link", { name: /CAD server/ });
  await expect(cad).toBeVisible();

  await page.getByLabel("Filter integrations").fill("cad");
  await expect(cad).toBeVisible();
  await expect(page.getByRole("link", { name: /Exa/ })).toBeHidden();
  await page.getByLabel("Filter integrations").fill("");

  await cad.focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/#\/system\/integrations\/mcp-stdio$/);
  await expect(page.getByRole("heading", { name: "CAD server" })).toBeVisible();
  await expect(cad).toHaveAttribute("aria-current", "true");
  await expect(page.getByLabel("Command")).toHaveValue("/usr/bin/cad");
  await expect(page.getByLabel("CAD_TOKEN Value")).toHaveAttribute(
    "placeholder",
    "Stored (leave blank to keep)",
  );
  await expect(page.getByText("export_solid")).toBeVisible();
  const toolItem = page.getByText("export_solid").locator("xpath=ancestor::li");
  await expect(toolItem.locator("pre")).toContainText('"format": {');
  await expect(
    page.getByRole("list", { name: "Tools" }).getByRole("checkbox"),
  ).toHaveCount(0);
  await expect(
    page.getByRole("list", { name: "Tools" }).getByRole("switch"),
  ).toHaveCount(0);

  await page.getByLabel("Filter tools").fill("format");
  await expect(page.getByText("export_solid")).toBeVisible();
  await expect(page.getByText("create_solid")).toBeHidden();
  await page.getByLabel("Filter tools").fill("");

  await page.getByRole("button", { name: "Test connection" }).click();
  await expect(page.getByText("Probe discovered every page.")).toBeVisible();
  await page.getByRole("button", { name: "Refresh catalog" }).click();
  await expect(page.getByText("final_page_tool")).toBeVisible();

  const timeout = page.getByLabel("Tool call timeout (seconds)");
  await expect(timeout).toHaveValue("330");
  await timeout.fill("0");
  await page.getByRole("button", { name: "Save settings" }).click();
  await expect(
    page.getByRole("alert").filter({ hasText: "Enter a tool call timeout" }),
  ).toBeVisible();
  expect(patched).toHaveLength(0);
  await timeout.fill("90");
  await page.getByLabel("Name").fill("Renamed CAD");
  await page.getByLabel("Instructions (Markdown)").fill("Updated instructions");
  await page.getByRole("button", { name: "Save settings" }).click();
  await expect(page.getByText("MCP connection saved.")).toBeVisible();
  expect(patched).toHaveLength(1);
  expect(patched[0]).toMatchObject({
    name: "Renamed CAD",
    idle_timeout_seconds: 30,
    call_timeout_seconds: 90,
    skill_body: "Updated instructions",
    transport: {
      type: "stdio",
      command: "/usr/bin/cad",
      args: ["--stdio", "two words"],
    },
  });
  await page.reload();
  await expect(timeout).toHaveValue("90");
  await expect(page.getByLabel("Idle timeout (seconds)")).toHaveValue("30");
});

test("creates and removes an MCP connection in the browser", async ({
  page,
}) => {
  let connections: McpConnection[] = [];
  const posts: unknown[] = [];
  await page.route("**/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === "/v1/info") {
      await route.fulfill({
        json: {
          implementation: "fixture",
          version: "1.0.0",
          capabilities: [
            "sessions",
            "turns",
            "turn-events-resume",
            "backends",
            "agents",
            "integrations",
            "mcp-integrations",
          ],
        },
      });
    } else if (path === "/v1/sessions" && request.method() === "GET") {
      await route.fulfill({ json: { items: [], next_cursor: null } });
    } else if (path === "/v1/backends") {
      await route.fulfill({ json: { backends: [] } });
    } else if (path === "/v1/integrations") {
      await route.fulfill({ json: [native] });
    } else if (path === "/v1/mcp-integrations" && request.method() === "GET") {
      await route.fulfill({ json: connections });
    } else if (path === "/v1/mcp-integrations" && request.method() === "POST") {
      const body = request.postDataJSON();
      posts.push(body);
      const created = stdioConnection({
        id: "mcp-created",
        name: body.name,
        idle_timeout_seconds: body.idle_timeout_seconds,
        call_timeout_seconds: body.call_timeout_seconds ?? 330,
        skill_body: body.skill_body ?? null,
        transport: {
          type: "stdio",
          command: body.transport.command,
          args: body.transport.args,
          environment_names: Object.keys(body.transport.environment ?? {}),
        },
        status: "untested",
        discovered_at: null,
      });
      connections = [created];
      await route.fulfill({
        status: 201,
        headers: { location: "/v1/mcp-integrations/mcp-created" },
        json: created,
      });
    } else if (path === "/v1/mcp-integrations/mcp-created/tools") {
      await route.fulfill({
        json: { revision: null, discovered_at: null, items: [] },
      });
    } else if (
      path === "/v1/mcp-integrations/mcp-created" &&
      request.method() === "GET"
    ) {
      await route.fulfill({ json: connections[0] });
    } else if (
      path === "/v1/mcp-integrations/mcp-created" &&
      request.method() === "DELETE"
    ) {
      connections = [];
      await route.fulfill({ status: 204, body: "" });
    } else {
      await route.fulfill({ status: 404, json: { title: "Not found" } });
    }
  });
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  await page.goto("/#/system#integrations");
  await page.getByRole("button", { name: "Add MCP connection" }).click();
  await expect(
    page.getByRole("heading", { name: "Create MCP connection" }),
  ).toBeVisible();
  await page.getByLabel("Name").fill("New CAD");
  await page.getByLabel("Command").fill("/opt/cad");
  await page.getByLabel("Arguments (one per line)").fill("--stdio\ntwo words");
  await page.getByLabel("Instructions (Markdown)").fill("New guide");
  await page.getByRole("button", { name: "Add environment variable" }).click();
  await page.getByLabel("Variable name").fill("CAD_KEY");
  await page.getByLabel("Value").fill("write-only-secret");
  await page.getByRole("button", { name: "Create MCP connection" }).click();
  await expect(page.getByRole("heading", { name: "New CAD" })).toBeVisible();
  expect(posts).toEqual([
    {
      name: "New CAD",
      idle_timeout_seconds: 900,
      call_timeout_seconds: 330,
      transport: {
        type: "stdio",
        command: "/opt/cad",
        args: ["--stdio", "two words"],
        environment: { CAD_KEY: "write-only-secret" },
      },
      skill_body: "New guide",
    },
  ]);
  await expect(page.getByLabel("CAD_KEY Value")).toHaveValue("");
  await expect(page.getByText("write-only-secret")).toHaveCount(0);

  await page.getByRole("button", { name: "Delete connection" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await dialog.getByRole("button", { name: "Delete connection" }).click();
  await expect(
    page.getByText("Select an integration from the list to see its settings."),
  ).toBeVisible();
  await expect(page.getByRole("heading", { name: "New CAD" })).toHaveCount(0);
});

test("OAuth controls handle browser consent, denial, retry, disconnect and expired grants", async ({
  page,
}) => {
  let authorizationStatus: "unauthorized" | "authorized" | "expired" =
    "unauthorized";
  let appOrigin = "";
  const oauthBase: McpConnection = {
    id: "mcp-oauth",
    name: "Hosted authorization",
    idle_timeout_seconds: 900,
    call_timeout_seconds: 330,
    skill_id: null,
    skill_body: null,
    transport: {
      type: "streamable_http",
      url: "https://auth.example.test/mcp",
      auth_mode: "oauth",
      header_name: null,
      has_secret: false,
      authorization_status: "unauthorized",
    },
    revision: 1,
    status: "authorization_required",
    diagnostic: null,
    discovered_at: null,
  };
  let callTimeout = 330;
  const current = () => ({
    ...oauthBase,
    call_timeout_seconds: callTimeout,
    transport: {
      ...oauthBase.transport,
      authorization_status: authorizationStatus,
    },
    status:
      authorizationStatus === "authorized"
        ? ("ready" as const)
        : ("authorization_required" as const),
  });
  await page.context().route("https://mock-provider.test/**", async (route) => {
    const url = new URL(route.request().url());
    const state = url.searchParams.get("state") ?? "";
    const approve = `${appOrigin}/v1/mcp-integrations/mcp-oauth/authorization/callback?state=${encodeURIComponent(state)}&code=fixture`;
    const deny = `${appOrigin}/v1/mcp-integrations/mcp-oauth/authorization/callback?state=${encodeURIComponent(state)}&error=access_denied`;
    await route.fulfill({
      contentType: "text/html",
      body: `<!doctype html><html><body><h1>Mock provider</h1><a id="approve" href="${approve}">Approve</a><a id="deny" href="${deny}">Deny</a></body></html>`,
    });
  });
  await page.context().route("**/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    if (path === "/v1/info") {
      await route.fulfill({
        json: {
          implementation: "fixture",
          version: "1.0.0",
          capabilities: [
            "sessions",
            "turns",
            "turn-events-resume",
            "backends",
            "agents",
            "integrations",
            "mcp-integrations",
          ],
        },
      });
    } else if (path === "/v1/sessions" && request.method() === "GET") {
      await route.fulfill({ json: { items: [], next_cursor: null } });
    } else if (path === "/v1/backends") {
      await route.fulfill({ json: { backends: [] } });
    } else if (path === "/v1/integrations") {
      await route.fulfill({ json: [native] });
    } else if (path === "/v1/mcp-integrations" && request.method() === "GET") {
      await route.fulfill({
        json: [
          {
            ...current(),
            transport: {
              ...oauthBase.transport,
              authorization_status: authorizationStatus,
            },
          },
        ],
      });
    } else if (
      path === "/v1/mcp-integrations/mcp-oauth" &&
      request.method() === "GET"
    ) {
      await route.fulfill({ json: current() });
    } else if (
      path === "/v1/mcp-integrations/mcp-oauth" &&
      request.method() === "PATCH"
    ) {
      callTimeout = request.postDataJSON().call_timeout_seconds;
      await route.fulfill({ json: current() });
    } else if (path === "/v1/mcp-integrations/mcp-oauth/tools") {
      await route.fulfill({
        json: { revision: null, discovered_at: null, items: [] },
      });
    } else if (
      path === "/v1/mcp-integrations/mcp-oauth/authorization" &&
      request.method() === "POST"
    ) {
      await route.fulfill({
        json: {
          authorization_url:
            "https://mock-provider.test/authorize?state=fixture-state",
          expires_at: new Date(Date.now() + 300_000).toISOString(),
        },
      });
    } else if (
      path === "/v1/mcp-integrations/mcp-oauth/authorization/callback"
    ) {
      if (url.searchParams.get("state") !== "fixture-state") {
        await route.fulfill({
          status: 400,
          contentType: "application/problem+json",
          body: JSON.stringify({
            title: "Invalid OAuth state",
            status: 400,
            code: "mcp_invalid_oauth_state",
          }),
        });
      } else if (url.searchParams.get("error")) {
        await route.fulfill({
          status: 400,
          contentType: "application/problem+json",
          body: JSON.stringify({
            title: "Authorization denied",
            status: 400,
            code: "validation_error",
          }),
        });
      } else {
        authorizationStatus = "authorized";
        await route.fulfill({ status: 200, body: "" });
      }
    } else if (
      path === "/v1/mcp-integrations/mcp-oauth/authorization" &&
      request.method() === "DELETE"
    ) {
      authorizationStatus = "unauthorized";
      await route.fulfill({ json: current() });
    } else {
      await route.fulfill({ status: 404, json: { title: "Not found" } });
    }
  });
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  await page.waitForURL(/#\/new$/);
  appOrigin = new URL(page.url()).origin;
  await page.goto("/#/system/integrations/mcp-oauth");
  await expect(page.getByText("Not authorized", { exact: true })).toBeVisible();

  const timeout = page.getByLabel("Tool call timeout (seconds)");
  await expect(timeout).toHaveValue("330");
  await timeout.fill("86401");
  await page.getByRole("button", { name: "Save settings" }).click();
  await expect(
    page.getByRole("alert").filter({ hasText: "Enter a tool call timeout" }),
  ).toBeVisible();
  expect(callTimeout).toBe(330);
  await timeout.fill("240");
  await page.getByRole("button", { name: "Save settings" }).click();
  await expect(page.getByText("MCP connection saved.")).toBeVisible();
  await page.reload();
  await expect(timeout).toHaveValue("240");

  // Consent opens the mock provider, returns through the matching callback,
  // and the status check reports the authorized grant.
  const approvedPage = page.waitForEvent("popup");
  await page.getByRole("button", { name: "Authorize" }).click();
  const approvedPopup = await approvedPage;
  await expect(
    page.getByText(/Complete authorization in the browser tab/),
  ).toBeVisible();
  await approvedPopup.getByRole("link", { name: "Approve" }).click();
  await approvedPopup.close();
  await page
    .getByRole("button", { name: "Check authorization status" })
    .click();
  await expect(page.getByText("Authorized", { exact: true })).toBeVisible();
  await expect(page.getByText("Authorization complete.")).toBeVisible();

  await page.getByRole("button", { name: "Disconnect" }).click();
  await expect(page.getByText("Not authorized", { exact: true })).toBeVisible();
  await expect(page.getByText("Authorization disconnected.")).toBeVisible();

  // Denial returns to the app without a grant and allows retrying.
  const deniedPage = page.waitForEvent("popup");
  await page.getByRole("button", { name: "Authorize" }).click();
  const deniedPopup = await deniedPage;
  await deniedPopup.getByRole("link", { name: "Deny" }).click();
  await deniedPopup.close();
  await page
    .getByRole("button", { name: "Check authorization status" })
    .click();
  await expect(
    page.getByText("Authorization was not completed. Try again."),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "Authorize" })).toBeVisible();

  // Expired grants remain visible after reload and offer reauthorization.
  authorizationStatus = "expired";
  await page.reload();
  await expect(
    page.getByText("Authorization expired", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Authorize again" }),
  ).toBeVisible();
});
