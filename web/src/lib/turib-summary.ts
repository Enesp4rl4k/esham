/**
 * /tarim-emtia üst kutusu ("Toplam Günlük Hacim" / "İşlem Tutarı"). Sıfır ya da boş toplam "Veri yok"tur
 * (canlı seri alınamayınca toplam 0 çıkar); taşınan değer kendi veri tarihiyle gösterilir.
 */
export type BulletinSummary = {
  totalVolumeTon?: number;
  totalVolumeTonStr?: string;
  totalValueTl?: number;
  totalValueTlStr?: string;
  asOf?: string | null;
  stale?: boolean;
  productCount?: number;
  expectedProductCount?: number;
};

export function bulletinSummaryView(s: BulletinSummary | undefined): { volume: string; value: string; dateNote: string | null } {
  if (!s || !((s.totalVolumeTon ?? 0) > 0 && (s.totalValueTl ?? 0) > 0)) {
    return { volume: "Veri yok", value: "Veri yok", dateNote: null };
  }
  // Toplam yalnız çekilebilen ürünleri kapsar; eksik toplam tam gibi görünmesin.
  const coverage =
    s.productCount && s.expectedProductCount && s.productCount < s.expectedProductCount
      ? `Kapsam: ${s.productCount}/${s.expectedProductCount} ürün`
      : null;
  const staleNote = s.stale ? " · güncel değil (son geçerli değer)" : "";
  const date = s.asOf ? `Veri tarihi: ${s.asOf}${staleNote}` : s.stale ? `Veri tarihi bilinmiyor${staleNote}` : null;
  return {
    volume: s.totalVolumeTonStr || "Veri yok",
    value: s.totalValueTlStr || "Veri yok",
    dateNote: [coverage, date].filter(Boolean).join(" · ") || null,
  };
}

/**
 * Endeks/spot bölümünün tarih satırı: verinin kendi işlem günü (botun koşu günü değil). Girdiler farklı
 * günlerdense aralık yazılır; taşınan değer varsa "güncel değil" notu eklenir. Tarih yoksa null.
 */
export function dataDateNote(entries: Array<{ asOf?: string | null; stale?: boolean }>): string | null {
  const dates = entries.map((e) => e.asOf).filter((d): d is string => Boolean(d)).sort();
  // Tarihsiz taşınan satır notsuz kalmaz.
  if (dates.length === 0) return entries.some((e) => e.stale) ? "Veri tarihi bilinmiyor · güncel değil (son geçerli değer)" : null;
  const [first, last] = [dates[0], dates[dates.length - 1]];
  const range = first === last ? first : `${first} – ${last}`;
  return `Veri tarihi: ${range}${entries.some((e) => e.stale) ? " · güncel değil (son geçerli değer)" : ""}`;
}

/** Satır, listenin en yeni gününden eski mi (tarihsizse de evet): değişimi son günün hareketi gibi gösterilmez. */
export function lagsBehind(entry: { asOf?: string | null }, entries: Array<{ asOf?: string | null }>): boolean {
  return entries.some((e) => Boolean(e.asOf) && (!entry.asOf || e.asOf! > entry.asOf));
}

/** Depolar karşılaştırıldı ama fark çıkmadıysa bunu söyler; karşılaştırma yoksa null (kaynak yok metni kalır). */
export function regionalNoDiffNote(
  r: { date?: string; asOf?: string; scannedDepots?: number; opportunities?: unknown[] } | undefined,
): string | null {
  const date = r?.asOf ?? r?.date;
  if (!r || !date || (r.scannedDepots ?? 0) < 2 || (r.opportunities ?? []).length > 0) return null;
  return `Bölgesel arbitraj taraması: fark bulunmadı (${r.scannedDepots} depo tarandı, veri tarihi ${date}).`;
}

const SAYI_EKI: Record<number, string> = {
  1: "inde", 2: "sinde", 3: "ünde", 4: "ünde", 5: "inde", 6: "sında", 7: "sinde", 8: "inde", 9: "unda", 10: "unda",
};

/**
 * Depolama testinde bir vadenin sayım satırı: paydası o vadede fiyatı olan sezonlardır. Sayım alanları yoksa
 * (eski yayın) null; hiç sezon yoksa "veri yok".
 */
export function termCountNote(term: number, total?: number, seasons?: number, wins?: number): string | null {
  if (seasons === undefined || wins === undefined) return null;
  if (seasons === 0) return `${term} ay: veri yok`;
  const result =
    wins === 0
      ? `${seasons} sezonun hiçbirinde geçmedi`
      : SAYI_EKI[wins]
        ? `${seasons} sezonun ${wins}'${SAYI_EKI[wins]} geçti`
        : `${seasons} sezonda ${wins} kez geçti`;
  const missing = (total ?? seasons) - seasons;
  return `${term} ay: ${result}${missing > 0 ? ` (${missing} sezonda ${term}. ay verisi yok)` : ""}`;
}

/** Oran/getiri alanı: null (o vadede fiyat yok) sıfır değil "veri yok" yazılır. */
export function pctOrNoData(value: number | null | undefined, format: (v: string) => string): string {
  return typeof value === "number" && Number.isFinite(value) ? format(value.toFixed(1)) : "veri yok";
}

/** Nakliye sonrası fark: eksi değer "+-0,40" değil "-0.40" yazılır. */
export function signedDiff(value: number): string {
  return `${value > 0 ? "+" : ""}${value.toFixed(2)}`;
}
