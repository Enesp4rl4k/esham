/**
 * Ana sayfadaki seans fazı etiketi. Saf fonksiyonlar: "şimdi" parametre olarak gelir (test sabit an verir).
 * Türkiye yıl boyu UTC+3'tür; gün ve saat buna göre okunur.
 *
 * Kapsam: hafta sonu ve SABİT tarihli resmî tatiller. Dinî bayramlar (Ramazan, Kurban) her yıl kayar ve depoda
 * doğrulanmış bir takvim yoktur; o günler burada bilinmez (liste eklendiğinde `RELIGIOUS_HOLIDAYS` doldurulur).
 */

const TR_OFFSET_MS = 3 * 3600 * 1000;

/** Sabit tarihli resmî tatiller (AA-GG): Yılbaşı, 23 Nisan, 1 Mayıs, 19 Mayıs, 15 Temmuz, 30 Ağustos, 29 Ekim. */
export const FIXED_HOLIDAYS: readonly string[] = ["01-01", "04-23", "05-01", "05-19", "07-15", "08-30", "10-29"];

/** Yarım gün (AA-GG): 28 Ekim'de seans öğlen kapanır; kapanıştan sonra "aktif" denmez. */
export const FIXED_HALF_DAYS: readonly string[] = ["10-28"];
/** Yarım günde pay piyasasının kapanış saati (12:40), ondalık saat. */
const HALF_DAY_CLOSE = 12 + 40 / 60;

/** Tam tarihli (YYYY-AA-GG) kapalı günler: doğrulanmış dinî bayram günleri buraya yazılır. Şimdilik boş. */
export const RELIGIOUS_HOLIDAYS: readonly string[] = [];

export const MARKET_CLOSED_LABEL = "Piyasalar Kapalı (Yeni Seans 08:30)";

const trShifted = (now: Date): Date => new Date(now.getTime() + TR_OFFSET_MS);

/** Türkiye saati (UTC+3), ondalık saat olarak. */
export function trTimeValue(now: Date): number {
  const t = trShifted(now);
  return t.getUTCHours() + t.getUTCMinutes() / 60;
}

/** Türkiye takvim günü (YYYY-AA-GG). */
export function trDateKey(now: Date): string {
  return trShifted(now).toISOString().slice(0, 10);
}

/** Borsa o gün hiç açılmıyor mu: cumartesi, pazar ya da listedeki resmî tatil. */
export function isMarketHoliday(now: Date): boolean {
  const dow = trShifted(now).getUTCDay(); // 0 = pazar, 6 = cumartesi
  const day = trDateKey(now);
  return dow === 0 || dow === 6 || FIXED_HOLIDAYS.includes(day.slice(5)) || RELIGIOUS_HOLIDAYS.includes(day);
}

/** Seans fazı: kapalı günde saat ne olursa olsun "Piyasalar Kapalı"; yarım günde kapanıştan sonra da öyle. */
export function phaseLabel(now: Date): string {
  if (isMarketHoliday(now)) return MARKET_CLOSED_LABEL;
  const timeVal = trTimeValue(now);
  if (FIXED_HALF_DAYS.includes(trDateKey(now).slice(5)) && timeVal >= HALF_DAY_CLOSE) return MARKET_CLOSED_LABEL;
  if (timeVal >= 8.5 && timeVal < 9.92) return "Seans Öncesi & Açılış Müzayedesi (08:30 - 09:55)";
  if (timeVal >= 9.92 && timeVal < 18.0) return "Sürekli Müzayede Seansı Aktif (10:00 - 18:00)";
  if (timeVal >= 18.0 && timeVal < 18.15) return "Kapanış Müzayedesi Seansı (18:00 - 18:10)";
  if (timeVal >= 19.0 && timeVal < 23.0) return "VİOP Akşam Seansı (19:00 - 23:00)";
  return MARKET_CLOSED_LABEL;
}
