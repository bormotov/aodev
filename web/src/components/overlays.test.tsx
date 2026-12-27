// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import {
  cleanup,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Ellipsis } from "lucide-react";
import { afterEach, expect, it, vi } from "vitest";
import {
  ConfirmDialog,
  Menu,
  Popover,
  Tooltip,
  TooltipProvider,
} from "./overlays";
import { Button, IconButton } from "./ui";

afterEach(cleanup);

it("opens a named icon menu from the keyboard and returns focus on Escape", async () => {
  const user = userEvent.setup();
  const onRename = vi.fn();
  render(
    <Menu.Root>
      <Menu.Trigger asChild>
        <IconButton label="Session actions">
          <Ellipsis aria-hidden="true" />
        </IconButton>
      </Menu.Trigger>
      <Menu.Content>
        <Menu.Item disabled>Copy</Menu.Item>
        <Menu.Item onSelect={onRename}>Rename</Menu.Item>
      </Menu.Content>
    </Menu.Root>,
  );
  const trigger = screen.getByRole("button", { name: "Session actions" });
  await user.tab();
  await user.keyboard("{ArrowDown}");
  const menu = await screen.findByRole("menu", { name: "Session actions" });
  const rename = within(menu).getByRole("menuitem", { name: "Rename" });
  await waitFor(() => expect(rename).toHaveFocus());
  await user.keyboard("{Escape}");
  await waitFor(() => expect(menu).not.toBeInTheDocument());
  expect(trigger).toHaveFocus();
  expect(onRename).not.toHaveBeenCalled();

  await user.keyboard("{ArrowDown}");
  await waitFor(() => {
    expect(screen.getByRole("menuitem", { name: "Rename" })).toHaveFocus();
  });
  await user.keyboard("{Enter}");
  expect(onRename).toHaveBeenCalledOnce();
});

it("names a popover and restores focus to its trigger after Escape", async () => {
  const user = userEvent.setup();
  render(
    <Popover.Root>
      <Popover.Trigger asChild>
        <Button>Details</Button>
      </Popover.Trigger>
      <Popover.Content label="Conversation details">
        <Popover.Close asChild>
          <Button>Close details</Button>
        </Popover.Close>
      </Popover.Content>
    </Popover.Root>,
  );

  const trigger = screen.getByRole("button", { name: "Details" });
  await user.tab();
  await user.keyboard("{Enter}");
  const popover = await screen.findByRole("dialog", {
    name: "Conversation details",
  });
  expect(
    within(popover).getByRole("button", { name: "Close details" }),
  ).toHaveFocus();
  await user.keyboard("{Escape}");
  await waitFor(() => expect(popover).not.toBeInTheDocument());
  await waitFor(() => expect(trigger).toHaveFocus());
});

it("shows a tooltip on keyboard focus and dismisses it without moving focus", async () => {
  const user = userEvent.setup();
  render(
    <TooltipProvider>
      <Tooltip text="Tuesday, 17 November at 10:00">
        <Button>10:00</Button>
      </Tooltip>
    </TooltipProvider>,
  );

  const trigger = screen.getByRole("button", { name: "10:00" });
  await user.tab();
  const tooltip = await screen.findByRole("tooltip");
  expect(trigger).toHaveAccessibleDescription(tooltip.textContent ?? "");
  await user.keyboard("{Escape}");
  await waitFor(() => expect(tooltip).not.toBeInTheDocument());
  expect(trigger).toHaveFocus();
});

it("focuses Cancel in a labelled confirmation and confirms only on request", async () => {
  const user = userEvent.setup();
  const onConfirm = vi.fn();
  render(
    <ConfirmDialog
      trigger={<Button>Delete</Button>}
      title="Delete session?"
      description="This will remove the conversation."
      cancelLabel="Cancel"
      confirmLabel="Delete session"
      onConfirm={onConfirm}
    />,
  );

  const trigger = screen.getByRole("button", { name: "Delete" });
  await user.tab();
  await user.keyboard("{Enter}");
  const dialog = await screen.findByRole("dialog", { name: "Delete session?" });
  expect(dialog).toHaveAccessibleDescription(
    "This will remove the conversation.",
  );
  expect(within(dialog).getByRole("button", { name: "Cancel" })).toHaveFocus();
  await user.keyboard("{Escape}");
  await waitFor(() => expect(dialog).not.toBeInTheDocument());
  await waitFor(() => expect(trigger).toHaveFocus());
  expect(onConfirm).not.toHaveBeenCalled();

  await user.keyboard("{Enter}");
  await screen.findByRole("dialog", { name: "Delete session?" });
  const confirm = within(screen.getByRole("dialog")).getByRole("button", {
    name: "Delete session",
  });
  expect(confirm).toHaveClass("btn-danger-fill");
  expect(within(screen.getByRole("dialog")).getAllByRole("button")[0]).toBe(
    confirm,
  );
  await user.tab({ shift: true });
  expect(confirm).toHaveFocus();
  await user.keyboard("{Enter}");
  expect(onConfirm).toHaveBeenCalledOnce();
  await waitFor(() => expect(trigger).toHaveFocus());
});
