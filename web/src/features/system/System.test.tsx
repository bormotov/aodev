// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { System } from "./System";

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
}));
vi.mock("../../api/client", async (original) => ({
  ...(await original()),
  createApi: () => ({
    GET: mocks.get,
    POST: mocks.post,
  }),
}));

const connection = {
  baseUrl: "http://localhost/v1",
  token: "",
  implementation: "test",
  version: "1.0.0",
  capabilities: ["sessions"],
};

function renderSystem() {
  return render(<System connection={connection} />);
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it("shows a System snapshot, backends and connection information", async () => {
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info") {
      return {
        data: {
          implementation: "aodev",
          version: "0.1.0",
          capabilities: ["sessions", "backends"],
        },
      };
    }
    if (path === "/backends") {
      return { data: { backends: [{ id: "stub", kind: "stub" }] } };
    }
    return { data: undefined };
  });
  renderSystem();
  await screen.findByText("aodev");
  await screen.findByText("0.1.0");
  await screen.findByText("sessions, backends");
  await screen.findByText("http://localhost/v1");
  await screen.findByText("no");
});

it("renders a backend card and links to its detail page", async () => {
  mocks.get.mockImplementation(async (path: string) => {
    if (path === "/info") {
      return {
        data: {
          implementation: "aodev",
          version: "0.1.0",
          capabilities: ["sessions", "backends"],
        },
      };
    }
    if (path === "/backends") {
      return { data: { backends: [{ id: "stub", kind: "stub" }] } };
    }
    return { data: undefined };
  });
  renderSystem();
  const link = await screen.findByText("stub");
  expect(link.closest("a")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Check" })).toBeTruthy();
});

it("shows an empty state when there are no backends", async () => {
  mocks.get.mockImplementation(async () => ({
    data: { backends: [] },
  }));
  renderSystem();
  expect(await screen.findByText("No sessions yet.")).toBeTruthy();
});

it("displays an error message when the request fails", async () => {
  mocks.get.mockImplementationOnce(async () => {
    throw new Error("network down");
  });
  renderSystem();
  expect(await screen.findByRole("alert")).toBeTruthy();
});

it("records requests when the refresh button is pressed", async () => {
  const calls: string[] = [];
  mocks.get.mockImplementation(async (path: string) => {
    calls.push(path);
    return { data: undefined };
  });
  renderSystem();
  await screen.findByRole("button", { name: "Refresh" });
  fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
  await vi.waitFor(() => expect(calls).toContain("/info"));
  expect(calls).toContain("/backends");
});

it("renders a seeded backend card", async () => {
  mocks.get.mockImplementation(async () => ({
    data: { backends: [{ id: "stub", kind: "stub" }] },
  }));
  renderSystem();
  await screen.findByText("stub");
});
