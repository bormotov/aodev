import { expect, test } from "@playwright/test";

test("shares a card link and preserves the board through disable and re-enable", async ({
  browser,
  context,
  page,
}) => {
  const projectName = "Launch planning";
  const cardTitle = "Review launch notes";
  const description = "Confirm dates with the release team.";
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("link", { name: "Projects" })).toBeVisible();
  await page.getByRole("link", { name: "Projects" }).click();
  await page.getByRole("button", { name: "Create project" }).click();
  await page.getByLabel("Project name").fill(projectName);
  await page.getByRole("button", { name: "Save", exact: true }).click();

  const edit = page.getByRole("button", {
    name: `Edit project “${projectName}”`,
  });
  const openBoard = page.getByRole("link", {
    name: `Open board for “${projectName}”`,
  });
  const toggle = page.getByRole("checkbox", { name: "Enable Kanban board" });
  await expect(openBoard).toHaveCount(0);
  await edit.click();
  await expect(toggle).not.toBeChecked();
  await toggle.check();
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await openBoard.click();

  await expect(
    page.getByRole("main").getByRole("heading", { level: 2 }),
  ).toHaveText(["Backlog", "In progress", "Done"]);
  await page.getByRole("button", { name: "New card" }).click();
  await page.getByLabel("Card title").fill(cardTitle);
  await page.getByLabel("Description (optional)").fill(description);
  await page.getByRole("button", { name: "Add card" }).click();
  await page
    .getByRole("region", { name: "Backlog" })
    .getByRole("button", { name: "Take" })
    .click();
  await expect(
    page
      .getByRole("region", { name: "In progress" })
      .getByRole("link", { name: cardTitle }),
  ).toBeVisible();

  await page
    .getByRole("button", { name: "Rename column “In progress”" })
    .click();
  await page.getByLabel("Column name").fill("Building");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  const building = page.getByRole("region", { name: "Building" });
  await expect(building.getByRole("link", { name: cardTitle })).toBeVisible();
  await building
    .getByRole("button", { name: `Copy link to “${cardTitle}”` })
    .click();
  await expect(building.getByText("Link copied.")).toBeVisible();
  const copied = await page.evaluate(() => navigator.clipboard.readText());
  expect(new URL(copied).hash).toBe(
    await building.getByRole("link", { name: cardTitle }).getAttribute("href"),
  );

  const fresh = await browser.newContext({
    storageState: await context.storageState(),
  });
  try {
    const card = await fresh.newPage();
    await card.goto(copied);
    await expect(card.getByRole("heading", { name: cardTitle })).toBeVisible();
    await expect(card.getByText("Building", { exact: true })).toBeVisible();
    await expect(card.getByText(description)).toBeVisible();
    await expect(card.getByText("Taken by human (local-human)")).toBeVisible();
    await card.getByRole("button", { name: "Finish", exact: true }).click();
    await expect(card.getByText("Done", { exact: true })).toBeVisible();
    await expect(
      card.getByRole("button", { name: "Finish", exact: true }),
    ).toHaveCount(0);

    await page
      .getByRole("navigation", { name: "Breadcrumb" })
      .getByRole("link", { name: "Projects" })
      .click();
    await edit.click();
    await toggle.uncheck();
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(openBoard).toHaveCount(0);
    await card.reload();
    await expect(card.getByRole("alert")).toHaveText(
      "Project card unavailable.",
    );
    await expect(card.getByText(cardTitle)).toHaveCount(0);
    await expect(card.getByText(description)).toHaveCount(0);

    await edit.click();
    await toggle.check();
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await openBoard.click();
    await expect(page.getByRole("heading", { name: "Building" })).toBeVisible();
    const doneLink = page
      .getByRole("region", { name: "Done" })
      .getByRole("link", { name: cardTitle });
    await expect(doneLink).toHaveAttribute("href", new URL(copied).hash);
    await card.reload();
    await expect(card.getByRole("heading", { name: cardTitle })).toBeVisible();
    await expect(card.getByText("Done", { exact: true })).toBeVisible();
    await expect(card.getByText("Taken by human (local-human)")).toBeVisible();
  } finally {
    await fresh.close();
  }
});
