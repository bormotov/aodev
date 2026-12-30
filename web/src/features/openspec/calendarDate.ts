declare const calendarDate: unique symbol;

export type CalendarDate = string & { readonly [calendarDate]: true };

export function parseCalendarDate(value: unknown): CalendarDate | null {
  if (typeof value !== "string" || value.length !== 10) return null;
  const parts = /^([0-9]{4})-([0-9]{2})-([0-9]{2})$/.exec(value);
  if (!parts) return null;
  const [, yearText, monthText, dayText] = parts;
  const year = Number(yearText);
  const month = Number(monthText);
  const day = Number(dayText);
  if (year < 1 || month < 1 || month > 12 || day < 1) return null;
  const leapYear = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
  const monthLengths = [
    31,
    leapYear ? 29 : 28,
    31,
    30,
    31,
    30,
    31,
    31,
    30,
    31,
    30,
    31,
  ];
  return day <= monthLengths[month - 1] ? (value as CalendarDate) : null;
}
