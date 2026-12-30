import { expect, it } from "vitest";
import { parseCalendarDate } from "./calendarDate";

it.each([
  "0001-01-01",
  "2000-02-29",
  "2024-02-29",
  "9999-12-31",
])("keeps %s as a calendar day", (value) =>
  expect(parseCalendarDate(value)).toBe(value));

it.each([
  undefined,
  null,
  20261209,
  "0000-01-01",
  "1900-02-29",
  "2026-02-29",
  "2026-04-31",
  "2026-13-01",
  "2026-12-00",
  "2026-2-09",
  "2026-12-09\n",
  "2026-12-09T00:00:00Z",
])("treats %s as an unknown date", (value) => {
  expect(parseCalendarDate(value)).toBeNull();
});
