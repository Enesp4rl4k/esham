/**
 * Kaynak adları ve etiket metinleri TEK YERDEN (saf TypeScript; import yok).
 *
 * Kural: bir rakamın kaynağı veri dosyasındaki alandan okunur. Alan yoksa/tanınmıyorsa "kaynak bilinmiyor"
 * yazılır; KAP ya da Yahoo varsayılmaz.
 */
export const SOURCE_NAMES = { KAP: "KAP", Yahoo: "Yahoo Finance" } as const;
export type SourceCode = keyof typeof SOURCE_NAMES;
export const UNKNOWN_SOURCE = "kaynak bilinmiyor";

const code = (v: unknown): SourceCode | null => (v === "KAP" || v === "Yahoo" ? v : null);
export const sourceName = (c: SourceCode | null): string => (c ? SOURCE_NAMES[c] : UNKNOWN_SOURCE);

export interface StockSources {
  /** Çeyreklik tablolar ve TTM (`data_source`) */
  statements: SourceCode | null;
  /** Yıllık tablolar, yıllık seriler (`annual_source`) */
  annual: SourceCode | null;
  /** Fiyat, piyasa değeri, temettü verimi: bot (`publish_stocks`) bunları yalnızca Yahoo'dan alır */
  price: SourceCode | null;
}

/**
 * `stocks/<KOD>.json` alanlarından rakam grubu bazında kaynak.
 * `annual_source` eski dosyalarda yok: `data_source` Yahoo ise yıllık da Yahoo'dur (KAP hiç karışmaz);
 * `data_source` KAP ise yıllık tablo Yahoo'dan korunmuş olabilir (bot `kap_merge`) → bilinmiyor.
 */
export function stockSources(raw: { data_source?: unknown; annual_source?: unknown } | null | undefined): StockSources {
  const statements = code(raw?.data_source);
  const annual = code(raw?.annual_source) ?? (statements === "Yahoo" ? "Yahoo" : null);
  return { statements, annual, price: statements ? "Yahoo" : null };
}

/** Tek bir tablo grubunun kaynak cümlesi (tablo altı ve oran kartı). */
export function statementSentence(c: SourceCode | null): string {
  if (c === "KAP") return `${SOURCE_NAMES.KAP} bilançosu (resmî IFRS/XBRL).`;
  if (c === "Yahoo") return `${SOURCE_NAMES.Yahoo}; ${SOURCE_NAMES.KAP} ile teyit edilmemiştir.`;
  return `${UNKNOWN_SOURCE}.`;
}

/** Finansal tabloların kaynağı: "X" (yıllık farklıysa ayrıca yazılır). */
export function statementsSourceText(s: StockSources): string {
  const name = sourceName(s.statements);
  return s.annual === s.statements ? name : `${name} (yıllık tablolar: ${sourceName(s.annual)})`;
}

/** Başlık altı satırı: "Finansal tablolar: X". */
export function headerSourceText(s: StockSources): string {
  return `Finansal tablolar: ${statementsSourceText(s)}`;
}

/** Sayfa altı kaynak satırı: her rakam grubu kendi kaynağıyla. */
export function footerSourceText(s: StockSources): string {
  return (
    `Kaynak: çeyreklik tablolar ve TTM: ${sourceName(s.statements)}; yıllık tablolar: ${sourceName(s.annual)}; ` +
    `fiyat, piyasa değeri ve temettü verimi: ${sourceName(s.price)}.`
  );
}

/** Rapor kaydının kaynak listesi (`sources`); boşsa bilinmiyor. */
export function reportSourcesText(sources: readonly string[] | null | undefined, sep = ", "): string {
  const list = (sources ?? []).filter(Boolean);
  return list.length ? list.join(sep) : UNKNOWN_SOURCE;
}
