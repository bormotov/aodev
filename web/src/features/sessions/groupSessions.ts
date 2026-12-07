/**
 * Loaded-session filtering and local date classification.
 *
 * The sidebar groups sessions by project; local calendar dates remain the basis
 * for compact last-activity labels. Filtering only ever sees the sessions
 * already loaded by paging; it is not a server-side search.
 */

export type SessionGroupKey = "today" | "yesterday" | "previous7" | "older";

export interface DatableSession {
  id: string;
  title: string;
  updated_at: string;
}

const DAY_MS = 86_400_000;

/** Local calendar day as a UTC-based day number, immune to DST offsets. */
function localDayNumber(date: Date): number {
  return Math.floor(
    Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()) / DAY_MS,
  );
}

export function sessionGroup(updatedAt: string, now: Date): SessionGroupKey {
  const updated = new Date(updatedAt);
  if (Number.isNaN(updated.getTime())) return "older";
  const days = localDayNumber(now) - localDayNumber(updated);
  // Future timestamps are treated as Today so clock skew cannot create a
  // group that would otherwise never be labelable.
  if (days <= 0) return "today";
  if (days === 1) return "yesterday";
  // The seven calendar dates preceding Yesterday: days 2 through 8.
  if (days <= 8) return "previous7";
  return "older";
}

export function filterSessions<T extends DatableSession>(
  items: readonly T[],
  query: string,
): T[] {
  const needle = query.trim().toLocaleLowerCase();
  if (!needle) return [...items];
  return items.filter((item) =>
    `${item.title} ${item.id}`.toLocaleLowerCase().includes(needle),
  );
}
