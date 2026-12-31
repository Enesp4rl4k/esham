/**
 * Sektör içi konum hesapları — saf fonksiyonlar (universe.json satırları üzerinde).
 * Şüpheli (uç değer / Yahoo çapraz kontrolü), izleme pazarındaki ve bayat hisseler istatistikten (medyan, sıra, aralık) hariç tutulur.
 */
import type { UniverseStock } from "./stocks";
import { MIN_MEDIAN_N, median, medianEligible, round2, sectorValues } from "./programmatic.ts";

export { median };

export type MetricKey = "pe" | "pb" | "ev_ebitda" | "roe" | "net_margin" | "dividend_yield" | "net_debt_ebitda";

export interface MetricDef {
  key: MetricKey;
  label: string;
  unit: "x" | "%";
  better: "low" | "high";
  hint: string;
  nonFinancialOnly?: boolean;
  /** anlamlı değer mi? (örn. F/K yalnızca pozitifte) */
  valid: (v: number) => boolean;
}

export const METRICS: MetricDef[] = [
  { key: "pe", label: "F/K", unit: "x", better: "low", hint: "Fiyat / hisse başına kâr", valid: (v) => v > 0 },
  { key: "pb", label: "PD/DD", unit: "x", better: "low", hint: "Piyasa değeri / defter değeri (özkaynak)", valid: (v) => v > 0 },
  { key: "ev_ebitda", label: "FD/FAVÖK", unit: "x", better: "low", hint: "Firma değeri / FAVÖK", nonFinancialOnly: true, valid: (v) => v > 0 },
  { key: "roe", label: "ROE", unit: "%", better: "high", hint: "Net kâr / özkaynak", valid: (v) => Math.abs(v) < 200 },
  { key: "net_margin", label: "Net Marj", unit: "%", better: "high", hint: "Net kâr / hasılat", valid: () => true },
  { key: "dividend_yield", label: "Temettü Verimi", unit: "%", better: "high", hint: "Brüt temettü / hisse fiyatı", valid: () => true },
  { key: "net_debt_ebitda", label: "Net Borç/FAVÖK", unit: "x", better: "low", hint: "(Borç − nakit) / FAVÖK", nonFinancialOnly: true, valid: (v) => v > -50 && v < 50 },
];

export interface MetricPosition {
  def: MetricDef;
  value: number | null;
  median: number | null;
  rank: number | null; // 1 = en iyi
  of: number; // karşılaştırılan hisse sayısı
  min: number | null; // aralık: %10 – %90 (uçları kırp)
  max: number | null;
  /** 0-1: aralıktaki konum (kırpılmış) */
  pos: number | null;
  medianPos: number | null;
  /** Değer yıllık tabloya dayanıyorsa "Yıllık · 2025" */
  annual: string | null;
  /** Bot "olağan dışı" (paydası çok küçük) işaretledi: değer gösterilir, sıra ve konum verilmez */
  unusual: boolean;
}

function percentile(sorted: number[], p: number): number {
  if (sorted.length === 1) return sorted[0];
  const idx = (sorted.length - 1) * p;
  const lo = Math.floor(idx), hi = Math.ceil(idx);
  return sorted[lo] + (sorted[hi] - sorted[lo]) * (idx - lo);
}

/**
 * Bir hissenin sektöründeki konumu. Sektörde ≥ 3 geçerli değer yoksa medyan/sıra null.
 * Medyan, sıra ve aralık aynı değer kümesinden çıkar: `sectorValues` (sitedeki tek sektör medyanı kuralı).
 */
export function sectorPositions(stock: UniverseStock, all: UniverseStock[], now: number = Date.now()): MetricPosition[] {
  const peers = all.filter((s) => s.sector === stock.sector);
  return METRICS.filter((d) => !(d.nonFinancialOnly && stock.financial)).map((def) => {
    const annual = stock.annual_ratios?.[def.key]; // yıllık esaslı değer son 12 aylık medyan ve sıraya girmez
    const unusual = stock.unusual_ratios?.includes(def.key) ?? false;
    const raw = stock[def.key] as number | null;
    const value = raw !== null && def.valid(raw) ? raw : null;
    const vals = sectorValues(peers, def.key, now);
    const enough = vals.length >= MIN_MEDIAN_N;
    const sorted = [...vals].sort((a, b) => a - b);
    const m = enough ? median(vals) : null;
    const med = m === null ? null : round2(m); // bot ve diğer kartlarla aynı yuvarlama
    const lo = enough ? percentile(sorted, 0.1) : null;
    const hi = enough ? percentile(sorted, 0.9) : null;
    const norm = (v: number | null) =>
      v === null || lo === null || hi === null || hi === lo ? null : Math.max(0, Math.min(1, (v - lo) / (hi - lo)));
    let rank: number | null = null;
    // medyana girmeyen (şüpheli / izleme pazarı / bayat) hisse sıralanmaz: kümede olmadığı için "6 hissede 7." çıkardı
    if (value !== null && enough && !annual && !unusual && medianEligible(stock, now)) {
      const better = vals.filter((v) => (def.better === "low" ? v < value : v > value)).length;
      rank = 1 + better;
    }
    return {
      def,
      value,
      median: med,
      rank,
      of: vals.length,
      min: lo,
      max: hi,
      pos: annual || unusual ? null : norm(value),
      medianPos: norm(med),
      annual: annual && value !== null ? `Yıllık · ${annual.slice(0, 4)}` : null,
      unusual: unusual && value !== null,
    };
  });
}
