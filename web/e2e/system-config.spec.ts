import { expect, test } from "@playwright/test";

test("System config editing works by keyboard at a narrow viewport in both themes", async ({
  page,
}) => {
  let revision = 1;
  let option = {
    key: ["server", "port"],
    value: 8000,
    source: "default" as string,
    pending_value: undefined as number | undefined,
  };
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
    } else if (path.endsWith("/backends")) {
      await route.fulfill({ json: { backends: [] } });
    } else if (path.endsWith("/system/config") && request.method() === "GET") {
      await route.fulfill({
        status: 200,
        headers: { ETag: `"revision-${revision}"` },
        json: { managed_path: "aodev.toml", options: [option] },
      });
    } else if (
      path.endsWith("/system/config") &&
      request.method() === "PATCH"
    ) {
      const body = request.postDataJSON() as {
        server: { port: number | null };
      };
      option = {
        ...option,
        source: "managed",
        pending_value: body.server.port ?? undefined,
      };
      revision += 1;
      await route.fulfill({
        status: 200,
        headers: { ETag: `"revision-${revision}"` },
        json: {
          changes: [
            {
              key: ["server", "port"],
              stored_value: body.server.port,
              effective_value: option.value,
              restart_required: true,
            },
          ],
        },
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
    await page.keyboard.press("Tab");
    await page.keyboard.press("Tab");
    await page.keyboard.press("Enter");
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
});
