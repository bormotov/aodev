export interface SSEFrame {
  event: string;
  data: string;
  id: string;
}

/** Incremental UTF-8 SSE decoder. Incomplete final frames are not dispatched. */
export class SSEParser {
  private decoder = new TextDecoder();
  private buffer = "";
  private event = "";
  private data: string[] = [];
  private id = "";

  push(bytes: Uint8Array): SSEFrame[] {
    this.buffer += this.decoder.decode(bytes, { stream: true });
    const frames: SSEFrame[] = [];
    while (true) {
      const match = /\r\n|\r|\n/.exec(this.buffer);
      if (
        !match ||
        (match[0] === "\r" && match.index === this.buffer.length - 1)
      )
        break;
      const line = this.buffer.slice(0, match.index);
      this.buffer = this.buffer.slice(match.index + match[0].length);
      if (!line) {
        if (this.data.length)
          frames.push({
            event: this.event || "message",
            data: this.data.join("\n"),
            id: this.id,
          });
        this.event = "";
        this.data = [];
      } else if (!line.startsWith(":")) {
        const colon = line.indexOf(":");
        const field = colon < 0 ? line : line.slice(0, colon);
        let value = colon < 0 ? "" : line.slice(colon + 1);
        if (value.startsWith(" ")) value = value.slice(1);
        if (field === "data") this.data.push(value);
        else if (field === "event") this.event = value;
        else if (field === "id" && !value.includes("\0")) this.id = value;
      }
    }
    return frames;
  }
}

export function retryDelay(attempt: number, random = Math.random): number {
  return (
    Math.min(30_000, 500 * 2 ** Math.min(attempt, 10)) * (0.5 + random() * 0.5)
  );
}
