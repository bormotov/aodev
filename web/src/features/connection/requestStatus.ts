/**
 * Central, credential-free tracking of the most recently completed API request
 * outcome. Observed at the API request boundary so every client call — info,
 * sessions, backends, turns — reports its result in completion order.
 *
 * Starts as "unknown". A network failure or an unsuccessful HTTP response sets
 * "error"; a successful response sets "ok". While a request is in flight the
 * status is "pending", but only completed outcomes are observable to
 * subscribers, so concurrent requests are ordered by completion time.
 */

export type RequestStatus = "unknown" | "pending" | "ok" | "error";

type Listener = (status: RequestStatus) => void;

let status: RequestStatus = "unknown";
const listeners = new Set<Listener>();

export function readRequestStatus(): RequestStatus {
  return status;
}

export function onRequestStatusChange(listener: Listener): () => void {
  listeners.add(listener);
  listener(status);
  return () => {
    listeners.delete(listener);
  };
}

function setRequestStatus(next: RequestStatus): void {
  if (status === next) return;
  status = next;
  for (const listener of listeners) listener(next);
}

export function requestStarted(): void {
  setRequestStatus("pending");
}

export function requestSucceeded(): void {
  setRequestStatus("ok");
}

export function requestFailed(): void {
  setRequestStatus("error");
}

/** Reset module-level state, for testing only. */
export function __resetRequestStatusForTesting(): void {
  status = "unknown";
  listeners.clear();
}
