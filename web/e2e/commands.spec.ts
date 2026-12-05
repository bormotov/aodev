import { expect, test } from "@playwright/test";
import { seedSession } from "./helpers";

test("discovers commands by keyboard and restores their results after reload", async ({
  page,
  request,
}) => {
  const session = await seedSession(request);
  await page.goto("/#token=e2e-secret");
  await page.waitForURL((url) => !url.hash.startsWith("#token="));
  const composer = page.getByRole("textbox", { name: "Message", exact: true });
  await page.goto(`/#/sessions/${session.id}`);
  await composer.fill("/");
  const list = page.getByRole("listbox", { name: "Session commands" });
  await expect(list.getByRole("option", { name: /\/help/ })).toBeVisible();
  await composer.press("ArrowUp");
  const review = list.getByRole("option", { name: /\/team\/review/ });
  await expect(review).toHaveAttribute("aria-selected", "true");
  await composer.press("Tab");
  await expect(composer).toHaveValue("/team/review ");
  await expect(composer).toBeFocused();
  await expect(list).toBeHidden();

  const line = '/team/review "café 😀" retries';
  await composer.fill(line);
  await composer.press("Enter");
  const template = page.locator('article[data-command-kind="template"]');
  const disclosure = template.locator("summary");
  await expect(disclosure).toContainText(line);
  await expect(
    template.getByRole("img", { name: "Template command" }),
  ).toBeVisible();
  await expect(template.locator(".transcript-command-prompt")).toBeHidden();
  await expect(composer).toBeEnabled();
  await page.reload();
  await expect(disclosure).toContainText(line);
  await disclosure.press("Enter");
  await expect(template.locator(".transcript-command-prompt")).toHaveText(
    "🔎 café 😀 / retries / café 😀",
  );
  await expect(
    template.locator(".transcript-command-prompt strong"),
  ).toHaveText(["café 😀", "retries", "café 😀"]);

  await composer.fill("/help ");
  await composer.press("Enter");
  const help = page.locator('article[data-command-kind="system"]');
  await expect(help).toHaveCount(1);
  await expect(help.getByRole("img", { name: "System command" })).toBeVisible();
  await expect(help.getByRole("status")).toHaveText("Done");
  await expect(
    help.locator("li").filter({ hasText: "/team/review" }),
  ).toBeVisible();
  await page.reload();
  await expect(help.getByRole("status")).toHaveText("Done");

  await composer.fill("//literal-leading-slash");
  await composer.press("Enter");
  const literal = page
    .locator('article[data-message-role="user"]')
    .filter({ hasText: "/literal-leading-slash" });
  await expect(literal).toHaveText("/literal-leading-slash");
  await expect(composer).toBeEnabled();
  await page.reload();
  await expect(literal).toHaveText("/literal-leading-slash");
  await expect(
    page.locator('article[data-command-kind="template"]'),
  ).toHaveCount(1);
  await expect(help).toHaveCount(1);
});
