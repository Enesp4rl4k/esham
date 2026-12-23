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
  const date = s.asOf ? `Veri tarihi: ${s.asOf}${s.stale ? " · güncel değil (son geçerli değer)" : ""}` : null;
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
  if (dates.length === 0) return null;
  const [first, last] = [dates[0], dates[dates.length - 1]];
  const range = first === last ? first : `${first} – ${last}`;
  return `Veri tarihi: ${range}${entries.some((e) => e.stale) ? " · güncel değil (son geçerli değer)" : ""}`;
}
