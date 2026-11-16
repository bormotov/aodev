// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  IconButton,
  KeyValueList,
  StatusDot,
} from "./ui";

afterEach(cleanup);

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
