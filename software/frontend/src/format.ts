// Dates and numbers in the user's language, always in Jordan time, with Latin digits.
import i18n from "./i18n";

export const TZ = "Asia/Amman";
const locale = () => (i18n.language === "en" ? "en-GB" : "ar-JO-u-nu-latn");

export function fmtNum(v: number | null | undefined, digits = 0): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "–";
  return new Intl.NumberFormat(locale(), { maximumFractionDigits: digits, minimumFractionDigits: 0 }).format(v);
}

export function fmtDateTime(iso: string | null | undefined, opts?: Intl.DateTimeFormatOptions): string {
  if (!iso || !Number.isFinite(Date.parse(iso))) return "–";
  return new Intl.DateTimeFormat(locale(), {
    timeZone: TZ, weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit", ...opts,
  }).format(new Date(iso));
}

export function fmtDay(iso: string | null | undefined): string {
  if (!iso || !Number.isFinite(Date.parse(iso))) return "–";
  return new Intl.DateTimeFormat(locale(), { timeZone: TZ, weekday: "long", day: "numeric", month: "long" })
    .format(new Date(iso));
}

export function fmtAxis(ms: number, range: string): string {
  if (!Number.isFinite(ms)) return "–";
  const o: Intl.DateTimeFormatOptions = range === "24h"
    ? { hour: "numeric", minute: "2-digit" }
    : { day: "numeric", month: "numeric" };
  // the chart is a left-to-right box: drop the RTL/LTR marks Arabic formatting adds, or "6/11" shows as "611/"
  return new Intl.DateTimeFormat(locale(), { timeZone: TZ, ...o }).format(new Date(ms)).replace(/[‎‏؜]/g, "");
}

export function fmtRelative(iso: string | null | undefined): string {
  if (!iso || !Number.isFinite(Date.parse(iso))) return i18n.t("common.never");
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  const rtf = new Intl.RelativeTimeFormat(locale(), { numeric: "auto" });
  if (s < 60) return rtf.format(-Math.round(s), "second");
  if (s < 3600) return rtf.format(-Math.round(s / 60), "minute");
  if (s < 86400) return rtf.format(-Math.round(s / 3600), "hour");
  return rtf.format(-Math.round(s / 86400), "day");
}

export function fmtDuration(hours: number | null | undefined): string {
  if (hours === null || hours === undefined) return "–";
  if (hours < 1) return i18n.t("common.lessThanHour");
  if (hours < 48) return i18n.t("common.hours", { n: fmtNum(hours) });
  return i18n.t("common.daysHours", { d: fmtNum(Math.floor(hours / 24)), h: fmtNum(Math.round(hours % 24)) });
}
