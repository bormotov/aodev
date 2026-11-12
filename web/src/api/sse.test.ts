import { describe, expect, it } from "vitest";
import { retryDelay, SSEParser } from "./sse";

describe("SSEParser", () => {
  it("handles byte splits, CRLF, comments and multiline data", () => {
    const bytes = new TextEncoder().encode(
      ": heartbeat\r\nid: 7\r\nevent: model.delta\r\ndata: hé\r\ndata: llo\r\n\r\n",
    );
    const parser = new SSEParser();
    const frames = [...bytes].flatMap((byte) =>
      parser.push(Uint8Array.of(byte)),
    );
    expect(frames).toEqual([
      { id: "7", event: "model.delta", data: "hé\nllo" },
    ]);
  });
  it("retains event id and waits for a complete frame", () => {
    const parser = new SSEParser();
    const encode = (s: string) => new TextEncoder().encode(s);
    expect(parser.push(encode("id: 3\ndata: first\n\n"))).toHaveLength(1);
    expect(parser.push(encode("data: next\n"))).toHaveLength(0);
    expect(parser.push(encode("\n"))[0].id).toBe("3");
  });
  it("caps exponential backoff with jitter", () => {
    expect(retryDelay(0, () => 0)).toBe(250);
    expect(retryDelay(100, () => 1)).toBe(30000);
  });
});
