// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import {
  __resetRequestStatusForTesting,
  onRequestStatusChange,
  readRequestStatus,
  requestFailed,
  requestStarted,
  requestSucceeded,
} from "./requestStatus";

beforeEach(() => {
  __resetRequestStatusForTesting();
});

afterEach(() => {
  vi.restoreAllMocks();
});

it("starts as unknown", () => {
  expect(readRequestStatus()).toBe("unknown");
});

it("transitions from unknown to pending on start, then ok on success", () => {
  const statuses: string[] = [];
  const unsubscribe = onRequestStatusChange((s) => statuses.push(s));

  // Subscriber receives the current status immediately.
  expect(statuses).toEqual(["unknown"]);
  statuses.length = 0;

  requestStarted();
  requestSucceeded();

  expect(statuses).toEqual(["pending", "ok"]);
  expect(readRequestStatus()).toBe("ok");
  unsubscribe();
});

it("records an error for an unsuccessful HTTP outcome", () => {
  const statuses: string[] = [];
  const unsubscribe = onRequestStatusChange((s) => statuses.push(s));

  expect(statuses).toEqual(["unknown"]);
  statuses.length = 0;

  requestStarted();
  requestFailed();

  expect(statuses).toEqual(["pending", "error"]);
  expect(readRequestStatus()).toBe("error");
  unsubscribe();
});

it("orders concurrent requests by completion time", () => {
  const statuses: string[] = [];
  const unsubscribe = onRequestStatusChange((s) => statuses.push(s));

  expect(statuses).toEqual(["unknown"]);
  statuses.length = 0;

  // Request A starts first, but request B completes first.
  requestStarted(); // A starts -> pending
  requestStarted(); // B starts -> pending (no change)
  requestSucceeded(); // B completes first -> ok
  requestFailed(); // A completes last -> error

  expect(statuses).toEqual(["pending", "ok", "error"]);
  expect(readRequestStatus()).toBe("error");
  unsubscribe();
});

it("does not notify subscribers when status is unchanged", () => {
  const listener = vi.fn();
  const unsubscribe = onRequestStatusChange(listener);

  // Initial notification on subscribe.
  expect(listener).toHaveBeenCalledTimes(1);

  requestStarted(); // pending -> new, notifies
  requestStarted(); // pending -> same, no notify
  expect(listener).toHaveBeenCalledTimes(2);

  unsubscribe();
});
