const whole = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 0 });
const short = new Intl.NumberFormat("ru-RU", { notation: "compact", maximumFractionDigits: 1 });
// Bank time has no zone in the CSV. It is read and printed as UTC so it never shifts.
const utc = (options: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat("ru-RU", { timeZone: "UTC", ...options });
const full = utc({ day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
const day = utc({ day: "numeric", month: "long" });
const clock = utc({ hour: "2-digit", minute: "2-digit" });

export function parseTime(value: string): number {
  const iso = value.trim().replace(" ", "T");
  return Date.parse(/(Z|[+-]\d{2}:?\d{2})$/i.test(iso) ? iso : iso.includes("T") ? `${iso}Z` : iso);
}

export const count = (n: number) => whole.format(n);
export const money = (n: number) => `${whole.format(n)}\u00a0₸`;
export const moneyShort = (n: number) => `${short.format(n)}\u00a0₸`;
export const dateTime = (value: string) => full.format(parseTime(value)).replace(",", "");
export const dayMonth = (value: string) => day.format(parseTime(value));
export const clockTime = (value: string) => clock.format(parseTime(value));

export function plural(n: number, one: string, few: string, many: string): string {
  const d = n % 10;
  const h = n % 100;
  if (d === 1 && h !== 11) return one;
  if (d >= 2 && d <= 4 && (h < 12 || h > 14)) return few;
  return many;
}
export const counted = (n: number, one: string, few: string, many: string) => `${count(n)}\u00a0${plural(n, one, few, many)}`;

export function duration(ms: number): string {
  const minutes = Math.round(ms / 60_000);
  const h = Math.floor(minutes / 60);
  if (!h) return `${minutes}\u00a0мин`;
  return minutes % 60 ? `${h}\u00a0ч ${minutes % 60}\u00a0мин` : `${h}\u00a0ч`;
}

export const CHANNEL: Record<string, string> = {
  mobile: "Приложение", web: "Сайт", card: "Карта", atm: "Банкомат",
};
export const channelName = (value: string) => CHANNEL[value] ?? value;
