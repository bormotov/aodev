import { text as ui } from "../strings";
import { ApiError, responseError } from "./client";
import { retryDelay, type SSEFrame, SSEParser } from "./sse";

export interface StreamOptions {
  url: string;
  token: string;
  signal: AbortSignal;
  onFrame: (frame: SSEFrame) => boolean;
  /**
   * Called when replay fails with `410 events_expired`. Returning
   * `"reconnect"` reopens the stream without the expired cursor so the server
   * replays from its start; anything else stops the stream.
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

export async function streamTurn(options: StreamOptions): Promise<void> {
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
      });
      if (response.status === 401) {
        options.onUnauthorized();
        return;
      }
      if (response.status === 410) {
        const action = await options.onExpired();
        if (action === "reconnect") {
          // Reopen without the expired cursor: the server replays from the
          // start of its retained log.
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
        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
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
    options.onDisconnect();
    try {
      await wait(retryDelay(attempt++), options.signal);
    } catch {
      return;
    }
  }
}
