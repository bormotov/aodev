import { expect, test } from "@playwright/test";

type OptionRow = {
  key: string[];
  value: unknown;
  source: string;
  backend_id?: string;
  pending_value?: unknown;
};

test("System config editing works by keyboard at a narrow viewport in both themes", async ({
  page,
}) => {
  let revision = 1;
  let options: OptionRow[] = [
    {
      key: ["server", "port"],
      value: 8000,
      source: "default",
      pending_value: undefined,
    },
    {
      key: ["workspace", "exec_enabled"],
      value: false,
      source: "default",
    },
    {
      key: ["backends", "enabled"],
      backend_id: "local",
      value: true,
      source: "default",
    },
    {
      key: ["backends", "kind"],
      backend_id: "local",
      value: "llamacpp",
      source: "default",
    },
    {
      key: ["backends", "model_path"],
      backend_id: "local",
      value: "/models/model.gguf",
      source: "default",
    },
    {
      key: ["backends", "n_ctx"],
      backend_id: "local",
      value: 4096,
      source: "default",
    },
  ];
  await page.route("**/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path.endsWith("/info")) {
      await route.fulfill({
        json: {
          implementation: "fixture",
          version: "1.0.0",
          capabilities: [
            "sessions",
            "turns",
            "backends",
            "turn-events-resume",
            "system-configuration",
            "system-configuration-write",
          ],
        },
      });
    } else if (path.endsWith("/sessions")) {
      await route.fulfill({ json: { items: [], next_cursor: null } });
    } else if (path.endsWith("/backends/local")) {
      await route.fulfill({
        json: {
          id: "local",
          kind: "llamacpp",
          model: null,
          supports_model_catalog: false,
        },
      });
    } else if (path.endsWith("/backends")) {
      await route.fulfill({
        json: { backends: [{ id: "local", kind: "llamacpp", model: null }] },
      });
    } else if (path.endsWith("/system/config") && request.method() === "GET") {
      await route.fulfill({
        status: 200,
        headers: { ETag: `"revision-${revision}"` },
        json: { managed_path: "aodev.toml", options },
      });
    } else if (
      path.endsWith("/system/config") &&
      request.method() === "PATCH"
    ) {
      const body = request.postDataJSON() as {
        server?: { port?: number | null };
        backends?: Record<string, unknown>[];
      };
      const changes: Record<string, unknown>[] = [];
      if (body.server) {
        const port = body.server.port;
        options = options.map((row) =>
          row.key[0] === "server"
            ? { ...row, source: "managed", pending_value: port ?? undefined }
            : row,
        );
        changes.push({
          key: ["server", "port"],
          stored_value: port,
          effective_value: 8000,
          restart_required: true,
        });
      }
      for (const entry of body.backends ?? []) {
        const id = String(entry.id);
        for (const [key, value] of Object.entries(entry)) {
          if (key === "id") continue;
          const current = options.find(
            (row) => row.backend_id === id && row.key.at(-1) === key,
          );
          options = options.map((row) =>
            row.backend_id === id && row.key.at(-1) === key
              ? { ...row, source: "managed", pending_value: value ?? null }
              : row,
          );
          changes.push({
            key: ["backends", key],
            backend_id: id,
            stored_value: value ?? null,
            effective_value: current?.value ?? null,
            restart_required: true,
          });
        }
      }
      revision += 1;
      await route.fulfill({
        status: 200,
        headers: { ETag: `"revision-${revision}"` },
        json: { changes },
      });
    } else {
      await route.fulfill({ status: 200, json: {} });
    }
  });

  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  await page.goto("/#/system");
  await page.getByRole("tab", { name: "Server" }).click();
  await expect(page).toHaveURL(/#\/system#server$/);
  await page.getByRole("tab", { name: "Backends" }).click();
  await expect(page).toHaveURL(/#\/system#backends$/);
  await page.goBack();
  await expect(page).toHaveURL(/#\/system#server$/);
  await expect(page.getByRole("tab", { name: "Server" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await page.goBack();
  await expect(page.getByRole("tab", { name: "System" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await page.goForward();
  await expect(page.getByRole("tab", { name: "Server" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await page.goForward();
  await expect(page.getByRole("tab", { name: "Backends" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await page.getByRole("tab", { name: "Server" }).click();
  await page.goForward();
  await expect(
    page.getByRole("heading", { name: "Effective configuration" }),
  ).toBeVisible();

  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme });
    const edit = page.getByRole("button", { name: "Edit server.port" });
    await edit.focus();
    await page.keyboard.press("Enter");
    const input = page.getByRole("spinbutton", { name: "port" });
    await expect(input).toBeFocused();
    await input.fill("8123");
    await page.keyboard.press("Escape");
    await expect(edit).toBeFocused();

    await page.keyboard.press("Enter");
    await page.getByRole("spinbutton", { name: "port" }).fill("8123");
    await page.keyboard.press("Tab");
    const save = page.getByRole("button", { name: "Save", exact: true });
    await expect(save).toBeFocused();
    await page.keyboard.press("Tab");
    await expect(
      page.getByRole("button", { name: "Reset to default" }),
    ).toBeFocused();
    await page.keyboard.press("Tab");
    await expect(page.getByRole("button", { name: "Cancel" })).toBeFocused();
    await save.press("Enter");
    await expect(
      page.getByText("1 configuration option is staged for restart."),
    ).toBeVisible();
    await expect(page.getByText("8123", { exact: true })).toBeVisible();
    expect(
      await page.evaluate(
        () => matchMedia("(prefers-color-scheme: dark)").matches,
      ),
    ).toBe(colorScheme === "dark");
  }

  await page.getByRole("tab", { name: "Workspace" }).click();
  const editExec = page.getByRole("button", {
    name: "Edit workspace.exec_enabled",
  });
  await editExec.press("Enter");
  const execSwitch = page.getByRole("switch", { name: "exec_enabled" });
  await expect(execSwitch).toBeFocused();
  await expect(execSwitch).not.toBeChecked();
  await execSwitch.press("Space");
  await expect(execSwitch).toBeChecked();
  await expect(execSwitch).toBeFocused();
  await execSwitch.press("Escape");
  await expect(editExec).toBeFocused();
  await editExec.press("Enter");
  await expect(execSwitch).not.toBeChecked();
  await execSwitch.press("Escape");

  // The Backends list and its detail pane stay keyboard-operable in the
  // stacked narrow-viewport layout: select from the list, expand Advanced,
  // and stage an option edit.
  await page.getByRole("tab", { name: "Backends" }).click();
  await expect(page).toHaveURL(/#\/system#backends$/);
  const entry = page.getByRole("link", { name: /local/ });
  await expect(entry).toBeVisible();
  await entry.focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/#\/system\/backends\/local$/);
  await expect(
    page.getByRole("heading", { name: "Backend: local" }),
  ).toBeVisible();

  const advanced = page.getByRole("button", { name: "Advanced" });
  await advanced.focus();
  await expect(advanced).toHaveAttribute("aria-expanded", "false");
  await page.keyboard.press("Enter");
  await expect(advanced).toHaveAttribute("aria-expanded", "true");

  const editNctx = page.getByRole("button", { name: "Edit backends.n_ctx" });
  await editNctx.focus();
  await page.keyboard.press("Enter");
  const nctx = page.getByRole("spinbutton", { name: "n_ctx" });
  await expect(nctx).toBeFocused();
  await nctx.fill("8192");
  await page.getByRole("button", { name: "Save" }).focus();
  await page.keyboard.press("Enter");
  await expect(
    page.getByText("2 configuration options are staged for restart."),
  ).toBeVisible();
  await expect(page.getByText("8192", { exact: true })).toBeVisible();
});
