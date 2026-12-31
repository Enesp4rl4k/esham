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

const TR_CLOCK = new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Istanbul", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
/** Kapanış 18:00, seans sonu 18:10; kaynak gecikmeli olduğundan bu saatten önce alınan fiyat kapanış sayılmaz. */
const CLOSE_KNOWN_AT = "18:30";

/** Çekiliş anı: "24 Aralık 2026 23:36" (TSİ); saat yoksa yalnız gün; okunamazsa null. */
export function fetchedText(iso: string | null | undefined): string | null {
  const day = trDay(iso);
  if (!iso || !day) return null;
  return iso.length > 10 ? `${longDay(day)} ${TR_CLOCK.format(new Date(iso))}` : longDay(day);
}

/** İşlem gününün fiyatı ne: çekiliş kapanıştan sonraysa "kapanışı", seans içindeyse "(gün içi)", bilinemiyorsa nötr. */
export function priceKind(priceDay: string, fetchedAt: string | null | undefined): string {
  const got = trDay(fetchedAt);
  if (!fetchedAt || !got || fetchedAt.length <= 10) return "(son işlem günü)";
  return got > priceDay || TR_CLOCK.format(new Date(fetchedAt)) >= CLOSE_KNOWN_AT ? "kapanışı" : "(gün içi)";
}

/** Hisse fiyatının etiketi: işlem günü yalnız kaynak verdiyse yazılır; çekiliş zamanı kendi adıyla yazılır. */
export function priceDateText(priceDate: string | null | undefined, fetchedAt?: string | null): string {
  const day = trDay(priceDate);
  const got = fetchedText(fetchedAt);
  if (day) return `Fiyat: ${longDay(day)} ${priceKind(day, fetchedAt)}${got ? ` · veri alındı ${got}` : ""}`;
  return got ? `Fiyat tarihi bilinmiyor · veri alındı: ${got}` : "Fiyat tarihi bilinmiyor";
}

type LivePrice = { price: number; fetchedAt: string | null | undefined; priceDate?: string | null } | null;
type StockPrice = { price: number | null; priceDate: string | null; updatedAt: string } | null;

/**
 * Hisse başlığında gösterilen fiyatın işlem günü ve çekiliş zamanı. ``live``: fiyat bandındaki değer (ekranda o gösterilir).
 * Bandın kendi işlem günü varsa o alınır. Yoksa hisse dosyasındaki gün yalnız fiyat aynıysa kullanılır; farklı bir
 * değere yakıştırılmaz.
 */
function headerPriceDates(live: LivePrice, stock: StockPrice): { priceDate?: string | null; fetchedAt?: string | null } {
  if (live && trDay(live.priceDate)) return live;
  if (live && !(stock?.priceDate && stock.price === live.price)) return { priceDate: null, fetchedAt: live.fetchedAt };
  return { priceDate: stock?.priceDate, fetchedAt: stock?.updatedAt };
}

/** Hisse başlığındaki fiyatın etiketi. */
export function headerPriceStamp(live: LivePrice, stock: StockPrice): string {
  const d = headerPriceDates(live, stock);
  return priceDateText(d.priceDate, d.fetchedAt);
}

/** Aynı fiyatın yalnız işlem günü (YYYY-MM-DD); bilinmiyorsa null (çekiliş zamanı yerine geçmez). */
export function headerPriceDay(live: LivePrice, stock: StockPrice): string | null {
  return trDay(headerPriceDates(live, stock).priceDate);
}
