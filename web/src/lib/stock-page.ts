/**
 * Hisse sayfası hesapları (saf TypeScript, React yok). Onaylı tasarım taslağının (generate.py) mantığını birebir taşır:
 * aynı bölümler, aynı formüller, aynı sayı biçimi, aynı "veri yok" kuralları.
 *
 * Kural: kaynakta olmayan sayı üretilmez; türetilen her sayı "hesaplanan" olarak etiketlenir ve formülü gösterilir.
 * Eksik alan/dosya hiçbir zaman hata fırlatmaz: ilgili bölüm "veri yok" durumuna düşer.
 * Dosya içi göreli import yok (testler bu dosyayı doğrudan Node ile yükler); yalnızca tip import'u var.
 */
import type { BuybackItem, DividendItem } from "./kap-events";

export const MINUS = "−";
const MONTHS = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"];

export type Num = number | null;
type Rec = Record<string, unknown>;

/** Sonlu sayı değilse null (NaN, Infinity, string, undefined hepsi null). */
export function n(v: unknown): Num {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

// ------------------------------------------------------------------ biçimleme (Türkçe)
/** 1.234,5 — sondaki gereksiz sıfırlar atılır (en az `mind` ondalık kalır); negatifte U+2212. */
export function num(v: Num | undefined, maxd = 2, mind = 0): string | null {
  if (v === null || v === undefined || !Number.isFinite(v)) return null;
  const [ip, fp0 = ""] = Math.abs(v).toFixed(maxd).split(".");
  let fp = fp0.replace(/0+$/, "");
  while (fp.length < mind) fp += "0";
  const out = ip.replace(/\B(?=(\d{3})+(?!\d))/g, ".") + (fp ? "," + fp : "");
  return v < 0 && /[1-9]/.test(out) ? MINUS + out : out;
}
export const pct = (v: Num | undefined, d = 1): string | null => (v === null || v === undefined ? null : "%" + num(v, d, d));
export function spct(v: Num | undefined, d = 1): string | null {
  if (v === null || v === undefined) return null;
  return v >= 0 ? "+%" + num(v, d, d) : MINUS + "%" + num(Math.abs(v), d, d);
}
export const ratio = (v: Num | undefined, d = 2): string | null => (v === null || v === undefined ? null : num(v, d, 1));

/** Büyük tutar: tn / mr / mn (birim TL; ham tam değer ipucunda). */
export function money(v: Num | undefined, d = 1): string | null {
  if (v === null || v === undefined || !Number.isFinite(v)) return null;
  const a = Math.abs(v);
  const sg = v < 0 ? MINUS : "";
  if (a >= 1e12) return `${sg}${num(a / 1e12, 2, 2)} tn`;
  if (a >= 1e9) return `${sg}${num(a / 1e9, d, d)} mr`;
  if (a >= 1e6) return `${sg}${num(a / 1e6, d, d)} mn`;
  return `${sg}${num(a, 0)}`;
}
export const full = (v: Num | undefined, cur = "TL"): string | null => (v === null || v === undefined ? null : `${num(v, 0)} ${cur}`);

const isoOk = (d: unknown): d is string => typeof d === "string" && /^\d{4}-\d{2}-\d{2}/.test(d);
export const monYear = (d: string) => (isoOk(d) ? `${MONTHS[Number(d.slice(5, 7)) - 1]} ${d.slice(0, 4)}` : "—");
export const qlabel = (d: string) => (isoOk(d) ? `${d.slice(0, 4)}/${Number(d.slice(5, 7))}` : "—");
export const dmy = (d: string | null | undefined) => (isoOk(d) ? `${Number(d.slice(8, 10))} ${MONTHS[Number(d.slice(5, 7)) - 1]} ${d.slice(0, 4)}` : "—");

// ------------------------------------------------------------------ ham veri tipleri (tümü savunmacı)
export interface GrowthPoint { date: string; value: Num; growth_pct: Num }
export interface StockData {
  ticker: string;
  name: string;
  sector: string;
  financial: boolean;
  isHolding: boolean;
  currency: string;
  fxToTry: Num;
  updatedAt: string;
  asOf: string;
  price: Num;
  ratios: Record<string, Num>;
  ttm: Record<string, Num>;
  history: Record<string, Num | string>[];
  quarterlyHistory: Record<string, Num | string>[];
  annual: Record<string, Num | string>[];
  growth: {
    annualRevenue: GrowthPoint[];
    annualNetIncome: GrowthPoint[];
    quarterlyRevenue: GrowthPoint[];
    quarterlyNetIncome: GrowthPoint[];
    revenueCagr3y: Num;
  };
}

const rec = (v: unknown): Rec => (v && typeof v === "object" && !Array.isArray(v) ? (v as Rec) : {});
const numMap = (v: unknown): Record<string, Num> => {
  const o: Record<string, Num> = {};
  for (const [k, x] of Object.entries(rec(v))) o[k] = n(x);
  return o;
};
const rowList = (v: unknown): Record<string, Num | string>[] =>
  (Array.isArray(v) ? v : []).filter((r) => r && typeof r === "object").map((r) => {
    const o: Record<string, Num | string> = {};
    for (const [k, x] of Object.entries(r as Rec)) o[k] = k === "date" ? (typeof x === "string" ? x : "") : n(x);
    return o;
  });
const gp = (v: unknown): GrowthPoint[] =>
  (Array.isArray(v) ? v : []).filter((r) => r && typeof r === "object" && isoOk((r as Rec).date)).map((r) => ({
    date: String((r as Rec).date),
    value: n((r as Rec).value),
    growth_pct: n((r as Rec).growth_pct),
  }));

/** public/data/stocks/<T>.json içeriğini (bilinmeyen biçimde olabilir) güvenli bir yapıya çevirir. */
export function normalizeStock(raw: unknown): StockData {
  const d = rec(raw);
  const g = rec(d.growth);
  const sector = typeof d.sector === "string" ? d.sector : "";
  return {
    ticker: typeof d.ticker === "string" ? d.ticker : "",
    name: typeof d.name === "string" ? d.name : "",
    sector,
    financial: d.financial === true,
    isHolding: sector === "Holding",
    currency: typeof d.currency === "string" && d.currency ? d.currency : "TRY",
    fxToTry: n(d.fx_to_try),
    updatedAt: typeof d.updated_at === "string" ? d.updated_at : "",
    asOf: typeof d.as_of === "string" ? d.as_of : "",
    price: n(d.price),
    ratios: numMap(d.ratios),
    ttm: numMap(d.ttm),
    history: rowList(d.history),
    quarterlyHistory: rowList(d.quarterly_history),
    annual: rowList(d.annual),
    growth: {
      annualRevenue: gp(g.annual_revenue),
      annualNetIncome: gp(g.annual_net_income),
      quarterlyRevenue: gp(g.quarterly_revenue_yoy),
      quarterlyNetIncome: gp(g.quarterly_net_income_yoy),
      revenueCagr3y: n(g.revenue_cagr_3y),
    },
  };
}

export type Price = [string, number];
/** Haftalık kapanışlar; biçimi bozuk satırlar atılır, tarihe göre sıralanır. */
export function normalizePrices(raw: unknown): Price[] {
  const out: Price[] = [];
  for (const r of Array.isArray(raw) ? raw : []) {
    if (Array.isArray(r) && isoOk(r[0]) && n(r[1]) !== null && (r[1] as number) > 0) out.push([r[0].slice(0, 10), r[1] as number]);
  }
  return out.sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0));
}

/** Tutar birimi: TRY → "TL", diğerleri kendi kodu (ör. EUR). */
export const currencyLabel = (d: Pick<StockData, "currency">) => (d.currency === "TRY" ? "TL" : d.currency);

const lastNonNull = (rows: Record<string, Num | string>[], key: string): Num => {
  for (let i = rows.length - 1; i >= 0; i--) {
    const v = rows[i][key];
    if (typeof v === "number") return v;
  }
  return null;
};
const nv = (r: Record<string, Num | string> | undefined, k: string): Num => {
  const v = r?.[k];
  return typeof v === "number" ? v : null;
};

// ------------------------------------------------------------------ çubuk / çizgi veri tipleri
export interface BarItem {
  label: string;
  v: Num;
  sub?: string | null;
  subDir?: -1 | 0 | 1;
  tip: string;
}
export interface LineSeries { name: string; vals: Num[]; cls: "c1" | "c2" | "c3"; shape: 0 | 1 | 2 }

export const hasValues = (items: { v: Num }[]) => items.some((i) => i.v !== null);
export const seriesHas = (s: { vals: Num[] }) => s.vals.some((v) => v !== null);

function yoySub(g: Num): { sub: string | null; subDir: -1 | 0 | 1 } {
  if (g === null) return { sub: null, subDir: 0 };
  return { sub: (g >= 0 ? "▲ " : "▼ ") + spct(g), subDir: g >= 0 ? 1 : -1 };
}

// ------------------------------------------------------------------ 2-3. çeyreklik ve yıllık seriler
export interface QuarterlySection { revenue: BarItem[]; ebitda: BarItem[] | null; netIncome: BarItem[] }

export function quarterlySection(d: StockData): QuarterlySection {
  const cur = currencyLabel(d);
  const qh = new Map(d.quarterlyHistory.map((q) => [String(q.date), q]));
  const rows = (src: GrowthPoint[], name: string): BarItem[] =>
    src.slice(-6).map((r) => {
      const { sub, subDir } = yoySub(r.growth_pct);
      return {
        label: qlabel(r.date), v: r.value, sub, subDir,
        tip: `${name} · ${qlabel(r.date)}: ${r.value !== null ? full(r.value, cur) : "veri yok"}` + (r.growth_pct !== null ? ` · YoY ${spct(r.growth_pct)}` : ""),
      };
    });
  const revName = d.financial ? "Hasılat" : "Satışlar";
  const revenue = rows(d.growth.quarterlyRevenue, revName);
  let ebitda: BarItem[] | null = null;
  if (!d.financial) {
    ebitda = d.growth.quarterlyRevenue.slice(-6).map((r) => {
      const m = nv(qh.get(r.date), "ebitda_margin");
      const v = m !== null && r.value !== null ? (r.value * m) / 100 : null;
      return {
        label: qlabel(r.date), v,
        tip: v !== null ? `hesaplanan: FAVÖK marjı %${num(m, 2)} × satışlar ${full(r.value, cur)} = ${full(v, cur)}` : `${qlabel(r.date)}: FAVÖK marjı veya satış verisi yok`,
      };
    });
  }
  return { revenue, ebitda, netIncome: rows(d.growth.quarterlyNetIncome, "Net kâr") };
}

export interface AnnualSection { revenue: BarItem[]; netIncome: BarItem[]; cagr: Num }
export function annualSection(d: StockData): AnnualSection {
  const cur = currencyLabel(d);
  const rows = (src: GrowthPoint[], name: string): BarItem[] =>
    src.map((r) => {
      const { sub, subDir } = yoySub(r.growth_pct);
      return {
        label: r.date.slice(0, 4), v: r.value, sub, subDir,
        tip: `${name} ${r.date.slice(0, 4)}: ${r.value !== null ? full(r.value, cur) : "veri yok"}` + (r.growth_pct !== null ? ` · yıllık değişim ${spct(r.growth_pct)}` : ""),
      };
    });
  return { revenue: rows(d.growth.annualRevenue, d.financial ? "Hasılat" : "Satışlar"), netIncome: rows(d.growth.annualNetIncome, "Net kâr"), cagr: d.growth.revenueCagr3y };
}

// ------------------------------------------------------------------ 4. değerleme çarpanları
export interface MultipleRow {
  key: string;
  name: string;
  formula: string;
  value: Num;
  median: Num;
  /** nodata: şirket değeri yok · negative: değer ≤ 0, çubuk çizilmez · ok */
  status: "nodata" | "negative" | "ok";
  hasMedian: boolean;
  /** "sektör medyanının %43,0 altında" gibi; medyan yoksa null */
  statement: string | null;
  /** 0..1 aralığı: şirket ve medyan çubuğunun ortak ölçeğe göre konumu */
  barFrac: number;
  medFrac: number | null;
}
export function multiples(d: StockData, sectorMedian: Record<string, number> | null | undefined): MultipleRow[] {
  const defs: [string, string, string][] = [["pe", "F/K", "fiyat ÷ net kâr"], ["pb", "PD/DD", "piyasa değeri ÷ özkaynak"]];
  if (!d.financial) {
    defs.push(["ev_ebitda", "FD/FAVÖK", "firma değeri ÷ FAVÖK"], ["ev_sales", "FD/Satış", "firma değeri ÷ satışlar"], ["p_sales", "F/Satış", "piyasa değeri ÷ satışlar"]);
  }
  const med = rec(sectorMedian);
  return defs.map(([key, name, formula]) => {
    const value = n(d.ratios[key]);
    const m = n(med[key]);
    const base = { key, name, formula, value, median: m, hasMedian: false, statement: null as string | null, barFrac: 0, medFrac: null as number | null };
    if (value === null) return { ...base, status: "nodata" as const };
    if (value <= 0) return { ...base, status: "negative" as const };
    const hasMedian = m !== null && m > 0;
    const mx = Math.max(value, hasMedian ? (m as number) : 0) * 1.18;
    let statement: string | null = null;
    if (hasMedian) {
      const diff = (value / (m as number) - 1) * 100;
      statement = Math.abs(diff) < 0.05 ? "sektör medyanıyla aynı düzeyde" : `sektör medyanının %${num(Math.abs(diff), 1, 1)} ${diff > 0 ? "üstünde" : "altında"}`;
    }
    return { ...base, status: "ok" as const, hasMedian, statement, barFrac: value / mx, medFrac: hasMedian ? (m as number) / mx : null };
  });
}

// ------------------------------------------------------------------ 5. getiri
export interface YieldsSection {
  items: BarItem[];
  note: string;
  /** SNA verimi neden gösterilmediği (banka/holding) — kart altında tek satır */
  fcfOmitted: "bank" | "holding" | null;
}
export function yields(d: StockData): YieldsSection {
  const pe = d.ratios.pe ?? null;
  const ey = pe !== null && pe > 0 ? 100 / pe : null;
  const items: BarItem[] = [
    { label: "Kazanç verimi", v: ey, sub: "1 ÷ F/K", tip: `hesaplanan: 100 ÷ F/K (${ratio(pe)}) = ${ey !== null ? pct(ey, 2) : "—"}` },
  ];
  const omit: YieldsSection["fcfOmitted"] = d.financial ? "bank" : d.isHolding ? "holding" : null;
  if (!omit) items.push({ label: "SNA verimi", v: d.ratios.fcf_yield ?? null, sub: "SNA ÷ PD", tip: "ratios.fcf_yield (serbest nakit akışı ÷ piyasa değeri)" });
  items.push({ label: "Temettü verimi", v: d.ratios.dividend_yield ?? null, sub: "son 12 ay", tip: "ratios.dividend_yield" });
  let extra = "";
  const fy = d.ratios.fcf_yield ?? null;
  if (!omit && fy !== null && fy > 50) extra = " Not: SNA verimi olağan dışı yüksek; kaynak kalemleri (işletme nakit akışı, yatırım harcaması) ayrıca kontrol edilmeli.";
  if (omit === "bank") extra = " Serbest nakit akışı bankalar için uygulanmaz.";
  if (omit === "holding") extra = " Serbest nakit akışı verimi holdingler için gösterilmez: konsolide nakit akışı finansal iştirakleri de içerir.";
  return { items, note: "Kazanç verimi hesaplanan: 100 ÷ F/K. SNA = serbest nakit akışı. Çubuklar aynı ölçekte yan yana." + extra, fcfOmitted: omit };
}

// ------------------------------------------------------------------ 6. kârlılık trendi
export interface MarginsSection {
  yearLabels: string[];
  quarterLabels: string[];
  yearSeries: LineSeries[];
  quarterSeries: LineSeries[];
  /** hiç değer içermeyen (çizilmeyen) seri adları */
  missing: string[];
}
/** Son 5 yıllık geçmiş; baştaki tamamen boş satırlar atılır. */
export function trimmedHistory(d: StockData): Record<string, Num | string>[] {
  let hist = d.history.slice(-5);
  while (hist.length > 1 && Object.entries(hist[0]).every(([k, v]) => k === "date" || v === null)) hist = hist.slice(1);
  return hist;
}
export function margins(d: StockData): MarginsSection {
  const hist = trimmedHistory(d);
  const qs = d.quarterlyHistory.slice(-6);
  const defs: [string, string, "c1" | "c2" | "c3", 0 | 1 | 2][] = [["Brüt marj", "gross_margin", "c1", 0], ["FAVÖK marjı", "ebitda_margin", "c3", 1], ["Net marj", "net_margin", "c2", 2]];
  const mk = (src: Record<string, Num | string>[]): LineSeries[] =>
    defs.filter(([, k]) => !(d.financial && k !== "net_margin")).map(([name, k, cls, shape]) => ({ name, vals: src.map((r) => nv(r, k)), cls, shape }));
  const yearSeries = mk(hist);
  const quarterSeries = mk(qs);
  const missing = [...new Set([...yearSeries, ...quarterSeries].filter((s) => !seriesHas(s)).map((s) => s.name))].sort();
  return { yearLabels: hist.map((h) => String(h.date).slice(0, 4)), quarterLabels: qs.map((q) => qlabel(String(q.date))), yearSeries, quarterSeries, missing };
}

// ------------------------------------------------------------------ 7. sermaye getirisi + DuPont
export interface CapitalReturns {
  bars: BarItem[];
  yearLabels: string[];
  roeRoaSeries: LineSeries[];
  dupont: null | { netMargin: number; assetTurnover: number; leverage: number; roe: number };
}
export function capitalReturns(d: StockData): CapitalReturns {
  const R = d.ratios;
  const bars: BarItem[] = [
    { label: "ROE", v: R.roe ?? null, tip: "ratios.roe (TTM net kâr ÷ özkaynak)" },
    { label: "ROA", v: R.roa ?? null, tip: "ratios.roa (TTM net kâr ÷ aktif)" },
  ];
  if (!d.financial) bars.push({ label: "ROIC", v: R.roic ?? null, tip: "ratios.roic" });
  const hist = trimmedHistory(d);
  const series: LineSeries[] = ([
    { name: "ROE", vals: hist.map((h) => nv(h, "roe")), cls: "c1", shape: 0 },
    { name: "ROA", vals: hist.map((h) => nv(h, "roa")), cls: "c2", shape: 2 },
  ] as LineSeries[]).filter(seriesHas);
  const { net_income: ni, revenue: rev, total_assets: ta, equity: eq } = d.ttm;
  let dupont: CapitalReturns["dupont"] = null;
  if (ni != null && rev && ta && eq) {
    const netMargin = ni / rev, assetTurnover = rev / ta, leverage = ta / eq;
    dupont = { netMargin: netMargin * 100, assetTurnover, leverage, roe: netMargin * assetTurnover * leverage * 100 };
  }
  return { bars, yearLabels: hist.map((h) => String(h.date).slice(0, 4)), roeRoaSeries: series, dupont };
}

// ------------------------------------------------------------------ 8. borçluluk
export interface Tile { k: string; v: string; cap: string; tip: string }
export interface DebtSection {
  bank: boolean;
  tiles: Tile[];
  netDebtBars: BarItem[];
  leverageSeries: LineSeries[];
  quarterLabels: string[];
}
export function debt(d: StockData): DebtSection {
  const R = d.ratios;
  const cur = currencyLabel(d);
  const qs = d.quarterlyHistory.slice(-6);
  const quarterLabels = qs.map((q) => qlabel(String(q.date)));
  if (d.financial) {
    const eta = R.equity_to_assets ?? null;
    return {
      bank: true,
      tiles: [{ k: "Özkaynak / aktif", v: eta !== null ? (pct(eta, 2) as string) : "veri yok", cap: "ratios.equity_to_assets", tip: "" }],
      netDebtBars: [],
      leverageSeries: [{ name: "Yükümlülük / aktif", vals: qs.map((q) => nv(q, "leverage")), cls: "c1", shape: 0 }],
      quarterLabels,
    };
  }
  const nd = R.net_debt ?? null;
  const ndText = (v: number) => (v < 0 ? `net nakit ${money(Math.abs(v))} ${cur}` : `${money(v)} ${cur}`);
  const tiles: Tile[] = [
    { k: "Net borç", v: nd !== null ? ndText(nd) : "veri yok", cap: "ratios.net_debt (toplam borç − nakit)", tip: nd !== null ? (full(nd, cur) as string) : "" },
  ];
  const ic = R.interest_coverage ?? null, de = R.debt_to_equity ?? null, cr = R.current_ratio ?? null, qr = R.quick_ratio ?? null;
  tiles.push(
    { k: "Faiz karşılama", v: ic !== null ? `${ratio(ic)}×` : "veri yok", cap: ic !== null ? "FAVÖK/faiz yerine FVÖK ÷ faiz gideri" : "FVÖK veya faiz gideri yok", tip: "" },
    { k: "Borç / özkaynak", v: de !== null ? (ratio(de) as string) : "veri yok", cap: "toplam borç ÷ özkaynak", tip: "" },
    { k: "Cari oran", v: cr !== null ? (ratio(cr) as string) : "veri yok", cap: "dönen varlıklar ÷ kısa vadeli yükümlülük", tip: "" },
    { k: "Likidite oranı", v: qr !== null ? (ratio(qr) as string) : "veri yok", cap: "(dönen varlık − stok) ÷ kısa vadeli yük.", tip: "" },
  );
  const bar = (label: string, v: Num): BarItem => ({
    label, v, sub: (v ?? 0) < 0 ? "net nakit" : null,
    tip: `Net borç/FAVÖK ${label}: ${v !== null ? ratio(v) : "veri yok"}`,
  });
  const netDebtBars = [...trimmedHistory(d).map((h) => bar(String(h.date).slice(0, 4), nv(h, "net_debt_ebitda"))), bar("TTM", R.net_debt_ebitda ?? null)];
  return { bank: false, tiles, netDebtBars, leverageSeries: [], quarterLabels };
}

// ------------------------------------------------------------------ 9. nakit kalitesi
export interface CashQuality {
  labels: string[];
  netIncome: BarItem[];
  cfo: BarItem[];
  fcf: BarItem[];
  chips: { label: string; value: string | null }[];
}
export function cashQuality(d: StockData): CashQuality {
  const cur = currencyLabel(d);
  const per = d.annual.slice(-4).map((a) => {
    const cfo = nv(a, "cfo"), capex = nv(a, "capex");
    return { y: String(a.date).slice(0, 4), ni: nv(a, "net_income"), cfo, fcf: cfo !== null && capex !== null && capex <= 0 ? cfo + capex : null };
  });
  per.push({ y: "TTM", ni: d.ttm.net_income ?? null, cfo: d.ttm.cfo ?? null, fcf: d.ratios.fcf ?? null });
  const mk = (name: string, pick: (p: (typeof per)[number]) => Num, tipf?: (p: (typeof per)[number]) => string): BarItem[] =>
    per.map((p) => ({ label: p.y, v: pick(p), tip: tipf ? tipf(p) : `${name} ${p.y}: ${pick(p) !== null ? full(pick(p), cur) : "veri yok"}` }));
  const chips = per.map((p) => ({
    label: p.y,
    value: p.ni !== null && p.cfo !== null && p.ni > 0 ? `${ratio(p.cfo / p.ni)}×` : null,
  }));
  return {
    labels: per.map((p) => p.y),
    netIncome: mk("Net kâr", (p) => p.ni),
    cfo: mk("İşletme nakit akışı", (p) => p.cfo),
    fcf: mk("SNA", (p) => p.fcf, (p) => `${p.y !== "TTM" ? "hesaplanan: işletme nakit akışı + yatırım harcaması" : "ratios.fcf (işletme nakit akışı − yatırım harcaması)"} · ${p.y}: ${p.fcf !== null ? full(p.fcf, cur) : "veri yok"}`),
    chips,
  };
}

// ------------------------------------------------------------------ 10. işletme sermayesi
export interface WorkingCapitalRow { code: string; name: string; days: Num; cls: "c1" | "c2" | "c3"; formula: string; frac: number }
export interface WorkingCapital { rows: WorkingCapitalRow[]; cycle: Num; missingCount: number }
export function workingCapital(d: StockData): WorkingCapital {
  const R = d.ratios;
  const defs: [string, string, Num, "c1" | "c2" | "c3", string][] = [
    ["DSO", "Alacak tahsil süresi", R.dso_days ?? null, "c1", "alacaklar ÷ satışlar × 365"],
    ["DIO", "Stokta kalma süresi", R.dio_days ?? null, "c3", "stok ÷ satılan malın maliyeti × 365"],
    ["DPO", "Borç ödeme süresi", R.dpo_days ?? null, "c2", "ticari borçlar ÷ satılan malın maliyeti × 365"],
  ];
  const cycle = R.cash_cycle_days ?? null;
  const mx = Math.max(...defs.map((x) => x[2]).filter((v): v is number => v !== null), cycle ?? 0, 1) * 1.12;
  return {
    rows: defs.map(([code, name, days, cls, formula]) => ({ code, name, days, cls, formula, frac: days !== null ? days / mx : 0 })),
    cycle,
    missingCount: defs.filter((x) => x[2] === null).length,
  };
}

// ------------------------------------------------------------------ 11. temettü ve geri alım
export interface DividendDoc { items: DividendItem[]; noDividend?: DividendItem[] }
export interface BuybackDoc { items: BuybackItem[] }

export interface DividendSection {
  /** KAP temettü verisi bu hissede var mı (items veya noDividend) */
  hasKap: boolean;
  bars: BarItem[] | null;
  payoutRatio: Num;
  latest: DividendItem | null;
  noDividend: DividendItem | null;
}
export function dividends(d: StockData, doc: DividendDoc | null | undefined): DividendSection {
  const cur = currencyLabel(d);
  const mine = (doc?.items ?? []).filter((i) => i.ticker === d.ticker).sort((a, b) => (a.publishedAt < b.publishedAt ? -1 : a.publishedAt > b.publishedAt ? 1 : 0));
  const nd = (doc?.noDividend ?? []).filter((i) => i.ticker === d.ticker).sort((a, b) => (a.publishedAt < b.publishedAt ? -1 : 1));
  const hasKap = mine.length > 0 || nd.length > 0;
  const items: BarItem[] = d.annual.slice(-5).map((a) => {
    const v = nv(a, "dividends_paid");
    const abs = v !== null ? Math.abs(v) : null;
    return { label: String(a.date).slice(0, 4), v: abs, tip: `Ödenen temettü ${String(a.date).slice(0, 4)} (nakit akış tablosu): ${abs !== null ? full(abs, cur) : "veri yok"}` };
  });
  const dpd = d.ttm.dividends_paid ?? null, ni = d.ttm.net_income ?? null;
  return {
    hasKap,
    bars: hasKap && hasValues(items) ? items : null,
    payoutRatio: dpd !== null && ni !== null && ni > 0 ? (Math.abs(dpd) / ni) * 100 : null,
    latest: mine[mine.length - 1] ?? null,
    noDividend: nd[nd.length - 1] ?? null,
  };
}

export interface BuybackProgram {
  boardDecisionDate: string | null;
  item: BuybackItem;
  usedPct: Num;
  noticeCount: number;
}
export type BuybackResult =
  | { status: "ok"; programs: BuybackProgram[] }
  | { status: "none" }
  | { status: "ambiguous"; reason: string };

const idxNum = (s: string) => (/^\d+$/.test(s) ? Number(s) : 0);
/**
 * KAP geri alım bildirimleri KÜMÜLATİFTİR (her bildirim programın başından beri toplamı verir): toplanmaz.
 * Program başına yalnızca en son bildirim alınır (son işlem tarihi, sonra yayın zamanı, sonra bildirim no).
 * Program kararı tarihi olmayan birden çok bildirim ya da kümülatifliği bozan (daha küçük toplamlı "en son") bildirim → temiz çıkarılamaz.
 */
export function latestBuybackPrograms(doc: BuybackDoc | null | undefined, ticker: string): BuybackResult {
  const mine = (doc?.items ?? []).filter((i) => i.ticker === ticker && n(i.totalNominal) !== null);
  if (!mine.length) return { status: "none" };
  const groups = new Map<string, BuybackItem[]>();
  for (const i of mine) {
    const k = i.boardDecisionDate ?? "";
    groups.set(k, [...(groups.get(k) ?? []), i]);
  }
  const programs: BuybackProgram[] = [];
  for (const [k, list] of groups) {
    if (k === "" && list.length > 1) return { status: "ambiguous", reason: "program karar tarihi olmayan birden çok bildirim var; hangisinin son kümülatif bildirim olduğu belirlenemedi" };
    const sorted = [...list].sort((a, b) =>
      a.lastTradeDate !== b.lastTradeDate ? (a.lastTradeDate < b.lastTradeDate ? -1 : 1)
        : a.publishedAt !== b.publishedAt ? (a.publishedAt < b.publishedAt ? -1 : 1)
          : idxNum(a.disclosureIndex) - idxNum(b.disclosureIndex));
    const latest = sorted[sorted.length - 1];
    if (list.some((x) => x.totalNominal > latest.totalNominal)) return { status: "ambiguous", reason: "bildirimlerin kümülatif toplamları tutarsız; program toplamı güvenle çıkarılamadı" };
    const amount = n(latest.amountTry), fund = n(latest.fundTotalTry);
    programs.push({ boardDecisionDate: latest.boardDecisionDate ?? null, item: latest, usedPct: amount !== null && fund ? (amount / fund) * 100 : null, noticeCount: list.length });
  }
  programs.sort((a, b) => ((a.boardDecisionDate ?? "") < (b.boardDecisionDate ?? "") ? -1 : 1));
  return { status: "ok", programs };
}

// ------------------------------------------------------------------ 12. kontrol listesi
/** Holding: konsolide nakit akışı finansal iştirakleri de içerir; nakit akışı maddeleri ölçülmez. */
export const HOLDING_CASH_NOTE = "holding için uygulanmaz: konsolide nakit akışı finansal iştirakleri de içerir";
export interface CheckItem { title: string; ok: boolean | null; label: "sağlandı" | "sağlanmadı" | "uygulanamaz" | "veri yok"; detail: string }
export interface Checklist { items: CheckItem[]; measured: number; passed: number; unmeasured: number; fyYear: string }
export function checklist(d: StockData): Checklist {
  const R = d.ratios, T = d.ttm, cur = currencyLabel(d);
  const fy = d.annual[d.annual.length - 1];
  const fyY = fy ? String(fy.date).slice(0, 4) : "son yıl";
  const items: CheckItem[] = [];
  const tl = (v: number) => `${money(v)} ${cur}`;
  const chk = (title: string, a: Num, b: Num, la: string, lb: string, fmt: (v: number) => string, rule: (a: number, b: number) => boolean, na: string | false = false) => {
    if (na) return items.push({ title, ok: null, label: "uygulanamaz", detail: na });
    if (a === null || b === null) return items.push({ title, ok: null, label: "veri yok", detail: "ölçülemedi — gerekli değerlerden biri kaynakta yok" });
    const ok = rule(a, b);
    items.push({ title, ok, label: ok ? "sağlandı" : "sağlanmadı", detail: `${la}: ${fmt(a)}  ·  ${lb}: ${fmt(b)}` });
  };
  const bank = d.financial;
  const bankNa: string | false = bank ? "banka için uygulanmaz" : false;
  const cfNa: string | false = bank ? "banka için uygulanmaz" : d.isHolding ? HOLDING_CASH_NOTE : false;
  const fyN = (k: string) => nv(fy, k);
  chk("Net kâr pozitif", T.net_income ?? null, 0, "TTM net kâr", "eşik", tl, (a) => a > 0);
  chk("İşletme nakit akışı pozitif", T.cfo ?? null, 0, "TTM işletme nakit akışı", "eşik", tl, (a) => a > 0, cfNa);
  chk("İşletme nakit akışı > net kâr", T.cfo ?? null, T.net_income ?? null, "işletme nak. akışı", "net kâr", tl, (a, b) => a > b, cfNa);
  chk("ROA yükseliyor", R.roa ?? null, lastNonNull(d.history, "roa"), "TTM ROA", `${fyY} ROA`, (v) => pct(v, 2) as string, (a, b) => a > b);
  const taT = T.total_assets ?? null, taP = fyN("total_assets");
  const levT = T.total_debt != null && taT ? T.total_debt / taT : null;
  const levP = fyN("total_debt") !== null && taP ? (fyN("total_debt") as number) / taP : null;
  chk("Kaldıraç düşüyor (toplam borç ÷ aktif)", levT, levP, "TTM", fyY, (v) => pct(v * 100, 2) as string, (a, b) => a < b);
  chk("Cari oran yükseliyor", R.current_ratio ?? null, lastNonNull(d.history, "current_ratio"), "TTM", fyY, (v) => ratio(v) as string, (a, b) => a > b, bankNa);
  chk("Pay sayısı artmadı", T.shares ?? null, fyN("shares"), "TTM pay", `${fyY} pay`, (v) => num(v, 0) as string, (a, b) => a <= b);
  chk("Brüt marj yükseliyor", R.gross_margin ?? null, lastNonNull(d.history, "gross_margin"), "TTM", fyY, (v) => pct(v, 2) as string, (a, b) => a > b, bankNa);
  const atT = T.revenue != null && taT ? T.revenue / taT : null;
  const atP = fyN("revenue") !== null && taP ? (fyN("revenue") as number) / taP : null;
  chk("Aktif devir hızı yükseliyor (hasılat ÷ aktif)", atT, atP, "TTM", fyY, (v) => ratio(v, 3) as string, (a, b) => a > b);
  const meas = items.filter((i) => i.ok !== null);
  return { items, measured: meas.length, passed: meas.filter((i) => i.ok).length, unmeasured: items.length - meas.length, fyYear: fyY };
}

// ------------------------------------------------------------------ çarpanın kendi geçmişi (PD/DD ve F/K bandı)
/** Finansal rapor, dönem sonundan bu kadar gün sonra kamuya açık kabul edilir (varsayım). */
export const REPORT_LAG_DAYS = 75;
export const BAND_MIN_WEEKS = 52;
export const BAND_MIN_POINTS = 26;
export const BAND_SHARES_NOTE = "güncel pay adediyle hesaplanan; bedelli sermaye artırımı olan dönemlerde sapar";

export function addDays(iso: string, days: number): string {
  const t = Date.UTC(Number(iso.slice(0, 4)), Number(iso.slice(5, 7)) - 1, Number(iso.slice(8, 10))) + days * 86400000;
  return new Date(t).toISOString().slice(0, 10);
}

export interface FiscalYear { date: string; equity: Num; netIncome: Num }
/** t tarihinde (rapor gecikmesi dahil) kamuya açık olan en son mali yıl; yoksa null. Look-ahead yok: date + lag ≤ t. */
export function fiscalYearAsOf(years: FiscalYear[], t: string, lagDays = REPORT_LAG_DAYS, ok: (y: FiscalYear) => boolean = () => true): FiscalYear | null {
  let best: FiscalYear | null = null;
  for (const y of years) {
    if (!isoOk(y.date) || addDays(y.date, lagDays) > t || !ok(y)) continue;
    if (best === null || y.date > best.date) best = y;
  }
  return best;
}

export interface BandPoint { date: string; value: number }
export interface BandStats { min: number; median: number; max: number; current: number; currentDate: string; diffPct: number; years: number }
export interface BandSeries { name: "PD/DD" | "F/K"; points: BandPoint[]; stats: BandStats; sentence: string; formula: string }
export type HistoricalBand = { status: "ok"; shares: number; sharesSource: "ttm" | "annual"; series: BandSeries[]; note: string } | { status: "veri yok"; reason: string };

const median = (xs: number[]) => {
  const s = [...xs].sort((a, b) => a - b);
  const m = s.length >> 1;
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
};

export function bandStats(points: BandPoint[]): BandStats {
  const vals = points.map((p) => p.value);
  const last = points[points.length - 1];
  const med = median(vals);
  const days = (Date.parse(last.date) - Date.parse(points[0].date)) / 86400000;
  return { min: Math.min(...vals), median: med, max: Math.max(...vals), current: last.value, currentDate: last.date, diffPct: (last.value / med - 1) * 100, years: days / 365.25 };
}

function bandSentence(name: string, s: BandStats): string {
  const yrs = num(s.years, 1, 1);
  if (Math.abs(s.diffPct) < 0.05) return `Bugünkü ${name} değeri (${ratio(s.current)}), son ${yrs} yılın medyanıyla aynı düzeyde.`;
  return `Bugünkü ${name} değeri (${ratio(s.current)}), son ${yrs} yılın medyanının (${ratio(s.median)}) %${num(Math.abs(s.diffPct), 1, 1)} ${s.diffPct > 0 ? "üstünde" : "altında"}.`;
}

export function historicalBand(d: StockData, prices: Price[] | null | undefined, lagDays = REPORT_LAG_DAYS): HistoricalBand {
  const no = (reason: string): HistoricalBand => ({ status: "veri yok", reason });
  const px = prices ?? [];
  if (d.currency !== "TRY") return no(`şirket tutarları ${d.currency} olarak raporlanıyor; geçmiş kur verisi olmadığından TL fiyatla oranlanamadı`);
  if (px.length < BAND_MIN_WEEKS) return no(`haftalık fiyat geçmişi ${BAND_MIN_WEEKS} haftadan kısa`);
  const years: FiscalYear[] = d.annual.filter((a) => isoOk(a.date)).map((a) => ({ date: String(a.date), equity: nv(a, "equity"), netIncome: nv(a, "net_income") }));
  if (years.filter((y) => y.equity !== null).length < 2) return no("özkaynağı bilinen mali yıl sayısı 2'den az");
  const shares = (d.ttm.shares ?? 0) > 0 ? (d.ttm.shares as number) : null;
  const shares2 = shares ?? [...d.annual].reverse().map((a) => nv(a, "shares")).find((v): v is number => v !== null && v > 0) ?? null;
  if (shares2 === null) return no("pay adedi kaynakta yok");
  const pbPts: BandPoint[] = [], pePts: BandPoint[] = [];
  for (const [date, price] of px) {
    const eq = fiscalYearAsOf(years, date, lagDays, (y) => y.equity !== null && y.equity > 0);
    if (eq) pbPts.push({ date, value: (price * shares2) / (eq.equity as number) });
    const ni = fiscalYearAsOf(years, date, lagDays); // F/K: son kamuya açık TAM YIL; kârı ≤ 0 ise o hafta atlanır
    if (ni && ni.netIncome !== null && ni.netIncome > 0) pePts.push({ date, value: (price * shares2) / ni.netIncome });
  }
  const series: BandSeries[] = [];
  if (pbPts.length >= BAND_MIN_POINTS) {
    const stats = bandStats(pbPts);
    series.push({ name: "PD/DD", points: pbPts, stats, sentence: bandSentence("PD/DD", stats), formula: "hafta sonu fiyatı × pay adedi ÷ o tarihte kamuya açık son mali yıl sonu özkaynağı" });
  }
  if (pePts.length >= BAND_MIN_POINTS) {
    const stats = bandStats(pePts);
    series.push({ name: "F/K", points: pePts, stats, sentence: bandSentence("F/K", stats), formula: "hafta sonu fiyatı × pay adedi ÷ o tarihte kamuya açık son tam yıl net kârı (kâr ≤ 0 ise hafta atlanır)" });
  }
  if (!series.length) return no("oranı hesaplanabilen hafta sayısı yetersiz (özkaynak/net kâr ≤ 0 ya da rapor tarihleri fiyat aralığının dışında)");
  return {
    status: "ok", shares: shares2, sharesSource: shares !== null ? "ttm" : "annual", series,
    note: `Varsayım: mali yıl raporu dönem sonundan ${lagDays} gün sonra kamuya açık sayılır; bir haftanın değeri yalnızca o tarihte açık olan rapora dayanır (ileriye bakış yok). Pay adedi: ${num(shares2, 0)} — ${BAND_SHARES_NOTE}. Fiyatlar bedelsiz düzeltmelidir; bu yüzden güncel pay adedi bedelsiz artırımlarda tutarlıdır. Güncel çarpandan (son çeyrek özkaynağı/TTM kâr) birebir aynı olmayabilir.`,
  };
}

// ------------------------------------------------------------------ başlık: fiyat çizgisi
export interface Spark { points: Price[]; minIdx: number; maxIdx: number }
export function sparkline(prices: Price[] | null | undefined): Spark | null {
  const p = prices ?? [];
  if (p.length < 2) return null;
  let minIdx = 0, maxIdx = 0;
  p.forEach((x, i) => { if (x[1] < p[minIdx][1]) minIdx = i; if (x[1] > p[maxIdx][1]) maxIdx = i; });
  return { points: p, minIdx, maxIdx };
}
