import { sessionGroup } from "./groupSessions";

/**
 * Format a session's last-activity timestamp for compact display.
 *
 * Boundaries use the local calendar (not UTC) relative to `now`, so a session
 * updated just before local midnight on the preceding day is "Yesterday" no
 * matter the server's timezone. Pass a fixed clock in tests to control the
 * boundary deterministically.
 *
 * - today: the local time
 * - yesterday: the word "Yesterday"
 * - within the previous seven days: the abbreviated weekday
 * - older: the local date
 */
export function formatLastActivity(
  updatedAt: string,
  now: Date = new Date(),
): string {
  const updated = new Date(updatedAt);
  if (Number.isNaN(updated.getTime())) return "";
  switch (sessionGroup(updatedAt, now)) {
    case "today":
      return updated.toLocaleTimeString(undefined, {
        hour: "2-digit",
        minute: "2-digit",
      });
    case "yesterday":
      return "Yesterday";
    case "previous7":
      return updated.toLocaleDateString(undefined, { weekday: "short" });
    case "older":
      return updated.toLocaleDateString(undefined);
  }
}

/**
 * Format a message count for compact display, honouring singular vs plural.
 */
export function formatMessageCount(count: number): string {
  return count === 1 ? "1 message" : `${count} messages`;
}

/** Format a message count for the compact session list. */
export function formatCompactMessageCount(count: number): string {
  return `[${count}]`;
}
