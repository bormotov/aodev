import { expect, it } from "vitest";
import {
  filterSessions,
  groupSessions,
  type SessionGroupKey,
  sessionGroup,
} from "./groupSessions";

const now = new Date(2026, 0, 15, 10, 0, 0);
const iso = (date: Date) => date.toISOString();

it.each([
  ["today at local midnight", new Date(2026, 0, 15, 0, 0, 0), "today"],
  ["later today", new Date(2026, 0, 15, 9, 59, 0), "today"],
  ["future clock skew", new Date(2026, 0, 16, 8, 0, 0), "today"],
  [
    "just before midnight yesterday",
    new Date(2026, 0, 14, 23, 59, 59),
    "yesterday",
  ],
  ["yesterday at local midnight", new Date(2026, 0, 14, 0, 0, 0), "yesterday"],
  [
    "newest Previous 7 days date",
    new Date(2026, 0, 13, 23, 59, 0),
    "previous7",
  ],
  ["oldest Previous 7 days date", new Date(2026, 0, 7, 0, 0, 0), "previous7"],
  ["first Older date", new Date(2026, 0, 6, 23, 59, 59), "older"],
] as const)("classifies %s", (_label, updated, expected) => {
  expect(sessionGroup(iso(updated), now)).toBe(expected as SessionGroupKey);
});

it("treats an unparseable timestamp as older", () => {
  expect(sessionGroup("not-a-date", now)).toBe("older");
});

it("uses local calendar dates at a midnight boundary regardless of UTC", () => {
  // Both dates are local constructions; their UTC instants may fall on a
  // different calendar date depending on the machine timezone.
  const localNow = new Date(2026, 0, 15, 0, 30, 0);
  const localYesterday = new Date(2026, 0, 14, 23, 30, 0);
  expect(sessionGroup(iso(localYesterday), localNow)).toBe("yesterday");
  expect(sessionGroup(iso(new Date(2026, 0, 15, 0, 0, 0)), localNow)).toBe(
    "today",
  );
});

it("groups by calendar date across a daylight-saving transition", () => {
  const afterDst = new Date(2026, 2, 9, 12, 0, 0);
  expect(sessionGroup(iso(new Date(2026, 2, 8, 12, 0, 0)), afterDst)).toBe(
    "yesterday",
  );
  expect(sessionGroup(iso(new Date(2026, 2, 7, 12, 0, 0)), afterDst)).toBe(
    "previous7",
  );
});

it("returns groups in fixed order and preserves item order", () => {
  const items = [
    { id: "old", title: "Old", updated_at: iso(new Date(2026, 0, 1)) },
    { id: "today", title: "Today", updated_at: iso(new Date(2026, 0, 15)) },
    {
      id: "yesterday",
      title: "Yesterday",
      updated_at: iso(new Date(2026, 0, 14)),
    },
    {
      id: "today2",
      title: "Today 2",
      updated_at: iso(new Date(2026, 0, 15, 9)),
    },
    { id: "week", title: "Week", updated_at: iso(new Date(2026, 0, 10)) },
  ];
  const groups = groupSessions(items, now);
  expect(groups.map((group) => group.key)).toEqual([
    "today",
    "yesterday",
    "previous7",
    "older",
  ]);
  expect(groups[0].items.map((item) => item.id)).toEqual(["today", "today2"]);
  expect(groups[3].items.map((item) => item.id)).toEqual(["old"]);
});

it("omits empty groups", () => {
  const groups = groupSessions(
    [{ id: "a", title: "A", updated_at: iso(new Date(2026, 0, 15)) }],
    now,
  );
  expect(groups.map((group) => group.key)).toEqual(["today"]);
});

it("filters loaded sessions by title or id without mutating input", () => {
  const items = [
    { id: "s-1", title: "Weekly review", updated_at: iso(now) },
    { id: "s-2", title: "Random chat", updated_at: iso(now) },
  ];
  expect(filterSessions(items, "weekly")).toEqual([items[0]]);
  expect(filterSessions(items, "S-2")).toEqual([items[1]]);
  expect(filterSessions(items, "  ")).toEqual(items);
  expect(filterSessions(items, "missing")).toEqual([]);
  expect(items).toHaveLength(2);
});
