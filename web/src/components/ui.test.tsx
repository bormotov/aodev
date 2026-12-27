// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  IconButton,
  KeyValueList,
  RelationshipList,
  StatusDot,
  Switch,
} from "./ui";

afterEach(cleanup);

it("omits empty relationship groups", () => {
  const { container } = render(<RelationshipList heading="Agents" rows={[]} />);
  expect(container.childElementCount).toBe(0);
});

it("shows all relationship rows and labels only gray status dots", () => {
  const rows = [
    { id: "a", label: "Alpha" },
    { id: "b", label: "Bravo", status: "archived" },
    { id: "c", label: "Charlie" },
    { id: "d", label: "Delta", status: "unavailable" },
    { id: "e", label: "Echo" },
    { id: "f", label: "Foxtrot" },
    { id: "g", label: "Golf" },
  ] as const;
  const { container } = render(
    <RelationshipList heading="Related resources" rows={rows} />,
  );
  const group = screen.getByRole("region", { name: "Related resources (7)" });
  const items = within(group).getAllByRole("listitem");
  expect(items).toHaveLength(7);
  rows.forEach(({ label }, index) => {
    expect(within(items[index]).getByText(label)).toBeTruthy();
    expect(items[index].hidden).toBe(false);
  });
  expect(container.querySelectorAll(".status-dot")).toHaveLength(2);
  expect(
    items[1]
      .querySelector(".status-dot-unknown .status-dot-mark")
      ?.getAttribute("aria-hidden"),
  ).toBe("true");
  expect(
    items[3]
      .querySelector(".status-dot-unknown .status-dot-mark")
      ?.getAttribute("aria-hidden"),
  ).toBe("true");
  expect(
    within(items[1]).getByText("Archived").closest("[aria-hidden=true]"),
  ).toBeNull();
  expect(
    within(items[3]).getByText("Unavailable").closest("[aria-hidden=true]"),
  ).toBeNull();
  expect(
    container.querySelector(
      "a, button, details, input, select, textarea, [tabindex]",
    ),
  ).toBeNull();
});

it("renders buttons with safe defaults and variants", () => {
  const onClick = vi.fn();
  render(
    <Button variant="primary" size="sm" onClick={onClick}>
      Save
    </Button>,
  );
  const button = screen.getByRole("button", { name: "Save" });
  expect(button.getAttribute("type")).toBe("button");
  expect(button.className).toContain("btn-primary");
  expect(button.className).toContain("btn-sm");
  fireEvent.click(button);
  expect(onClick).toHaveBeenCalledOnce();
});

it("gives icon-only controls an accessible name", () => {
  render(<IconButton label="Close navigation">×</IconButton>);
  const button = screen.getByRole("button", { name: "Close navigation" });
  expect(button.getAttribute("title")).toBe("Close navigation");
  expect(button.className).toContain("icon-btn");
});

it("renders an accessible controlled switch with independent reset action", () => {
  const onChange = vi.fn();
  const onReset = vi.fn();
  const { container } = render(
    <>
      <Switch label="Enable memory" checked={false} onChange={onChange} />
      <Button onClick={onReset}>Reset</Button>
    </>,
  );
  const control = screen.getByRole("switch", { name: "Enable memory" });
  expect((control as HTMLInputElement).checked).toBe(false);
  fireEvent.click(screen.getByText("Enable memory"));
  expect(onChange).toHaveBeenCalledOnce();
  expect(onChange).toHaveBeenCalledWith(true);
  fireEvent.click(screen.getByRole("button", { name: "Reset" }));
  expect(onReset).toHaveBeenCalledOnce();
  expect(
    container.querySelector(".ui-switch input")?.getAttribute("disabled"),
  ).toBeNull();
});

it("toggles once with Space and keeps keyboard focus on the switch", async () => {
  const user = userEvent.setup();
  const onChange = vi.fn();
  render(<Switch label="Enable memory" checked={false} onChange={onChange} />);
  const control = screen.getByRole("switch", { name: "Enable memory" });
  await user.tab();
  expect(document.activeElement).toBe(control);
  await user.keyboard(" ");
  expect(onChange).toHaveBeenCalledOnce();
  expect(onChange).toHaveBeenCalledWith(true);
  expect(document.activeElement).toBe(control);
});

it("keeps a disabled switch off when its label is activated", () => {
  const onChange = vi.fn();
  render(
    <Switch
      label="Enable memory"
      checked={false}
      onChange={onChange}
      disabled
    />,
  );
  const control = screen.getByRole("switch", { name: "Enable memory" });
  expect((control as HTMLInputElement).disabled).toBe(true);
  fireEvent.click(screen.getByText("Enable memory"));
  expect(onChange).not.toHaveBeenCalled();
});

it("renders cards, badges and labelled status dots", () => {
  const { container } = render(
    <>
      <Card aria-label="Snapshot">
        <Badge tone="success">Ready</Badge>
      </Card>
      <StatusDot status="error" label="Connection failed" />
    </>,
  );
  expect(screen.getByRole("region", { name: "Snapshot" })).toBeTruthy();
  expect(screen.getByText("Ready").className).toContain("badge-success");
  expect(screen.getByText("Connection failed")).toBeTruthy();
  expect(container.querySelector(".status-dot-error")).toBeTruthy();
});

it("renders key/value pairs as a description list", () => {
  const { container } = render(
    <KeyValueList
      items={[
        { label: "Version", value: "1.0.0" },
        { label: "Base URL", value: "http://localhost/v1" },
      ]}
    />,
  );
  expect(container.querySelector("dl")).toBeTruthy();
  expect(container.querySelectorAll("dt")).toHaveLength(2);
  expect(container.querySelectorAll("dd")).toHaveLength(2);
  expect(screen.getByText("Version")).toBeTruthy();
  expect(screen.getByText("1.0.0")).toBeTruthy();
});

it("renders an empty state with an optional action", () => {
  render(
    <EmptyState
      title="No sessions yet."
      description="Create your first chat."
      headingLevel={3}
      action={<Button>New chat</Button>}
    />,
  );
  expect(
    screen.getByRole("heading", { level: 3, name: "No sessions yet." }),
  ).toBeTruthy();
  expect(screen.getByText("Create your first chat.")).toBeTruthy();
  expect(screen.getByRole("button", { name: "New chat" })).toBeTruthy();
});

it("titles text and busy buttons without changing their names", () => {
  render(
    <>
      <Button>Save</Button>
      <Button disabled aria-busy="true" title="Refresh catalog">
        Refreshing…
      </Button>
    </>,
  );
  expect(screen.getByRole("button", { name: "Save" }).title).toBe("Save");
  const busy = screen.getByRole("button", { name: "Refreshing…" });
  expect(busy.title).toBe("Refresh catalog");
  expect(busy.hasAttribute("disabled")).toBe(true);
});
