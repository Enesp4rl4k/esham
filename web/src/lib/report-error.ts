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

/** Verinin gününü "22 Aralık 2026" biçiminde yazar; yoksa/çözülemezse null. Çekiliş zamanı (`updated_at`) verilmez. */
export function reportDate(iso: string | null | undefined): string | null {
  const t = iso ? new Date(iso) : null;
  if (!t || Number.isNaN(t.getTime())) return null;
  return new Intl.DateTimeFormat("tr-TR", {
    timeZone: "Europe/Istanbul",
    day: "numeric",
    month: "long",
    year: "numeric",
  }).format(t);
}

export interface StockReportInput {
  /** Sayfada yazan değerler; gösterilmiyorsa null */
  price: string | null;
  marketCap: string | null;
  range52: string | null;
  /** Fiyatın işlem günü (`headerPriceDay`); bilinmiyorsa null */
  priceDay: string | null;
  /** Piyasa değeri hisse dosyasındaki fiyatla aynı kayıttan gelir: o fiyatın işlem günü */
  marketCapDay: string | null;
  /** Haftalık serinin son haftası (hafta başı) */
  range52Week: string | null;
  /** Kaynak adları `source-labels`tan gelir: sayfada ne yazıyorsa o */
  priceSource: string;
  tables: { source: string; period: string | null | undefined } | null;
}

/** Hisse sayfasındaki rakam listesi ile rakam seçilmediğinde yazılacak kaynak/tarih. */
export function stockReport(d: StockReportInput): { figures: ReportFigure[]; page: { source: string; date: string | null } } {
  const priceDate = reportDate(d.priceDay);
  const week = reportDate(d.range52Week);
  const period = reportDate(d.tables?.period);
  const tableDate = period && `mali tablo dönemi ${period}`;
  const page = {
    source: d.tables ? `fiyat: ${d.priceSource}; finansal tablolar: ${d.tables.source}` : d.priceSource,
    date: [priceDate && `fiyat ${priceDate}`, tableDate].filter(Boolean).join(", ") || null,
  };
  const figures: ReportFigure[] = [];
  if (d.price) figures.push({ label: "Fiyat", value: d.price, source: d.priceSource, date: priceDate });
  if (d.marketCap) figures.push({ label: "Piyasa değeri", value: d.marketCap, source: d.priceSource, date: reportDate(d.marketCapDay) });
  if (d.range52) figures.push({ label: "52 hafta aralığı", value: d.range52, source: d.priceSource, date: week && `${week} haftası` });
  if (d.tables) {
    figures.push({ label: "Oran (F/K, PD/DD vb.)", source: page.source, date: tableDate });
    figures.push({ label: "Finansal tablo kalemi", source: d.tables.source, date: tableDate });
  }
  figures.push({ label: "Başka bir rakam", ...page });
  return { figures, page };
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
