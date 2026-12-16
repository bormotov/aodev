// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { QuestionFormCard } from "./QuestionCard";
import type { QuestionDraft, UserInputRequest } from "./userInput";

afterEach(() => {
  cleanup();
});

const request: UserInputRequest = {
  id: "uir-1",
  turn_id: "turn-1",
  questions: [
    {
      id: "q-environment",
      text: "Which environment should I deploy to?",
      mode: "single",
      options: [
        {
          id: "opt-staging",
          label: "Staging",
          description: "Pre-production environment",
        },
        { id: "opt-production", label: "Production" },
      ],
    },
    {
      id: "q-checks",
      text: "Which checks should run before the deploy?",
      mode: "multiple",
      options: [
        { id: "opt-unit", label: "Unit tests" },
        { id: "opt-integration", label: "Integration tests" },
      ],
    },
  ],
};

function Harness({
  onSubmit,
  onDismiss,
  card = request,
  busy = false,
  error = "",
  branching = false,
}: {
  onSubmit: (answers: unknown) => void;
  onDismiss: () => void;
  card?: UserInputRequest;
  busy?: boolean;
  error?: string;
  branching?: boolean;
}) {
  const [drafts, setDrafts] = useState<Record<string, QuestionDraft>>({});
  return (
    <QuestionFormCard
      request={card}
      drafts={drafts}
      onDraftChange={(id, draft) =>
        setDrafts((previous) => ({ ...previous, [id]: draft }))
      }
      onSubmit={onSubmit}
      onDismiss={onDismiss}
      busy={busy}
      error={error}
      sourceLabel="Writer"
      branching={branching}
    />
  );
}

it("groups single and multiple choices with descriptions, a free-text field and both actions", () => {
  render(<Harness onSubmit={() => {}} onDismiss={() => {}} />);
  const [first, second] = screen.getAllByRole("group");
  expect(first).toHaveAccessibleName("Which environment should I deploy to?");
  expect(second).toHaveAccessibleName(
    "Which checks should run before the deploy?",
  );
  expect(first.querySelectorAll('input[type="radio"]')).toHaveLength(2);
  expect(second.querySelectorAll(".question-options input")).toHaveLength(2);
  expect(
    second.querySelectorAll(".question-free-text-toggle input"),
  ).toHaveLength(1);
  expect(screen.getByText("Pre-production environment")).toBeTruthy();
  expect(screen.getAllByText("Answer with your own text")).toHaveLength(2);
  expect(screen.getAllByText("Your answer")).toHaveLength(2);
  expect(
    screen.getByRole("button", { name: "Submit answers" }),
  ).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Dismiss" })).toBeInTheDocument();
  expect(screen.getByText("Questions from Writer")).toBeTruthy();
});

it("is operable with the keyboard", async () => {
  const user = userEvent.setup();
  const onSubmit = vi.fn();
  render(<Harness onSubmit={onSubmit} onDismiss={() => {}} />);
  const radios = screen.getAllByRole("radio");
  radios[0].focus();
  await user.keyboard(" ");
  expect(radios[0]).toBeChecked();
  const toggle = screen.getAllByRole("checkbox", {
    name: "Answer with your own text",
  })[0];
  toggle.focus();
  await user.keyboard(" ");
  expect(toggle).toBeChecked();
  const textField = screen.getAllByLabelText("Your answer")[0];
  expect(textField).toBeEnabled();
  await user.click(textField);
  await user.type(textField, "staging please");
  expect(textField).toHaveValue("staging please");
  // The second question is answered through its option controls.
  await user.click(screen.getByRole("checkbox", { name: /Unit tests/ }));
  await user.click(screen.getByRole("button", { name: "Submit answers" }));
  await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
  expect(onSubmit).toHaveBeenCalledWith([
    { question_id: "q-environment", text: "staging please" },
    { question_id: "q-checks", option_ids: ["opt-unit"] },
  ]);
});

it("submits mixed option and free-text answers as one atomic payload", async () => {
  const user = userEvent.setup();
  const onSubmit = vi.fn();
  render(<Harness onSubmit={onSubmit} onDismiss={() => {}} />);
  await user.click(screen.getByRole("radio", { name: /Staging/ }));
  const secondToggle = screen.getAllByRole("checkbox", {
    name: "Answer with your own text",
  })[1];
  await user.click(secondToggle);
  const secondField = screen.getAllByLabelText("Your answer")[1];
  await user.type(secondField, "Unit tests only");
  await user.click(screen.getByRole("button", { name: "Submit answers" }));
  expect(onSubmit).toHaveBeenCalledTimes(1);
  expect(onSubmit).toHaveBeenCalledWith([
    { question_id: "q-environment", option_ids: ["opt-staging"] },
    { question_id: "q-checks", text: "Unit tests only" },
  ]);
});

it("blocks an incomplete submission with an explanation", async () => {
  const user = userEvent.setup();
  const onSubmit = vi.fn();
  render(<Harness onSubmit={onSubmit} onDismiss={() => {}} />);
  await user.click(screen.getByRole("radio", { name: /Production/ }));
  await user.click(screen.getByRole("button", { name: "Submit answers" }));
  expect(onSubmit).not.toHaveBeenCalled();
  expect(screen.getByRole("alert")).toHaveTextContent(
    "Answer every question before submitting.",
  );
});

it("keeps both actions and the controls disabled while a submission is in flight", () => {
  render(<Harness onSubmit={() => {}} onDismiss={() => {}} busy />);
  expect(screen.getByRole("button", { name: "Submitting…" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Dismiss" })).toBeDisabled();
  expect(screen.getAllByRole("radio")[0]).toBeDisabled();
});

it("keeps the branch choice separate from question selection", async () => {
  const user = userEvent.setup();
  const onSubmit = vi.fn();
  render(<Harness onSubmit={onSubmit} onDismiss={() => {}} branching />);
  const branch = screen.getByRole("switch", { name: "New session" });
  expect(screen.getAllByRole("checkbox")).toHaveLength(4);
  await user.click(branch);
  await user.click(screen.getByRole("radio", { name: /Staging/ }));
  await user.click(screen.getByRole("checkbox", { name: /Unit tests/ }));
  await user.click(screen.getByRole("button", { name: "Submit answers" }));
  expect(onSubmit).toHaveBeenCalledWith(
    [
      { question_id: "q-environment", option_ids: ["opt-staging"] },
      { question_id: "q-checks", option_ids: ["opt-unit"] },
    ],
    true,
  );
});

it("shows a reported failure without clearing the draft", async () => {
  const user = userEvent.setup();
  render(
    <Harness
      onSubmit={() => {}}
      onDismiss={() => {}}
      error="Could not submit the answers. Your entries were kept; try again."
    />,
  );
  await user.click(screen.getByRole("radio", { name: /Staging/ }));
  expect(screen.getByRole("alert")).toHaveTextContent("kept; try again");
  expect(screen.getAllByRole("radio")[0]).toBeChecked();
});

it("renders authored question text, labels and descriptions literally", () => {
  render(
    <Harness
      onSubmit={() => {}}
      onDismiss={() => {}}
      card={{
        id: "uir-markup",
        turn_id: "turn-1",
        questions: [
          {
            id: "q-markup",
            text: "Deploy <script>alert(1)</script> to https://example.test?",
            mode: "single",
            options: [
              { id: "opt-a", label: "<b>bold</b>" },
              {
                id: "opt-b",
                label: "Later",
                description: "See <a href='https://example.test'>docs</a>",
              },
            ],
          },
        ],
      }}
    />,
  );
  expect(document.querySelector("script")).toBeNull();
  expect(document.querySelector("a")).toBeNull();
  expect(document.querySelector("b")).toBeNull();
  const card = screen.getByRole("form", { name: "Questions from Writer" });
  expect(card).toHaveTextContent(
    "Deploy <script>alert(1)</script> to https://example.test?",
  );
  expect(card).toHaveTextContent("<b>bold</b>");
  expect(card).toHaveTextContent("See <a href=");
});
