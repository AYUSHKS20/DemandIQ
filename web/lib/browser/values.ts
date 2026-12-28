/**
 * Turns text cells into dates, numbers and yes/no values, by the same rules as
 * src/workspace/values.py. NaN means that a cell cannot be read. It never becomes zero.
 */
const BLANKS = new Set(["", "-", "--", "na", "n/a", "#n/a", "nan", "null", "none", "nil"]);
const YES = new Set(["yes", "y", "true", "t"]);
const NO = new Set(["no", "n", "false", "f"]);
const CURRENCY = /^(?:₹|\$|€|£|rs\.?|inr|usd)\s*|\s*(?:\/-|₹|€|inr|usd)$/gi;
// Commas may group digits as 1,234,567 or, in India, 12,34,567. "12,5" is refused.
const NUMBER = /^(?!e)[+-]?(?=\.?\d)(?:\d+|\d{1,3}(?:,\d{2,3})*,\d{3})?(?:\.\d*)?(?:e[+-]?\d+)?$/i;
const ISO = /^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$/;
const NUMERIC = /^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4}|\d{2})$/;
const NAMED = /^(\d{1,2})[-/. ]?([A-Za-z]{3,9})[-/., ]*(\d{4}|\d{2})$/;
const TIME = /[T ]\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:\s*[AaPp][Mm])?Z?$/;
const MONTHS = new Map(
  "jan january,feb february,mar march,apr april,may,jun june,jul july,aug august,sep sept september,oct october,nov november,dec december"
    .split(",").flatMap((names, i) => names.split(" ").map((name) => [name, i + 1] as const)),
);
const DAY = 86_400_000;

export type Order = "dmy" | "mdy" | null;
export const isBlank = (cell: string) => BLANKS.has(cell.toLowerCase());

/** Hindi, Bengali, Arabic and other digits as ordinary ones. */
function plainDigits(text: string): string {
  if (!/[^\x00-\x7f]/.test(text)) return text;
  return text.replace(/\p{Nd}/gu, (digit) => {
    const code = digit.codePointAt(0)!;
    let zero = code;
    while (/\p{Nd}/u.test(String.fromCodePoint(zero - 1))) zero--;
    return String((code - zero) % 10);
  });
}

/** Accepts currency signs, grouped digits and (5) for minus five. */
export function toNumber(cell: string): number {
  let text = plainDigits(cell);
  const negative = text.startsWith("(") && text.endsWith(")");
  text = (negative ? text.slice(1, -1) : text).replace(CURRENCY, "").trim();
  if (!NUMBER.test(text)) return NaN;
  const value = Number(text.replaceAll(",", ""));
  if (!Number.isFinite(value)) return NaN;
  return negative ? -value : value;
}

/** Yes/no words, or numbers where anything above zero means yes. Null cannot be read. */
export function toFlag(cell: string): boolean | null {
  const text = cell.toLowerCase(), number = toNumber(cell.replace(/%$/, ""));
  if (NO.has(text) || number === 0) return false;
  return YES.has(text) || number > 0 ? true : null;
}

const dateText = (cell: string) => plainDigits(cell).replace(TIME, "").trim();
const fullYear = (text: string) => Number(text) + (text.length === 2 ? 2000 : 0);

/** Days since 1970 without the time. `order` applies to dates such as 03/04/2026. */
export function toDay(cell: string, order: Order): number {
  const text = dateText(cell);
  let year = NaN, month = NaN, day = NaN;
  let match = ISO.exec(text);
  if (match) [year, month, day] = [Number(match[1]), Number(match[2]), Number(match[3])];
  else if ((match = NUMERIC.exec(text))) {
    const [first, second] = [Number(match[1]), Number(match[2])];
    [year, month, day] = [fullYear(match[3]), order === "mdy" ? first : second, order === "mdy" ? second : first];
  } else if ((match = NAMED.exec(text))) {
    [year, month, day] = [fullYear(match[3]), MONTHS.get(match[2].toLowerCase()) ?? NaN, Number(match[1])];
  }
  // Exports use dates such as 9999-12-31 for "never".
  if (!(year >= 1700 && year <= 2200)) return NaN;
  const date = new Date(Date.UTC(year, month - 1, day));
  return date.getUTCMonth() === month - 1 && date.getUTCDate() === day ? date.getTime() / DAY : NaN;
}

export const isoDay = (day: number) => new Date(day * DAY).toISOString().slice(0, 10);

/**
 * The date order when the dates prove it, or null when no date needs deciding. Otherwise says
 * why it is unclear. 03/04/2026 is 3 April in India and 4 March in the USA, and a wrong guess
 * would silently move sales between months.
 */
export function findDateOrder(cells: Iterable<string>): { order: Order } | { unclear: string } {
  let example = "", dayFirst = false, monthFirst = false;
  for (const cell of new Set(cells)) {
    const match = NUMERIC.exec(dateText(cell));
    if (!match) continue;
    example ||= match.slice(1).join("/");
    if (Number(match[1]) > 12) dayFirst = true;
    if (Number(match[2]) > 12) monthFirst = true;
  }
  if (!example) return { order: null };
  if (dayFirst !== monthFirst) return { order: dayFirst ? "dmy" : "mdy" };
  const reason = dayFirst ? "both orders appear" : "nothing in the file settles it";
  return { unclear: `Dates such as ${example} could be day first or month first (${reason}). Choose the date order: dmy or mdy` };
}

/** How many different ways of writing dates a column uses. */
export function dateStyles(cells: Iterable<string>): number {
  const found = new Set<RegExp>();
  for (const cell of new Set(cells)) {
    const text = dateText(cell);
    for (const style of [ISO, NUMERIC, NAMED]) if (style.test(text)) found.add(style);
  }
  return found.size;
}

/** Runs `read` once per different value. Sales files repeat the same few values many times. */
export function readAll<T>(cells: string[], read: (cell: string) => T): T[] {
  const known = new Map<string, T>();
  return cells.map((cell) => {
    let value = known.get(cell);
    if (value === undefined) known.set(cell, (value = read(cell)));
    return value;
  });
}
