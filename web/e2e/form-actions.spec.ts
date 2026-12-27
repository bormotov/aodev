import { fileURLToPath } from "node:url";
import { expect, test } from "@playwright/test";

test("form actions use natural widths and the composer gap", async ({
  page,
}) => {
  await page.setContent(`
    <div class="final-actions-container" style="width: 500px">
      <div class="final-actions">
        <button class="btn btn-md btn-primary" disabled>Save</button>
        <button class="btn btn-md">Preview</button>
        <span class="action-opt-out"><button class="btn btn-md">Cancel</button></span>
      </div>
    </div>
    <div class="inline-actions" style="width: 500px">
      <button class="btn btn-sm">Add</button>
    </div>
  `);
  await page.addStyleTag({
    path: fileURLToPath(new URL("../src/style.css", import.meta.url)),
  });
  const save = await page.getByRole("button", { name: "Save" }).boundingBox();
  const preview = await page
    .getByRole("button", { name: "Preview" })
    .boundingBox();
  const cancel = await page
    .getByRole("button", { name: "Cancel" })
    .boundingBox();
  const add = await page.getByRole("button", { name: "Add" }).boundingBox();
  const row = await page.locator(".final-actions").boundingBox();
  if (!save || !preview || !cancel || !add || !row)
    throw new Error("Missing action geometry");
  expect(preview.x - (save.x + save.width)).toBeCloseTo(5.6, 1);
  expect(cancel.x - (preview.x + preview.width)).toBeCloseTo(11.2, 1);
  expect(cancel.x + cancel.width).toBeCloseTo(row.x + row.width);
  expect(add.x + add.width).toBeCloseTo(row.x + row.width);
  expect(save.width).toBeLessThan(preview.width);
  expect(add.width).toBeLessThan(row.width);
});

test("icon action hints are available on keyboard focus", async ({ page }) => {
  await page.setContent(
    '<button class="icon-btn" title="Close navigation" aria-label="Close navigation">×</button>',
  );
  await page.addStyleTag({
    path: fileURLToPath(new URL("../src/style.css", import.meta.url)),
  });
  await page.keyboard.press("Tab");
  const close = page.getByRole("button", { name: "Close navigation" });
  await expect(close).toBeFocused();
  expect(
    await close.evaluate(
      (button) => getComputedStyle(button, "::after").content,
    ),
  ).toContain("Close navigation");
});

test("action labels compact before secondary actions move into overflow", async ({
  page,
}) => {
  await page.setContent(`
    <div class="final-actions-container" style="width: 600px">
      <div class="final-actions">
        <button class="btn compact-action" aria-label="Save" title="Save">
          <span class="compact-action-icon" aria-hidden="true">✓</span>
          <span class="compact-action-label">Save</span>
        </button>
        <button class="btn compact-action action-overflow-item" aria-label="Duplicate" title="Duplicate">
          <span class="compact-action-icon" aria-hidden="true">⎘</span>
          <span class="compact-action-label">Duplicate</span>
        </button>
        <button class="btn icon-btn action-overflow" aria-label="More actions" title="More actions">···</button>
      </div>
    </div>
  `);
  await page.addStyleTag({
    path: fileURLToPath(new URL("../src/style.css", import.meta.url)),
  });
  const save = page.getByRole("button", { name: "Save" });
  const duplicate = page.getByRole("button", { name: "Duplicate" });
  const more = page.getByRole("button", { name: "More actions" });
  const label = save.locator(".compact-action-label");
  const container = page.locator(".final-actions-container");
  await expect(label).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(save).toBeFocused();
  await container.evaluate((node) => {
    node.style.width = "300px";
  });
  await expect(label).toBeHidden();
  await expect(duplicate).toBeVisible();
  await expect(more).toBeHidden();
  await container.evaluate((node) => {
    node.style.width = "210px";
  });
  await expect(duplicate).toBeHidden();
  await expect(more).toBeVisible();
  await expect(save).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(more).toBeFocused();
  await container.evaluate((node) => {
    node.style.width = "600px";
  });
  await expect(label).toBeVisible();
});
