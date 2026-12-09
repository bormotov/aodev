// @vitest-environment jsdom
import { expect, it } from "vitest";
import { groupArchivedChanges, parseArchiveName } from "./archive";

it("splits a leading date from the archived change name", () => {
  expect(parseArchiveName("2026-01-01-old-change")).toEqual({
    date: "2026-01-01",
    name: "old-change",
  });
  expect(parseArchiveName("old change")).toEqual({
    date: null,
    name: "old change",
  });
  expect(parseArchiveName("2026-13-01-invalid")).toEqual({
    date: null,
    name: "2026-13-01-invalid",
  });
});

it("groups archived changes by date, newest first with undated last", () => {
  const groups = groupArchivedChanges(
    [
      { name: "2026-11-20-older-change" },
      { name: "2026-12-09-new-change" },
      { name: "2026-11-20-another-change" },
      { name: "undated-change" },
    ],
    new Date("2026-12-09T12:00:00"),
  );
  expect(groups.map((group) => group.key)).toEqual([
    "2026-12-09",
    "2026-11-20",
    "undated",
  ]);
  expect(groups[0].label).toBe("Today");
  expect(groups[1].items.map((item) => item.name)).toEqual([
    "2026-11-20-another-change",
    "2026-11-20-older-change",
  ]);
  expect(groups[2].label).toBe("Undated");
});
