import { text as ui } from "../strings";
import { ApiError, responseError } from "./client";
import { retryDelay, type SSEFrame, SSEParser } from "./sse";

export interface StreamOptions {
  url: string;
  token: string;
  signal: AbortSignal;
  onFrame: (frame: SSEFrame) => boolean;
  onOpen?: () => void;
  /**
   * Called when replay fails with `410 events_expired`. Returning
   * `"reconnect"` reopens the stream without the expired cursor. Anything else
   * stops the stream.
   */
  onExpired: () => Promise<"reconnect" | "stop" | undefined>;
  onUnauthorized: () => void;
  onDisconnect: () => void;
  onError?: (error: Error) => void;
}

function wait(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal.aborted) return reject(signal.reason);
    const done = () => {
      signal.removeEventListener("abort", abort);
      resolve();
    };
    const timer = setTimeout(done, ms);
    const abort = () => {
      clearTimeout(timer);
      reject(signal.reason);
    };
    signal.addEventListener("abort", abort, { once: true });
  });
}

export async function streamEvents(options: StreamOptions): Promise<void> {
  let lastId = "";
  let attempt = 0;
  while (!options.signal.aborted) {
    try {
      const headers: Record<string, string> = { Accept: "text/event-stream" };
      if (options.token) headers.Authorization = `Bearer ${options.token}`;
      if (lastId) headers["Last-Event-ID"] = lastId;
      const response = await fetch(options.url, {
        headers,
        signal: options.signal,
        // An expired replay response must never satisfy a fresh connection.
        cache: "no-store",
      });
      if (options.signal.aborted) return;
      if (response.status === 401) {
        options.onUnauthorized();
        return;
      }
      if (response.status === 410) {
        const action = await options.onExpired();
        if (action === "reconnect") {
          lastId = "";
          attempt = 0;
          continue;
        }
        return;
      }
      if (!response.ok) throw await responseError(response);
      if (!response.body) throw new Error(ui.missingStream);
      const parser = new SSEParser();
      const reader = response.body.getReader();
      try {
        options.onOpen?.();
        while (!options.signal.aborted) {
          const { done, value } = await reader.read();
          if (done || options.signal.aborted) break;
          for (const frame of parser.push(value)) {
            const terminal = options.onFrame(frame);
            if (frame.id) lastId = frame.id;
            attempt = 0;
            if (terminal) {
              await reader.cancel();
              return;
            }
          }
        }
      } finally {
        reader.releaseLock();
      }
    } catch (error) {
      if (options.signal.aborted) return;
      if (
        error instanceof SyntaxError ||
        (error instanceof ApiError && error.status < 500)
      ) {
        options.onError?.(error);
        return;
      }
    }
    if (options.signal.aborted) return;
    options.onDisconnect();
    try {
      await wait(retryDelay(attempt++), options.signal);
    } catch {
      return;
    }
  }
}

export { streamEvents as streamTurn };
