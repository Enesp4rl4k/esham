/**
 * Fiyat etiketi: "Fiyat: 11 Aralık 2026 10:55 itibarıyla" (Türkiye saati).
 * Fiyat derleme sırasında dosyadan okunur, canlı değildir; bu yüzden "anlık" yazılmaz.
 * Zaman damgası yoksa/çözülemezse bunu açıkça söyler.
 */
export function priceStampLabel(iso: string | null | undefined): string {
  const t = iso ? new Date(iso) : null;
  if (!t || Number.isNaN(t.getTime())) return "Fiyat (veri zamanı bilinmiyor)";
  const s = new Intl.DateTimeFormat("tr-TR", {
    timeZone: "Europe/Istanbul",
    day: "numeric",
    month: "long",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(t);
  return `Fiyat: ${s} itibarıyla`;
}
