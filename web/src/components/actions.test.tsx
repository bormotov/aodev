// @vitest-environment jsdom
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { FormActions, InlineActions } from "./actions";
import { Button } from "./ui";

afterEach(cleanup);

it("renders present actions in order with disabled primary emphasis", () => {
  render(
    <FormActions optOut={<Button>Cancel</Button>}>
      <Button variant="primary" disabled>
        Save
      </Button>
      {false && <Button>Delete</Button>}
    </FormActions>,
  );
  const buttons = screen.getAllByRole("button");
  expect(buttons.map((button) => button.textContent)).toEqual([
    "Save",
    "Cancel",
  ]);
  expect(buttons[0].classList.contains("btn-primary")).toBe(true);
  expect((buttons[0] as HTMLButtonElement).disabled).toBe(true);
  expect(buttons[1].parentElement?.className).toBe("action-opt-out");
});

it("keeps local actions separate and omits absent opt-outs", () => {
  const { container } = render(
    <form>
      <InlineActions>
        <Button size="sm">Add</Button>
      </InlineActions>
      <FormActions>
        <Button variant="primary" type="submit">
          Create
        </Button>
      </FormActions>
    </form>,
  );
  const finalActions = container.querySelector(".final-actions") as HTMLElement;
  expect(
    within(finalActions)
      .getAllByRole("button")
      .map((button) => button.textContent),
  ).toEqual(["Create"]);
  expect(container.querySelector(".action-opt-out")).toBeNull();
});
