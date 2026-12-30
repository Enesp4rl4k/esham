/**
 * Hisse evreni okuyucu — bot'un ürettiği public/data/universe.json (sunucu tarafı, build zamanı).
 * Dosya yoksa boş döner; çağıran sayfalar zarifçe düşmelidir.
 */
import fs from "fs";
import path from "path";

export interface UniverseStock {
  ticker: string;
  name: string;
  sector: string;
  financial: boolean;
  price: number | null;
  /** Fiyatın son işlem günü (YYYY-MM-DD, TSİ); eski satırlarda yok */
  price_date?: string | null;
  as_of: string;
  /** Hisse düzeyi esas ve akım rakamlarının dönemi (eski satırlarda yok) */
  basis?: "TTM" | "yillik" | null;
  period?: string | null;
  /** Yıllık tabloya dayanan oran → mali yıl sonu (eski satırlarda yok) */
  annual_ratios?: Record<string, string>;
  /** bot: paydası çok küçük ("olağan dışı") oranlar; değer durur, sıralama/medyana girmez (eski satırlarda yok) */
  unusual_ratios?: string[];
  /** Bu satırın kendi veri zamanı (ISO); dosya düzeyi updated_at değil */
  updated_at?: string;
  /** bot: son turda alınamadı, önceki turdan taşındı */
  stale?: boolean;
  /** bot: Alt Pazar / Yakın İzleme / PÖİP → sayfası var, medyan/tarama/karşılaştırmaya girmez */
  watch?: boolean;
  /** KAP pazarı: Yıldız Pazar | Ana Pazar | Alt Pazar | Yakın İzleme Pazarı | Piyasa Öncesi İşlem Platformu */
  market?: string | null;
  suspect?: boolean; // bot: uç değer / Yahoo çapraz kontrol bayrağı → liderlik tablolarından elenir
  market_cap: number | null;
  pe: number | null;
  pb: number | null;
  ev_ebitda: number | null;
  roe: number | null;
  net_margin: number | null;
  dividend_yield: number | null;
  net_debt_ebitda: number | null;
}

export interface Universe {
  /** TARAMA ZAMANI (botun dosyayı yazdığı an). Satırların veri tarihi değildir: her satırda `updated_at` var. */
  updated_at: string;
  count: number;
  sector_median: Record<string, Record<string, number>>;
  stocks: UniverseStock[];
}


export { STALE_ROW_HOURS, isStale, staleLabel, freshOnly, staleSummary, emptyStateText } from "./programmatic";
import { isStale, ttmOnly } from "./programmatic";

let cache: Universe | null | undefined;

export function loadUniverse(): Universe | null {
  if (cache !== undefined) return cache;
  try {
    const raw = fs.readFileSync(path.join(process.cwd(), "public", "data", "universe.json"), "utf-8");
    cache = JSON.parse(raw) as Universe;
  } catch {
    cache = null;
  }
  return cache;
}

/** data-status.json'daki bölüm kaynağı (bot yazar); okunamazsa "kaynak bilinmiyor". */
export function statusSource(id: string): string {
  try {
    const doc = JSON.parse(fs.readFileSync(path.join(process.cwd(), "public", "data", "data-status.json"), "utf-8"));
    return doc.sections.find((s: { id: string }) => s.id === id)?.source || "kaynak bilinmiyor";
  } catch {
    return "kaynak bilinmiyor";
  }
}

export function getUniverseTickers(): string[] {
  return loadUniverse()?.stocks.map((s) => s.ticker) ?? [];
}

export function getStockName(ticker: string): string | undefined {
  return loadUniverse()?.stocks.find((s) => s.ticker === ticker)?.name;
}

export interface Leaderboard {
  title: string;
  hint: string;
  metric: keyof UniverseStock;
  unit: "x" | "%";
  rows: UniverseStock[];
}

/** Ana sayfa liderlik tabloları: anlamsız/uç değerler ve küçük şirketler elenir. */
export function buildLeaderboards(u: Universe, n = 5): Leaderboard[] {
  const big = u.stocks.filter((s) => (s.market_cap ?? 0) >= 5e9 && !s.suspect && !s.watch && !isStale(s)); // ≥ 5 milyar TL: illikit/uç değerleri ele
  const pick = (
    title: string,
    hint: string,
    metric: keyof UniverseStock,
    unit: "x" | "%",
    ok: (s: UniverseStock) => boolean,
    dir: 1 | -1,
  ): Leaderboard => ({
    title,
    hint,
    metric,
    unit,
    rows: big
      .map(ttmOnly) // yıllık esaslı ve olağan dışı işaretli oran sıralamaya girmez
      .filter((s) => typeof s[metric] === "number" && ok(s))
      .sort((a, b) => dir * ((a[metric] as number) - (b[metric] as number)))
      .slice(0, n),
  });
  return [
    pick("En Düşük F/K", "Kâr eden şirketler, bankalar dâhil", "pe", "x", (s) => (s.pe as number) > 0, 1),
    pick("En Yüksek ROE", "Özkaynak karlılığı, TTM", "roe", "%", (s) => (s.roe as number) < 200, -1),
    pick("En Yüksek Temettü Verimi", "Son 12 ay brüt", "dividend_yield", "%", (s) => (s.dividend_yield as number) > 0, -1),
    pick("En Düşük FD/FAVÖK", "Bankalar/sigorta hariç", "ev_ebitda", "x", (s) => !s.financial && (s.ev_ebitda as number) > 0, 1),
  ];
}
