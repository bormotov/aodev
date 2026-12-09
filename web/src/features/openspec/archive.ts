import { sessionGroup } from "../sessions/groupSessions";

/** An archived change name split into its leading date and the rest. */
export interface ParsedArchiveName {
  date: string | null;
  name: string;
}

const DATED_NAME = /^(\d{4}-\d{2}-\d{2})-(.+)$/;

export function parseArchiveName(name: string): ParsedArchiveName {
  const match = DATED_NAME.exec(name);
  if (!match) return { date: null, name };
  const [, date, rest] = match;
  const parsed = new Date(`${date}T00:00:00`);
  if (Number.isNaN(parsed.getTime())) return { date: null, name };
  return { date, name: rest };
}

export interface ArchiveGroup<T> {
  key: string;
  date: string | null;
  label: string;
  items: T[];
}

/**
 * Group archived changes by their leading date, newest first, with undated
 * entries last. Labels use the same local-calendar buckets as the session list.
 */
export function groupArchivedChanges<T extends { name: string }>(
  items: readonly T[],
  now: Date = new Date(),
): ArchiveGroup<T>[] {
  const groups = new Map<string, ArchiveGroup<T>>();
  for (const item of items) {
    const parsed = parseArchiveName(item.name);
    const key = parsed.date ?? "";
    let group = groups.get(key);
    if (!group) {
      group = {
        key: key || "undated",
        date: parsed.date,
        label: parsed.date ? archiveDateLabel(parsed.date, now) : "Undated",
        items: [],
      };
      groups.set(key, group);
    }
    group.items.push(item);
  }
  return [...groups.values()]
    .sort((left, right) => {
      if (left.date === right.date) return 0;
      if (left.date === null) return 1;
      if (right.date === null) return -1;
      return right.date.localeCompare(left.date);
    })
    .map((group) => ({
      ...group,
      items: [...group.items].sort((left, right) =>
        parseArchiveName(left.name).name.localeCompare(
          parseArchiveName(right.name).name,
        ),
      ),
    }));
}

export function archiveDateLabel(date: string, now: Date = new Date()): string {
  const at = new Date(`${date}T12:00:00`);
  if (Number.isNaN(at.getTime())) return date;
  switch (sessionGroup(at.toISOString(), now)) {
    case "today":
      return "Today";
    case "yesterday":
      return "Yesterday";
    case "previous7":
      return at.toLocaleDateString(undefined, { weekday: "short" });
    case "older":
      return at.toLocaleDateString(undefined, {
        year: "numeric",
        month: "short",
        day: "numeric",
      });
  }
}
