/**
 * Piyasa rakamlarının yanındaki veri tarihi etiketi. Saf fonksiyonlar: "şimdi" her zaman parametre olarak gelir.
 * Eşik bot'un tazelik kuralıyla aynıdır (bot/esham/freshness.py MARKET_DATA_MAX_AGE_DAYS; test denetler).
 */
export const MARKET_DATA_MAX_AGE_DAYS = 4;

/** ISO tarih/zaman damgası → Europe/Istanbul takvim günü (YYYY-MM-DD); okunamazsa null. */
export function trDay(iso: string | null | undefined): string | null {
  if (!iso) return null;
  if (/^\d{4}-\d{2}-\d{2}$/.test(iso)) return iso;
  const t = new Date(iso);
  return Number.isNaN(t.getTime()) ? null : t.toLocaleDateString("sv-SE", { timeZone: "Europe/Istanbul" });
}

export function longDay(day: string): string {
  return new Date(`${day}T00:00:00Z`).toLocaleDateString("tr-TR", { timeZone: "UTC", day: "numeric", month: "long", year: "numeric" });
}

export function isOldData(iso: string | null | undefined, now: number): boolean {
  const day = trDay(iso);
  const today = trDay(new Date(now).toISOString());
  if (!day || !today) return false;
  return (Date.parse(today) - Date.parse(day)) / 86_400_000 > MARKET_DATA_MAX_AGE_DAYS;
}

/** "24 Aralık 2026" · "güncel değil · 15 Aralık 2026" · "veri tarihi bilinmiyor". ``carried``: bot son iyi değeri taşıdı. */
export function dataDateLabel(iso: string | null | undefined, now: number, carried = false): string {
  const day = trDay(iso);
  if (!day) return "veri tarihi bilinmiyor";
  return carried || isOldData(day, now) ? `güncel değil · ${longDay(day)}` : longDay(day);
}

/** Satır kümesinin veri alınma günleri: "22 Aralık 2026 – 24 Aralık 2026"; hiç tarih yoksa "bilinmiyor". */
export function dayRange(isos: (string | null | undefined)[]): string {
  const days = isos.map(trDay).filter((d): d is string => d !== null).sort((a, b) => a.localeCompare(b));
  if (days.length === 0) return "bilinmiyor";
  const [a, b] = [days[0], days.at(-1)!];
  return a === b ? longDay(a) : `${longDay(a)} – ${longDay(b)}`;
}

/** Hisse fiyatının etiketi: yalnız kaynağın verdiği son işlem günü yazılır; yoksa uydurulmaz. */
export function priceDateText(priceDate: string | null | undefined, fetchedAt?: string | null): string {
  const day = trDay(priceDate);
  if (day) return `Fiyat: ${longDay(day)} (son işlem günü)`;
  const got = trDay(fetchedAt);
  // Alınma günü fiyatın tarihi DEĞİLDİR; yalnız öyle adlandırılarak yazılır.
  return got ? `Fiyat tarihi bilinmiyor · veri alındı: ${longDay(got)}` : "Fiyat tarihi bilinmiyor";
}
