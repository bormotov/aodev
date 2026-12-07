// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { StructuredTree } from "./StructuredTree";

afterEach(cleanup);

it("opens the root and keeps nested containers collapsed", () => {
  const { container } = render(
    <StructuredTree value={{ outer: { inner: "value" } }} />,
  );
  const nodes = Array.from(
    container.querySelectorAll<HTMLDetailsElement>("details.tree-node"),
  );
  expect(nodes).toHaveLength(2);
  expect(nodes[0].open).toBe(true);
  expect(nodes[1].open).toBe(false);
});

it("reveals a nested value when its container is expanded", () => {
  const { container } = render(
    <StructuredTree value={{ outer: { inner: "hidden value" } }} />,
  );
  const nested =
    container.querySelectorAll<HTMLDetailsElement>("details.tree-node")[1];
  expect(nested.open).toBe(false);

  fireEvent.click(nested.querySelector("summary") as HTMLElement);

  expect(nested.open).toBe(true);
  expect(screen.getByText('"hidden value"')).toBeTruthy();
});

it("shows array indexes and container shapes", () => {
  const { container } = render(
    <StructuredTree value={{ items: ["one", "two"] }} />,
  );
  expect(screen.getByText("{1}")).toBeTruthy();
  expect(screen.getByText("[2]")).toBeTruthy();
  expect(screen.getByText("0")).toBeTruthy();
  expect(screen.getByText("1")).toBeTruthy();
  expect(container.textContent).toContain('"one"');
});

it("marks circular references instead of recursing", () => {
  const value: Record<string, unknown> = { name: "loop" };
  value.self = value;
  const { container } = render(<StructuredTree value={value} />);
  expect(container.textContent).toContain("[circular]");
});

it("renders empty containers without a disclosure", () => {
  const { container } = render(
    <StructuredTree value={{ object: {}, array: [] }} />,
  );
  expect(screen.getByText("{}")).toBeTruthy();
  expect(screen.getByText("[]")).toBeTruthy();
  expect(container.querySelectorAll("details.tree-node")).toHaveLength(1);
});
