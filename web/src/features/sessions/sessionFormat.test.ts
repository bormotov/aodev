import { afterEach, describe, expect, it, vi } from "vitest";
import {
  formatCompactMessageCount,
  formatLastActivity,
  formatMessageCount,
} from "./sessionFormat";

const fixedNow = new Date("2026-11-17T12:00:00Z");

afterEach(() => {
  vi.useRealTimers();
});

describe("formatLastActivity", () => {
  it("shows the local time for sessions updated today", () => {
    vi.setSystemTime(fixedNow);
    expect(formatLastActivity("2026-11-17T10:30:00Z", fixedNow)).toContain(":");
  });

  it("shows Yesterday for the preceding calendar day", () => {
    vi.setSystemTime(fixedNow);
    expect(formatLastActivity("2026-11-16T10:30:00Z", fixedNow)).toBe(
      "Yesterday",
    );
  });

  it("shows the abbreviated weekday within the previous seven days", () => {
    vi.setSystemTime(fixedNow);
    expect(formatLastActivity("2026-11-15T10:30:00Z", fixedNow)).toBe("Sun");
  });

  it("shows the local date for older sessions", () => {
    vi.setSystemTime(fixedNow);
    expect(formatLastActivity("2026-11-08T10:30:00Z", fixedNow)).toBe(
      "11/8/2026",
    );
  });

  it("treats a future timestamp as today", () => {
    vi.setSystemTime(fixedNow);
    expect(formatLastActivity("2026-11-18T10:30:00Z", fixedNow)).toContain(":");
  });

  it("returns an empty string for an unparseable timestamp", () => {
    vi.setSystemTime(fixedNow);
    expect(formatLastActivity("not-a-date", fixedNow)).toBe("");
  });
});

describe("formatMessageCount", () => {
  it("uses the singular form for one message", () => {
    expect(formatMessageCount(1)).toBe("1 message");
  });

  it("uses the plural form otherwise", () => {
    expect(formatMessageCount(0)).toBe("0 messages");
    expect(formatMessageCount(4)).toBe("4 messages");
  });
});

describe("formatCompactMessageCount", () => {
  it("wraps the count in square brackets", () => {
    expect(formatCompactMessageCount(1)).toBe("[1]");
    expect(formatCompactMessageCount(4)).toBe("[4]");
  });
});
