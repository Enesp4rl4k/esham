/**
 * "Bu rakamda hata mı var?" metni. Gönderim sunucusuz: kişi metni kopyalar ya da X'te kendisi paylaşır.
 * Metinde yalnız sayfanın zaten gösterdiği bilgi vardır; kişisel veri, izleme parametresi yoktur.
 */
export const REPORT_HANDLE = "@eshamcomtr";
export const UNKNOWN_DATE = "tarih bilinmiyor";

export interface ReportFigure {
  /** Listede görünen ad */
  label: string;
  /** Sayfada yazan değer (tek rakamlık seçeneklerde) */
  value?: string;
  source: string;
  /** Hazır yazılmış veri tarihi; yoksa null */
  date: string | null;
}

/** ISO tarihi "22 Aralık 2026" biçiminde (Türkiye saati) yazar; yoksa/çözülemezse null. */
export function reportDate(iso: string | null | undefined, withTime = false): string | null {
  const t = iso ? new Date(iso) : null;
  if (!t || Number.isNaN(t.getTime())) return null;
  return new Intl.DateTimeFormat("tr-TR", {
    timeZone: "Europe/Istanbul",
    day: "numeric",
    month: "long",
    year: "numeric",
    ...(withTime ? { hour: "2-digit", minute: "2-digit", hour12: false } : {}),
  }).format(t);
}

/** `figure` null ise kişi rakam seçmemiştir: sayfa düzeyi kaynak ve tarih yazılır. */
export function reportText(code: string, url: string, figure: ReportFigure | null, page: { source: string; date: string | null }): string {
  const { source, date } = figure ?? page;
  const what = figure ? (figure.value ? `${figure.label}, sayfada ${figure.value}` : figure.label) : "[hangi rakam?]";
  return [
    `Hata bildirimi: ${code}`,
    `Rakam: ${what}`,
    `Kaynak: ${source}`,
    `Veri tarihi: ${date ?? UNKNOWN_DATE}`,
    url,
    REPORT_HANDLE,
  ].join("\n");
}

/** Yalnız tıklanınca açılır; X gönderi kutusunu metinle doldurur. */
export function reportXUrl(text: string): string {
  return `https://x.com/intent/post?text=${encodeURIComponent(text)}`;
}
