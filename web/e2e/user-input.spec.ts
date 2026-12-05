import { expect, test } from "@playwright/test";

import { resetSessions, seedSession } from "./helpers";

test.beforeEach(async ({ request }) => {
  await resetSessions(request);
});

test("answers and dismisses structured questions from the session list", async ({
  page,
  request,
}) => {
  await seedSession(request);
  await page.goto("/#token=e2e-secret");
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();

  // Open the session from the list and ask the structured question.
  await page.getByRole("link", { name: /Untitled/ }).click();
  const composer = page.getByLabel("Message", { exact: true });
  await composer.fill("//ask-user");
  await page.keyboard.press("Enter");

  // One inline card identifies the questions and their options.
  const form = page.getByRole("form", { name: /Questions from/ });
  await expect(form).toHaveCount(1);
  await expect(form).toContainText("Which environment should I deploy to?");
  await expect(form).toContainText(
    "Which checks should run before the deploy?",
  );
  await expect(form).toContainText("Pre-production environment");

  // The session reports its wait in the chat and in the session list, and the
  // active turn keeps the composer disabled with Stop available.
  await expect(page.getByText("Waiting for your answer…")).toBeVisible();
  await expect(
    page.getByRole("link", { name: /waiting for answer/ }),
  ).toBeVisible();
  await expect(composer).toBeDisabled();
  await expect(page.getByRole("button", { name: "Stop" })).toBeVisible();

  // Reload: pending discovery restores exactly one actionable card.
  await page.reload();
  await expect(form).toHaveCount(1);
  await expect(page.getByText("Waiting for your answer…")).toBeVisible();
  await expect(composer).toBeDisabled();

  // Mixed submission: an option answer for one question, free text for the other.
  await page.getByRole("radio", { name: /Staging/ }).check();
  await page
    .getByRole("checkbox", { name: "Answer with your own text" })
    .nth(1)
    .check();
  await page.getByLabel("Your answer").nth(1).fill("Unit tests only");
  await page.getByRole("button", { name: "Submit answers" }).click();

  // The original turn resumes and finishes without another chat message.
  await expect(form).toHaveCount(0);
  await expect(page.getByText("Waiting for your answer…")).toHaveCount(0);
  await expect(page.getByText("Assistant reply completed.")).toBeVisible();
  await expect(page.getByLabel("Message", { exact: true })).toBeEnabled();

  // The transcript keeps the accepted answers as read-only history.
  await expect(page.getByText("Answered", { exact: true })).toHaveCount(1);
  await expect(page.getByText("Staging", { exact: true })).toHaveCount(1);
  await expect(page.getByText("Unit tests only")).toHaveCount(1);

  // Reopening the session later still shows the read-only card.
  await page.reload();
  await expect(page.getByText("Answered", { exact: true })).toHaveCount(1);
  await expect(page.getByText("Staging", { exact: true })).toHaveCount(1);
  await expect(page.getByRole("form", { name: /Questions from/ })).toHaveCount(
    0,
  );

  // Dismissal case: the request resolves declined and stays in history.
  await page.getByLabel("Message", { exact: true }).fill("//ask-user");
  await page.keyboard.press("Enter");
  await expect(form).toHaveCount(1);
  await page.getByRole("button", { name: "Dismiss" }).click();
  await expect(form).toHaveCount(0);
  await expect(page.getByText("Assistant reply completed.")).toHaveCount(1);
  await expect(page.getByText("Dismissed", { exact: true })).toHaveCount(1);

  // The dismissed outcome survives a reload as read-only history.
  await page.reload();
  await expect(page.getByText("Dismissed", { exact: true })).toHaveCount(1);
  await expect(page.getByText("Answered", { exact: true })).toHaveCount(1);
});
