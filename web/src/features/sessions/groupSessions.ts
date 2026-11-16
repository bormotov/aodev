/**
 * Loaded-session grouping and filtering.
 *
 * Grouping uses local calendar dates, not UTC or elapsed milliseconds, so a
 * session updated just before local midnight on the preceding day is
 * Yesterday regardless of the server's timezone. Filtering only ever sees the
 * sessions already loaded by paging; it is not a server-side search.
 */

export type SessionGroupKey = "today" | "yesterday" | "previous7" | "older";

export const SESSION_GROUP_ORDER: readonly SessionGroupKey[] = [
  "today",
  "yesterday",
  "previous7",
  "older",
];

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

export function groupSessions<T extends DatableSession>(
  items: readonly T[],
  now: Date,
): { key: SessionGroupKey; items: T[] }[] {
  const groups = new Map<SessionGroupKey, T[]>();
  for (const item of items) {
    const key = sessionGroup(item.updated_at, now);
    const group = groups.get(key);
    if (group) group.push(item);
    else groups.set(key, [item]);
  }
  return SESSION_GROUP_ORDER.flatMap((key) => {
    const group = groups.get(key);
    return group ? [{ key, items: group }] : [];
  });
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
