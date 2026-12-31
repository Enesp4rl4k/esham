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
/** Yüzde: eksi önde ve tutarlı ("−%4,56"); yuvarlanınca sıfıra inen değerde eksi yazılmaz. */
export function pct(v: Num | undefined, d = 1): string | null {
  if (v === null || v === undefined || !Number.isFinite(v)) return null;
  const s = num(v, d, d) as string;
  return s.startsWith(MINUS) ? MINUS + "%" + s.slice(1) : "%" + s;
}
export function spct(v: Num | undefined, d = 1): string | null {
  if (v === null || v === undefined || !Number.isFinite(v)) return null;
  const s = num(Math.abs(v), d, d) as string;
  if (!/[1-9]/.test(s)) return "%" + s;
  return (v >= 0 ? "+%" : MINUS + "%") + s;
}
export const ratio = (v: Num | undefined, d = 2): string | null => (v === null || v === undefined ? null : num(v, d, 1));

/** Büyük tutar: tn / mr / mn (birim TL; ham tam değer ipucunda). Birim, yuvarlanmış değere göre seçilir ("1.000,0 mn" yerine "1,0 mr"). */
export function money(v: Num | undefined, d = 1): string | null {
  if (v === null || v === undefined || !Number.isFinite(v)) return null;
  const a = Math.abs(v);
  const rd = (x: number, dd: number) => Number(x.toFixed(dd));
  let body: string;
  if (a >= 1e12 || (a >= 1e9 && rd(a / 1e9, d) >= 1000)) body = `${num(a / 1e12, 2, 2)} tn`;
  else if (a >= 1e9 || (a >= 1e6 && rd(a / 1e6, d) >= 1000)) body = `${num(a / 1e9, d, d)} mr`;
  else if (a >= 1e6) body = `${num(a / 1e6, d, d)} mn`;
  else body = num(a, 0) as string;
  return (v < 0 && /[1-9]/.test(body) ? MINUS : "") + body;
}
export const full = (v: Num | undefined, cur = "TL"): string | null => (v === null || v === undefined ? null : `${num(v, 0)} ${cur}`);

const isoOk = (d: unknown): d is string => typeof d === "string" && /^\d{4}-\d{2}-\d{2}/.test(d);
export const monYear = (d: string) => (isoOk(d) ? `${MONTHS[Number(d.slice(5, 7)) - 1]} ${d.slice(0, 4)}` : "—");
export const qlabel = (d: string) => (isoOk(d) ? `${d.slice(0, 4)}/${Number(d.slice(5, 7))}` : "—");
export const dmy = (d: string | null | undefined) => (isoOk(d) ? `${Number(d.slice(8, 10))} ${MONTHS[Number(d.slice(5, 7)) - 1]} ${d.slice(0, 4)}` : "—");

/** Haftalık serinin tarihi hafta-başıdır; tek bir işlem günü gibi yazılmaz. */
export const weekOf = (d: string | null | undefined) => (isoOk(d) ? `${dmy(d)} haftası` : "—");

// ------------------------------------------------------------------ ham veri tipleri (tümü savunmacı)
export interface GrowthPoint { date: string; value: Num; growth_pct: Num }
export type Basis = "TTM" | "yillik" | null;
export interface FlowPeriod { basis: "TTM" | "yillik"; period: string }
export interface Unusual { numeratorItem: string; numerator: number; denominatorItem: string; denominator: number }
export interface StockData {
  ticker: string;
  name: string;
  sector: string;
  financial: boolean;
  isHolding: boolean;
  currency: string;
  fxToTry: Num;
  /** Ham kaynak alanları; etikete `lib/source-labels` çevirir (burada varsayılan yok) */
  data_source: string | null;
  annual_source: string | null;
  updatedAt: string;
  asOf: string;
  price: Num;
  /** Fiyatın son işlem günü (bot: Yahoo regularMarketTime, TSİ); eski dosyalarda null */
  priceDate: string | null;
  /** Hisse düzeyi esas: net kâr ve hasılat gerçek son 12 ay ise "TTM"; karışık/yok ise null */
  basis: Basis;
  /** Akım rakamlarının dönem sonu ("" = bilinmiyor: eski dosyada yıllık esas ya da karışık) */
  period: string;
  /** Kalem → esas ve dönem; alanı olmayan eski dosyalarda null */
  flowPeriods: Record<string, FlowPeriod> | null;
  /** Yıllık tabloya dayanan oran → mali yıl sonu; eski dosyalarda null */
  annualRatios: Record<string, string> | null;
  /** Paydası çok küçük ("olağan dışı") oranlar → ham pay/payda (raporlama para birimi); eski dosyalarda boş */
  unusual: Record<string, Unusual>;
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
  const asOf = typeof d.as_of === "string" ? d.as_of : "";
  const basis: Basis = d.basis === "TTM" || d.basis === "yillik" ? d.basis : null;
  let flowPeriods: StockData["flowPeriods"] = null, annualRatios: StockData["annualRatios"] = null;
  if (d.flow_periods && d.annual_ratios) {
    flowPeriods = {};
    for (const [k, v] of Object.entries(rec(d.flow_periods))) {
      const { basis: b, period: p } = rec(v);
      if ((b === "TTM" || b === "yillik") && isoOk(p)) flowPeriods[k] = { basis: b, period: p };
    }
    annualRatios = Object.fromEntries(Object.entries(rec(d.annual_ratios)).filter((e): e is [string, string] => isoOk(e[1])));
  }
  const unusual: StockData["unusual"] = {};
  for (const [k, v] of Object.entries(rec(d.unusual))) {
    const u = rec(v), numerator = n(u.numerator), denominator = n(u.denominator);
    if (numerator !== null && denominator !== null) unusual[k] = { numeratorItem: String(u.numerator_item), numerator, denominatorItem: String(u.denominator_item), denominator };
  }
  return {
    ticker: typeof d.ticker === "string" ? d.ticker : "",
    name: typeof d.name === "string" ? d.name : "",
    sector,
    financial: d.financial === true,
    isHolding: sector === "Holding",
    currency: typeof d.currency === "string" && d.currency ? d.currency : "TRY",
    fxToTry: n(d.fx_to_try),
    data_source: typeof d.data_source === "string" ? d.data_source : null,
    annual_source: typeof d.annual_source === "string" ? d.annual_source : null,
    updatedAt: typeof d.updated_at === "string" ? d.updated_at : "",
    asOf,
    basis,
    // Eski dosya yıllık esasta hangi yılın kullanıldığını yazmıyordu: as_of'u o rakamların dönemi gibi göstermeyiz.
    period: isoOk(d.period) ? d.period : flowPeriods === null && basis === "TTM" ? asOf : "",
    flowPeriods,
    annualRatios,
    unusual,
    price: n(d.price),
    priceDate: typeof d.price_date === "string" && isoOk(d.price_date) ? d.price_date : null,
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

// ------------------------------------------------------------------ rakamların esası ve dönemi
type BasisData = Pick<StockData, "basis" | "period" | "flowPeriods" | "annualRatios">;
/** "Yıllık · 2025"; mali yıl bilinmiyorsa "Yıllık" */
export const annualText = (period?: string) => (isoOk(period) ? `Yıllık · ${period.slice(0, 4)}` : "Yıllık");
const stockTag = (d: BasisData): string | null => (d.basis === "TTM" ? "TTM" : d.basis === "yillik" ? annualText(d.period) : null);
/** Akım kalemlerinin esası: "TTM" | "Yıllık · 2025" | null (söylenemez). Dönem kaydı yoksa hisse düzeyi esas. */
export function flowTag(d: BasisData, ...keys: string[]): string | null {
  const ps = keys.map((k) => d.flowPeriods?.[k]).filter((p): p is FlowPeriod => p !== undefined);
  if (!ps.length) return stockTag(d);
  const annual = ps.find((p) => p.basis === "yillik");
  return annual ? annualText(annual.period) : "TTM";
}
/** Yayınlanmış bir oranın esası (bot `annual_ratios`); eski dosyada hisse düzeyi esas. */
export function ratioTag(d: Pick<StockData, "ratios"> & BasisData, key: string): string | null {
  if (d.annualRatios === null || (d.ratios[key] ?? null) === null) return stockTag(d);
  return d.annualRatios[key] ? annualText(d.annualRatios[key]) : "TTM";
}
/** İki kalem farklı 12 aylık dönemlere mi dayanıyor? (dönem kaydı yoksa bilinemez → false) */
export function mixedPeriods(d: BasisData, a: string, b: string): boolean {
  const x = d.flowPeriods?.[a], y = d.flowPeriods?.[b];
  return !!x && !!y && x.period !== y.period;
}
const ITEM_NAMES: Record<string, string> = {
  market_cap: "piyasa değeri", enterprise_value: "firma değeri", net_debt: "net borç", net_income: "net kâr", dividends_paid: "temettü",
  ebit: "FVÖK", ebitda: "FAVÖK", revenue: "hasılat", interest_expense: "faiz gideri",
};
/** "Olağan dışı. Payda çok küçük: net kâr 2,2 mn TL, temettü 55,0 mn TL"; işaretli değilse null. Gider/ödeme kalemlerinin işareti kaynağa göre değişir → mutlak. */
export function unusualText(d: Pick<StockData, "unusual" | "currency">, key: string): string | null {
  const u = d.unusual[key];
  if (!u) return null;
  const item = (k: string, v: number) => `${ITEM_NAMES[k] ?? k} ${money(k === "dividends_paid" || k === "interest_expense" ? Math.abs(v) : v)} ${currencyLabel(d)}`;
  return `Olağan dışı. Payda çok küçük: ${item(u.denominatorItem, u.denominator)}, ${item(u.numeratorItem, u.numerator)}`;
}
/** "Dağıtım oranı (TTM)"; esas söylenemiyorsa yalın ad */
export const withTag = (text: string, tag: string | null) => (tag ? `${text} (${tag})` : text);
/** "TTM net kâr"; esas söylenemiyorsa yalın ad */
const tagged = (tag: string | null, text: string) => (tag ? `${tag} ${text}` : text);
/** Başlık satırı: "dönem Eyl 2026 (2026/9) · TTM (son 12 ay)" | "dönem Ara 2025 (2025/12) · Yıllık" */
export function periodText(d: BasisData & Pick<StockData, "asOf">): string {
  const p = d.period || (d.basis === null ? d.asOf : "");
  const parts = [p ? `dönem ${monYear(p)} (${qlabel(p)})` : "", d.basis === "TTM" ? "TTM (son 12 ay)" : d.basis === "yillik" ? "Yıllık" : ""];
  return parts.filter(Boolean).join(" · ");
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

/** "banka" yalnızca Bankacılık sektöründe; diğer finansal şirketlerde (sigorta, aracı kurum) "finansal şirket". */
export const isBank = (d: Pick<StockData, "financial" | "sector">) => d.financial && d.sector === "Bankacılık";
export const financeNoun = (d: Pick<StockData, "financial" | "sector">) => (isBank(d) ? "banka" : "finansal şirket");

/** Tutar birimi: TRY → "TL", diğerleri kendi kodu (ör. EUR). */
export const currencyLabel = (d: Pick<StockData, "currency">) => (d.currency === "TRY" ? "TL" : d.currency);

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
  /** Etkileşimli ipucu: tam duyarlıklı, birimli değer (yoksa grafiğin biçimleyicisi kullanılır) */
  valueText?: string;
  /** Hesaplanan değerin formül etiketi (ipucunda gösterilir) */
  formula?: string;
  /** Çubuk altındaki görünür değişim satırları (yıllık / çeyreklik) */
  chg?: BarChg;
  /** İpucundaki değişim satırları (karşılaştırılan dönem ve taban değeriyle) */
  lines?: string[];
}
export interface LineSeries { name: string; vals: Num[]; cls: "c1" | "c2" | "c3"; shape: 0 | 1 | 2 }

// ------------------------------------------------------------------ değişim hesabı (yüzde / puan / kelime)
/** profit: kâr/zarar sözcükleri; flow: nakit akışı vb. için pozitif/negatif */
export type ChangeKind = "profit" | "flow";
export interface Change {
  /** Yüzde değişim; taban ≤ 0, işaret değişimi veya veri yoksa null */
  pct: Num;
  dir: -1 | 0 | 1;
  /** İşaret değişiminde yüzde yerine sözcük ("kârdan zarara") */
  words: string | null;
  /** Yüzde neden yok ("önceki dönem ≤ 0", "önceki dönem verisi yok") */
  why: string | null;
  /** Yüzde veri dosyasındaki growth_pct'ten geldi (hesaplanan değil) */
  fromData?: boolean;
}
export interface BarChg { yoy: Change; qoq: Change | null }

const noChange = (why: string): Change => ({ pct: null, dir: 0, words: null, why });
/** (bu ÷ önceki − 1) × 100; yalnızca önceki > 0 ve bu ≥ 0 iken. Taban ≤ 0 veya işaret değişimi yüzde üretmez. */
export function pctChange(cur: Num, prev: Num, kind: ChangeKind = "flow"): Change {
  if (cur === null) return noChange("bu dönem verisi yok");
  if (prev === null) return noChange("önceki dönem verisi yok");
  if (prev <= 0) {
    if (prev < 0 && cur > 0) return { pct: null, dir: 1, words: kind === "profit" ? "zarardan kâra" : "negatiften pozitife", why: null };
    return noChange("önceki dönem ≤ 0");
  }
  if (cur < 0) return { pct: null, dir: -1, words: kind === "profit" ? "kârdan zarara" : "pozitiften negatife", why: null };
  const p = (cur / prev - 1) * 100;
  return { pct: p, dir: p >= 0 ? 1 : -1, words: null, why: null };
}
const arrow = (dir: -1 | 0 | 1) => (dir >= 0 ? "▲ " : "▼ ");
/** Çubuk altı satır metni. level 0: ▲ +%12,3 · 1: ▲ +%12 · 2: +%12 (dar alanda); yüzde yoksa "—" */
export function changeRow(c: Change, level: 0 | 1 | 2 = 0): string {
  if (c.pct === null) return "—";
  return (level < 2 ? arrow(c.dir) : "") + (spct(c.pct, level === 0 ? 1 : 0) as string);
}
/** Tablo / ekran okuyucu hücresi: yüzde, sözcük ya da "—" */
export function changeCell(c: Change | null): string {
  if (!c) return "—";
  return c.pct !== null ? arrow(c.dir) + (spct(c.pct, 1) as string) : c.words ?? "—";
}
function changeLine(name: string, baseLabel: string | null, baseVal: string | null, c: Change): string {
  const base = baseLabel ? ` (${baseLabel}${baseVal ? `: ${baseVal}` : ""})` : "";
  if (c.pct !== null) return `${name}${base}: ${arrow(c.dir)}${spct(c.pct, 1)}${c.fromData ? " — veri dosyasındaki growth_pct" : ""}`;
  if (c.words) return `${name}${base}: ${c.words}`;
  return `${name}${base}: — (${c.why ?? "veri yok"})`;
}
/** Oran/marj (zaten %) değişimi: yüzde değil "puan". null → null */
export function ppChange(cur: Num, prev: Num): { pp: Num; dir: -1 | 0 | 1; text: string | null } {
  if (cur === null || prev === null) return { pp: null, dir: 0, text: null };
  const d = cur - prev;
  const body = num(Math.abs(d), 1, 1) as string;
  if (!/[1-9]/.test(body)) return { pp: d, dir: 0, text: `${body} puan` };
  return { pp: d, dir: d > 0 ? 1 : -1, text: `${d > 0 ? "▲ +" : "▼ " + MINUS}${body} puan` };
}

/** Oran serilerinde (yüzde değil, kat) önceki yıla mutlak fark; taban ≤ 0 sorunu olmadığından yüzde yerine fark. */
export function diffLine(name: string, labels: string[], vals: Num[], i: number, unit: string): string {
  const prev = i > 0 ? vals[i - 1] : null, cur = vals[i];
  if (i === 0) return `${name}: — (önceki dönem bu seride yok)`;
  if (cur === null || prev === null) return `${name} (${labels[i - 1]}): — (veri yok)`;
  const d = cur - prev;
  const body = num(Math.abs(d), 2, 2) as string;
  const sign = !/[1-9]/.test(body) ? "" : d > 0 ? "▲ +" : "▼ " + MINUS;
  return `${name} (${labels[i - 1]}: ${ratio(prev)}${unit}): ${sign}${body}${unit}`;
}

export interface PeriodRef { idx: number | null; label: string | null }
/** Etiketlerden (yıl: "2025"; çeyrek: "2025/6") bir önceki yıl ve bir önceki çeyrek referansları. */
export function periodRefs(labels: string[], mode: "year" | "quarter"): { yoy: PeriodRef; qoq: PeriodRef }[] {
  const find = (l: string | null): PeriodRef => ({ idx: l === null ? null : labels.indexOf(l) >= 0 ? labels.indexOf(l) : null, label: l });
  return labels.map((lab) => {
    if (mode === "year") {
      const y = /^\d{4}$/.test(lab) ? Number(lab) : null;
      return { yoy: find(y === null ? null : String(y - 1)), qoq: { idx: null, label: null } };
    }
    const m = /^(\d{4})\/(\d{1,2})$/.exec(lab);
    if (!m) return { yoy: find(null), qoq: find(null) };
    const y = Number(m[1]), mo = Number(m[2]);
    return { yoy: find(`${y - 1}/${mo}`), qoq: find(mo > 3 ? `${y}/${mo - 3}` : `${y - 1}/${mo + 9}`) };
  });
}

export interface PeriodChanges { chg: BarChg[]; lines: string[][]; discrepancies: { label: string; computed: number; data: number }[] }
/**
 * Bir zaman serisinin yıllık ve (çeyrekte) çeyreklik değişimleri; yalnızca serinin kendi değerlerinden.
 * dataYoy verilirse (growth_pct) ve hesaplanabilir yüzde varsa VERİDEKİ değer korunur; fark 0,06 puanı aşarsa discrepancies'e yazılır.
 * Taban yoksa ama veride growth_pct varsa veri değeri "veri dosyasındaki growth_pct" etiketiyle gösterilir.
 */
export function periodChanges(a: {
  labels: string[]; vals: Num[]; mode: "year" | "quarter"; kind: ChangeKind; money: (v: number) => string; dataYoy?: Num[];
}): PeriodChanges {
  const refs = periodRefs(a.labels, a.mode);
  const names = a.mode === "quarter" ? { yoy: "Geçen yılın aynı çeyreği", qoq: "Önceki çeyrek" } : { yoy: "Önceki yıl", qoq: "" };
  const discrepancies: PeriodChanges["discrepancies"] = [];
  const chg: BarChg[] = [], lines: string[][] = [];
  a.labels.forEach((lab, i) => {
    const cur = a.vals[i];
    const r = refs[i];
    const baseOf = (p: PeriodRef): Num => (p.idx !== null ? a.vals[p.idx] : null);
    const yb = baseOf(r.yoy);
    let yoy = r.yoy.idx === null ? noChange("karşılaştırma dönemi bu seride yok") : pctChange(cur, yb, a.kind);
    const dy = a.dataYoy?.[i] ?? null;
    if (dy !== null) {
      if (yoy.pct !== null) {
        if (Math.abs(yoy.pct - dy) > 0.06) discrepancies.push({ label: lab, computed: yoy.pct, data: dy });
        yoy = { pct: dy, dir: dy >= 0 ? 1 : -1, words: null, why: null, fromData: false };
      } else if (yoy.words === null && (r.yoy.idx === null || yb === null) && cur !== null && cur >= 0) {
        yoy = { pct: dy, dir: dy >= 0 ? 1 : -1, words: null, why: null, fromData: true };
      }
    }
    const qoq = a.mode === "quarter" ? (r.qoq.idx === null ? noChange("karşılaştırma dönemi bu seride yok") : pctChange(cur, baseOf(r.qoq), a.kind)) : null;
    chg.push({ yoy, qoq });
    const ls = [changeLine(names.yoy, r.yoy.label, yb !== null ? a.money(yb) : r.yoy.idx !== null ? "veri yok" : null, yoy)];
    if (qoq) ls.push(changeLine(names.qoq, r.qoq.label, baseOf(r.qoq) !== null ? a.money(baseOf(r.qoq) as number) : r.qoq.idx !== null ? "veri yok" : null, qoq));
    lines.push(ls);
  });
  return { chg, lines, discrepancies };
}

/** Bant grafiği ipucu satırları: tarih, değer ve medyana göre konum (hesaplanan). */
export function bandTipRows(name: string, date: string, value: number, median: number): { title: string; rows: string[]; note: string } {
  const pos = median > 0
    ? (Math.abs((value / median - 1) * 100) < 0.05 ? "medyanla aynı düzeyde" : `medyanın %${num(Math.abs((value / median - 1) * 100), 1, 1)} ${value > median ? "üstünde" : "altında"}`)
    : "—";
  return {
    title: weekOf(date),
    rows: [`${name}: ${ratio(value)}`, `Medyana göre: ${pos} (medyan ${ratio(median)})`],
    note: "hesaplanan: değer ÷ medyan − 1",
  };
}

export const hasValues = (items: { v: Num }[]) => items.some((i) => i.v !== null);
export const seriesHas = (s: { vals: Num[] }) => s.vals.some((v) => v !== null);


/** Verideki growth_pct'in düz metni (geriye dönük alan; grafikte görünür satır artık `chg` ile çizilir). */
function yoySub(g: Num): { sub: string | null; subDir: -1 | 0 | 1 } {
  if (g === null) return { sub: null, subDir: 0 };
  return { sub: (g >= 0 ? "▲ " : "▼ ") + spct(g), subDir: g >= 0 ? 1 : -1 };
}

// ------------------------------------------------------------------ 2-3. çeyreklik ve yıllık seriler
export interface QuarterlySection { revenue: BarItem[]; ebitda: BarItem[] | null; netIncome: BarItem[] }

export function quarterlySection(d: StockData): QuarterlySection {
  const cur = currencyLabel(d);
  const qh = new Map(d.quarterlyHistory.map((q) => [String(q.date), q]));
  const rows = (src: GrowthPoint[], name: string, kind: ChangeKind = "profit"): BarItem[] => {
    const pts = src.slice(-6);
    const pc = periodChanges({ labels: pts.map((r) => qlabel(r.date)), vals: pts.map((r) => r.value), mode: "quarter", kind, money: (v) => full(v, cur) as string, dataYoy: pts.map((r) => r.growth_pct) });
    return pts.map((r, i) => ({
      label: qlabel(r.date), v: r.value, ...yoySub(r.growth_pct), chg: pc.chg[i], lines: pc.lines[i], valueText: r.value !== null ? (full(r.value, cur) as string) : undefined,
      tip: `${name} · ${qlabel(r.date)}: ${r.value !== null ? full(r.value, cur) : "veri yok"}` + (r.growth_pct !== null ? ` · YoY ${spct(r.growth_pct)}` : ""),
    }));
  };
  const revName = d.financial ? "Hasılat" : "Satışlar";
  const revenue = rows(d.growth.quarterlyRevenue, revName, "flow");
  let ebitda: BarItem[] | null = null;
  if (!d.financial) {
    const pts = d.growth.quarterlyRevenue.slice(-6).map((r) => {
      const m = nv(qh.get(r.date), "ebitda_margin");
      return { r, m, v: m !== null && r.value !== null ? (r.value * m) / 100 : null };
    });
    const pc = periodChanges({ labels: pts.map((p) => qlabel(p.r.date)), vals: pts.map((p) => p.v), mode: "quarter", kind: "profit", money: (v) => full(v, cur) as string });
    ebitda = pts.map(({ r, m, v }, i) => {
      const tip = v !== null ? `hesaplanan: FAVÖK marjı %${num(m, 2)} × satışlar ${full(r.value, cur)} = ${full(v, cur)}` : `${qlabel(r.date)}: FAVÖK marjı veya satış verisi yok`;
      return { label: qlabel(r.date), v, chg: pc.chg[i], lines: pc.lines[i], valueText: v !== null ? (full(v, cur) as string) : undefined, formula: v !== null ? tip : undefined, tip };
    });
  }
  return { revenue, ebitda, netIncome: rows(d.growth.quarterlyNetIncome, "Net kâr") };
}

export interface AnnualSection { revenue: BarItem[]; netIncome: BarItem[]; cagr: Num }
export function annualSection(d: StockData): AnnualSection {
  const cur = currencyLabel(d);
  const rows = (src: GrowthPoint[], name: string, kind: ChangeKind): BarItem[] => {
    const pc = periodChanges({ labels: src.map((r) => r.date.slice(0, 4)), vals: src.map((r) => r.value), mode: "year", kind, money: (v) => full(v, cur) as string, dataYoy: src.map((r) => r.growth_pct) });
    return src.map((r, i) => ({
      label: r.date.slice(0, 4), v: r.value, ...yoySub(r.growth_pct), chg: pc.chg[i], lines: pc.lines[i], valueText: r.value !== null ? (full(r.value, cur) as string) : undefined,
      tip: `${name} ${r.date.slice(0, 4)}: ${r.value !== null ? full(r.value, cur) : "veri yok"}` + (r.growth_pct !== null ? ` · yıllık değişim ${spct(r.growth_pct)}` : ""),
    }));
  };
  return { revenue: rows(d.growth.annualRevenue, d.financial ? "Hasılat" : "Satışlar", "flow"), netIncome: rows(d.growth.annualNetIncome, "Net kâr", "profit"), cagr: d.growth.revenueCagr3y };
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
  /** n'e şirketin kendisi de dahil mi (şüpheli / izleme pazarı / bayat satır medyana girmez); bilinmiyorsa true */
  selfIn: boolean;
  /** Medyanın dayandığı, o sektördeki geçerli değerli şirket sayısı (şirket dahil); bilinmiyorsa null */
  n: Num;
  /** 0..1 aralığı: şirket ve medyan çubuğunun ortak ölçeğe göre konumu */
  barFrac: number;
  medFrac: number | null;
  /** Değer yıllık tabloya dayanıyorsa "Yıllık · 2025"; son 12 aylık medyanla karşılaştırılmaz */
  annual: string | null;
  /** Olağan dışı açıklaması; işaretli çarpan sektör medyanıyla karşılaştırılmaz */
  unusual: string | null;
}
export const MIN_SECTOR_N = 5;
/**
 * sectorMedian ve sectorN aynı hesaptan gelir (lib/programmatic `sectorSummary`): n, medyanın dayandığı şirket sayısıdır.
 * sectorN verilirse n < 5 iken karşılaştırma cümlesi kurulmaz. selfIn: şirketin kendisi o medyana giriyor mu.
 */
export function multiples(d: StockData, sectorMedian: Record<string, number> | null | undefined, sectorN?: Record<string, number> | null, selfIn = true): MultipleRow[] {
  const defs: [string, string, string][] = [["pe", "F/K", "fiyat ÷ net kâr"], ["pb", "PD/DD", "piyasa değeri ÷ özkaynak"]];
  if (!d.financial) {
    defs.push(["ev_ebitda", "FD/FAVÖK", "firma değeri ÷ FAVÖK"], ["ev_sales", "FD/Satış", "firma değeri ÷ satışlar"], ["p_sales", "F/Satış", "piyasa değeri ÷ satışlar"]);
  }
  const med = rec(sectorMedian);
  return defs.map(([key, name, formula]) => {
    const value = n(d.ratios[key]);
    const m = n(med[key]);
    const count = sectorN ? n(sectorN[key]) ?? 0 : null;
    const tag = key === "pb" ? null : ratioTag(d, key);
    const annual = value !== null && tag !== null && tag !== "TTM" ? tag : null;
    const unusual = value !== null ? unusualText(d, key) : null;
    const base = { annual, unusual, key, name, formula, value, median: m, n: count, selfIn, hasMedian: false, statement: null as string | null, barFrac: 0, medFrac: null as number | null };
    if (value === null) return { ...base, status: "nodata" as const };
    if (value <= 0) return { ...base, status: "negative" as const };
    const hasMedian = m !== null && m > 0 && annual === null && unusual === null;
    const mx = Math.max(value, hasMedian ? (m as number) : 0) * 1.18;
    let statement: string | null = null;
    if (hasMedian) {
      const diff = (value / (m as number) - 1) * 100;
      if (count !== null && count < MIN_SECTOR_N) statement = `sektörde karşılaştırma için yeterli şirket yok (n = ${count})`;
      else statement = Math.abs(diff) < 0.05 ? "sektör medyanıyla aynı düzeyde" : `sektör medyanının %${num(Math.abs(diff), 1, 1)} ${diff > 0 ? "üstünde" : "altında"}`;
    }
    return { ...base, status: "ok" as const, hasMedian, statement, barFrac: value / mx, medFrac: hasMedian ? (m as number) / mx : null };
  });
}

/**
 * Değerleme kartının altındaki not. Medyan, sektördeki geçerli şirketlerin TAMAMINDAN hesaplanır; şirketin kendisi de
 * geçerliyse içindedir (bot `sector_medians` ve web `sectorSummary` aynı hesabı yapar, şirketi dışarıda bırakmaz).
 * Şirket medyana girmiyorsa (veri tutarsızlığı bayrağı, izleme pazarı ya da bayat satır) not bunu söyler; satırdaki
 * "(n = …, şirket dahil)" ifadesiyle aynı bayraktan (`selfIn`) kurulur. `inUniverse`: şirketin evren dosyasında satırı var mı.
 */
export function valuationNote(sector: string, selfIn: boolean, inUniverse = true): string {
  let self = "medyana şirketin kendisi de dahildir";
  if (!selfIn) {
    // Şirket evren dosyasında hiç yoksa neden dışarıda kaldığı bilinmez: gerekçe uydurulmaz.
    self = inUniverse
      ? "bu şirket medyana dahil değildir: veri tutarsızlığı bayrağı taşıyan, izleme pazarındaki ve verisi bayat şirketler medyana girmez"
      : "bu şirket medyana dahil değildir";
  }
  return `Sektör: ${sector}. Medyan: universe.json sektör medyanları (${self}; n = medyanın dayandığı şirket sayısı). Çubuk = şirket, dikey çizgi ▾ = sektör medyanı. Bir çarpanın medyanı kaynakta yoksa yalnızca şirket değeri gösterilir. Yüksek/düşük değer bir yargı taşımaz.`;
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
  const sub = (key: string, ttm: string) => { const t = ratioTag(d, key); return t === null || t === "TTM" ? ttm : t; };
  const items: BarItem[] = [
    { label: "Kazanç verimi", v: ey, sub: sub("pe", "1 ÷ F/K"), tip: `hesaplanan: 100 ÷ F/K (${ratio(pe)}) = ${ey !== null ? pct(ey, 2) : "—"}`, formula: `hesaplanan: 100 ÷ F/K (${ratio(pe)})` },
  ];
  const omit: YieldsSection["fcfOmitted"] = d.financial ? "bank" : d.isHolding ? "holding" : null;
  if (!omit) items.push({ label: "SNA verimi", v: d.ratios.fcf_yield ?? null, sub: sub("fcf_yield", "SNA ÷ PD"), tip: "ratios.fcf_yield (serbest nakit akışı ÷ piyasa değeri)", formula: "serbest nakit akışı ÷ piyasa değeri (veride hazır)" });
  // Verim 0 görünürken TTM'de temettü ödemesi varsa 0 olgu değil, kaynakta verim satırı yok demektir.
  const dy = d.ratios.dividend_yield ?? null;
  const paid = d.ttm.dividends_paid ?? null;
  const dyMissingRow = dy === 0 && paid !== null && paid !== 0;
  items.push({ label: "Temettü verimi", v: dyMissingRow ? null : dy, sub: "son 12 ay", tip: dyMissingRow ? "ratios.dividend_yield: kaynakta bu hisse için verim satırı yok" : "ratios.dividend_yield" });
  let extra = "";
  const fy = d.ratios.fcf_yield ?? null;
  if (!omit && fy !== null && fy > 50) extra = " Not: SNA verimi olağan dışı yüksek; kaynak kalemleri (işletme nakit akışı, yatırım harcaması) ayrıca kontrol edilmeli.";
  if (omit === "bank") extra = ` Serbest nakit akışı ${isBank(d) ? "bankalar" : "finansal şirketler"} için uygulanmaz.`;
  if (dyMissingRow) extra += " Temettü verimi: kaynakta bu hisse için verim satırı yok" + (flowTag(d, "dividends_paid") === "TTM" ? " (son 12 ayda ödenen temettü var)" : "") + "; 0 olarak gösterilmedi.";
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
  const missing = [...new Set([...yearSeries, ...quarterSeries].filter((s) => !seriesHas(s)).map((s) => s.name))].sort((a, b) => a.localeCompare(b, "tr"));
  return { yearLabels: hist.map((h) => String(h.date).slice(0, 4)), quarterLabels: qs.map((q) => qlabel(String(q.date))), yearSeries, quarterSeries, missing };
}

// ------------------------------------------------------------------ 7. sermaye getirisi + DuPont
export interface CapitalReturns {
  bars: BarItem[];
  yearLabels: string[];
  roeRoaSeries: LineSeries[];
  dupont: null | { netMargin: number; assetTurnover: number; leverage: number; roe: number };
  /** dupont null ise nedeni */
  dupontReason: string | null;
  /** Çubukların ve DuPont'un esası ("TTM" | "Yıllık · 2025" | null) */
  tag: string | null;
  dupontTag: string | null;
}
export function capitalReturns(d: StockData): CapitalReturns {
  const R = d.ratios;
  const tag = flowTag(d, "net_income"), ni12 = tagged(tag, "net kâr");
  const bars: BarItem[] = [
    { label: "ROE", v: R.roe ?? null, tip: `ratios.roe (${ni12} ÷ özkaynak)`, formula: `${ni12} ÷ özkaynak (veride hazır)` },
    { label: "ROA", v: R.roa ?? null, tip: `ratios.roa (${ni12} ÷ aktif)`, formula: `${ni12} ÷ aktif (veride hazır)` },
  ];
  const roicTag = ratioTag(d, "roic");
  if (!d.financial) bars.push({ label: "ROIC", v: R.roic ?? null, tip: "ratios.roic", ...(R.roic != null && roicTag !== tag ? { sub: roicTag } : {}) });
  const hist = trimmedHistory(d);
  const series: LineSeries[] = ([
    { name: "ROE", vals: hist.map((h) => nv(h, "roe")), cls: "c1", shape: 0 },
    { name: "ROA", vals: hist.map((h) => nv(h, "roa")), cls: "c2", shape: 2 },
  ] as LineSeries[]).filter(seriesHas);
  const { net_income: ni, revenue: rev, total_assets: ta, equity: eq } = d.ttm;
  let dupont: CapitalReturns["dupont"] = null;
  let dupontReason: string | null = null;
  if (ni != null && rev != null && ta != null && eq != null && eq > 0 && ta > 0 && rev > 0 && !mixedPeriods(d, "net_income", "revenue")) {
    const netMargin = ni / rev, assetTurnover = rev / ta, leverage = ta / eq;
    dupont = { netMargin: netMargin * 100, assetTurnover, leverage, roe: netMargin * assetTurnover * leverage * 100 };
  }
  else if (eq != null && eq <= 0) dupontReason = "özkaynak ≤ 0; kaldıraç ve ROE anlamsız";
  else dupontReason = "net kâr, hasılat, aktif veya özkaynak eksik";
  return { bars, yearLabels: hist.map((h) => String(h.date).slice(0, 4)), roeRoaSeries: series, dupont, dupontReason, tag, dupontTag: flowTag(d, "net_income", "revenue") };
}

// ------------------------------------------------------------------ 8. borçluluk
export interface Tile { k: string; v: string; cap: string; tip: string }
export interface DebtSection {
  bank: boolean;
  tiles: Tile[];
  netDebtBars: BarItem[];
  /** Net borç/FAVÖK olağan dışıysa açıklaması */
  netDebtUnusual: string | null;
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
      netDebtUnusual: null,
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
  const icTag = ic !== null ? ratioTag(d, "interest_coverage") : null; // hisse geneli TTM iken oran mali yıldan gelebilir
  const icUnusual = unusualText(d, "interest_coverage");
  tiles.push(
    { k: icTag !== null && icTag !== stockTag(d) ? withTag("Faiz karşılama", icTag) : "Faiz karşılama", v: ic !== null ? `${ratio(ic)}×` : "veri yok", cap: icUnusual !== null ? icUnusual : ic !== null ? "FAVÖK/faiz yerine FVÖK ÷ faiz gideri" : "FVÖK veya faiz gideri yok", tip: "" },
    { k: "Borç / özkaynak", v: de !== null ? (ratio(de) as string) : "veri yok", cap: "toplam borç ÷ özkaynak", tip: "" },
    { k: "Cari oran", v: cr !== null ? (ratio(cr) as string) : "veri yok", cap: "dönen varlıklar ÷ kısa vadeli yükümlülük", tip: "" },
    { k: "Likidite oranı", v: qr !== null ? (ratio(qr) as string) : "veri yok", cap: "(dönen varlık − stok) ÷ kısa vadeli yük.", tip: "" },
  );
  const bar = (label: string, v: Num): BarItem => ({
    label, v, sub: (v ?? 0) < 0 ? "net nakit" : null,
    tip: `Net borç/FAVÖK ${label}: ${v !== null ? ratio(v) : "veri yok"}`,
  });
  const hy = trimmedHistory(d);
  const ndLabels = hy.map((h) => String(h.date).slice(0, 4)), ndVals = hy.map((h) => nv(h, "net_debt_ebitda"));
  const netDebtBars: BarItem[] = [...hy.map((h, i) => ({ ...bar(ndLabels[i], ndVals[i]), lines: [diffLine("Önceki yıla göre fark", ndLabels, ndVals, i, "×")] }))];
  // Yıllık esasta ayrı "TTM" sütunu çizilmez: o mali yıl zaten kendi sütununda.
  if (ratioTag(d, "net_debt_ebitda") === "TTM") netDebtBars.push({ ...bar("TTM", R.net_debt_ebitda ?? null), lines: [TTM_NOTE] });
  return { bank: false, tiles, netDebtBars, netDebtUnusual: unusualText(d, "net_debt_ebitda"), leverageSeries: [], quarterLabels };
}

// ------------------------------------------------------------------ 9. nakit kalitesi
export interface CashQuality {
  labels: string[];
  netIncome: BarItem[];
  cfo: BarItem[];
  fcf: BarItem[];
  chips: { label: string; value: string | null }[];
}
const TTM_NOTE = "TTM: son 12 ay; mali yıllarla farklı dönem olduğundan değişim hesaplanmadı";
export function cashQuality(d: StockData): CashQuality {
  const cur = currencyLabel(d);
  const per = d.annual.slice(-4).map((a) => {
    const cfo = nv(a, "cfo"), capex = nv(a, "capex");
    return { y: String(a.date).slice(0, 4), ni: nv(a, "net_income"), cfo, fcf: cfo !== null && capex !== null ? cfo - Math.abs(capex) : null };
  });
  // "TTM" sütununa yalnızca gerçekten son 12 aya dayanan kalem girer; yıllık kalem zaten kendi yılının sütununda.
  const isTtm = { ni: flowTag(d, "net_income") === "TTM", cfo: flowTag(d, "cfo") === "TTM", fcf: ratioTag(d, "fcf") === "TTM" };
  if (isTtm.ni || isTtm.cfo || isTtm.fcf) {
    per.push({ y: "TTM", ni: isTtm.ni ? d.ttm.net_income ?? null : null, cfo: isTtm.cfo ? d.ttm.cfo ?? null : null, fcf: isTtm.fcf ? d.ratios.fcf ?? null : null });
  }
  const mk = (name: string, pick: (p: (typeof per)[number]) => Num, tipf?: (p: (typeof per)[number]) => string, kind: ChangeKind = "flow"): BarItem[] => {
    const pc = periodChanges({ labels: per.map((p) => p.y), vals: per.map(pick), mode: "year", kind, money: (v) => full(v, cur) as string });
    return per.map((p, i) => ({
      label: p.y, v: pick(p), valueText: pick(p) !== null ? (full(pick(p), cur) as string) : undefined,
      lines: p.y === "TTM" ? [TTM_NOTE] : pc.lines[i], formula: tipf && pick(p) !== null ? tipf(p) : undefined,
      tip: tipf ? tipf(p) : `${name} ${p.y}: ${pick(p) !== null ? full(pick(p), cur) : "veri yok"}`,
    }));
  };
  const chips = per.map((p) => ({
    label: p.y,
    value: p.ni !== null && p.cfo !== null && p.ni > 0 ? `${ratio(p.cfo / p.ni)}×` : null,
  }));
  return {
    labels: per.map((p) => p.y),
    netIncome: mk("Net kâr", (p) => p.ni, undefined, "profit"),
    cfo: mk("İşletme nakit akışı", (p) => p.cfo),
    fcf: mk("SNA", (p) => p.fcf, (p) => `${p.y !== "TTM" ? "hesaplanan: işletme nakit akışı − |yatırım harcaması|" : "ratios.fcf (işletme nakit akışı − yatırım harcaması)"} · ${p.y}: ${p.fcf !== null ? full(p.fcf, cur) : "veri yok"}`),
    chips,
  };
}

// ------------------------------------------------------------------ 10. işletme sermayesi
export interface WorkingCapitalRow { code: string; name: string; days: Num; cls: "c1" | "c2" | "c3"; formula: string; frac: number }
export interface WorkingCapital { rows: WorkingCapitalRow[]; cycle: Num; /** Döngünün esası satırlarınkinden farklıysa "Yıllık · 2025" */ cycleTag: string | null; missingCount: number; tag: string | null }
export function workingCapital(d: StockData): WorkingCapital {
  const R = d.ratios;
  const defs: [string, string, Num, "c1" | "c2" | "c3", string][] = [
    ["DSO", "Alacak tahsil süresi", R.dso_days ?? null, "c1", "alacaklar ÷ satışlar × 365"],
    ["DIO", "Stokta kalma süresi", R.dio_days ?? null, "c3", "stok ÷ satılan malın maliyeti × 365"],
    ["DPO", "Borç ödeme süresi", R.dpo_days ?? null, "c2", "ticari borçlar ÷ satılan malın maliyeti × 365"],
  ];
  const cycle = R.cash_cycle_days ?? null;
  const tag = ratioTag(d, "dso_days");
  const keyOf: Record<string, string> = { DSO: "dso_days", DIO: "dio_days", DPO: "dpo_days" };
  const nameOf = (code: string, name: string) => { const t = ratioTag(d, keyOf[code]); return t !== tag && t !== null ? `${name} · ${t}` : name; };
  const mx = Math.max(...defs.map((x) => x[2]).filter((v): v is number => v !== null), cycle ?? 0, 1) * 1.12;
  return {
    rows: defs.map(([code, name, days, cls, formula]) => ({ code, name: nameOf(code, name), days, cls, formula, frac: days !== null ? days / mx : 0 })),
    cycle,
    cycleTag: cycle !== null && ratioTag(d, "cash_cycle_days") !== tag ? ratioTag(d, "cash_cycle_days") : null,
    missingCount: defs.filter((x) => x[2] === null).length,
    tag,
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
  payoutTag: string | null;
  payoutUnusual: string | null;
  latest: DividendItem | null;
  noDividend: DividendItem | null;
}
export function dividends(d: StockData, doc: DividendDoc | null | undefined): DividendSection {
  const cur = currencyLabel(d);
  const mine = (doc?.items ?? []).filter((i) => i.ticker === d.ticker).sort((a, b) => (a.publishedAt < b.publishedAt ? -1 : a.publishedAt > b.publishedAt ? 1 : 0));
  const nd = (doc?.noDividend ?? []).filter((i) => i.ticker === d.ticker).sort((a, b) => (a.publishedAt < b.publishedAt ? -1 : 1));
  const hasKap = mine.length > 0 || nd.length > 0;
  const ann = d.annual.slice(-5);
  const absDiv = ann.map((a) => { const v = nv(a, "dividends_paid"); return v !== null ? Math.abs(v) : null; });
  const dpc = periodChanges({ labels: ann.map((a) => String(a.date).slice(0, 4)), vals: absDiv, mode: "year", kind: "flow", money: (v) => full(v, cur) as string });
  const items: BarItem[] = ann.map((a, i) => {
    const abs = absDiv[i];
    return { label: String(a.date).slice(0, 4), v: abs, lines: dpc.lines[i], valueText: abs !== null ? (full(abs, cur) as string) : undefined, tip: `Ödenen temettü ${String(a.date).slice(0, 4)} (nakit akış tablosu): ${abs !== null ? full(abs, cur) : "veri yok"}` };
  });
  // Oran ve dönemi botta hesaplanır (`payout_ratio`); alanı olmayan eski dosyada TTM kalemlerinden, dönemler aynıysa.
  const published = "payout_ratio" in d.ratios;
  const dpd = d.ttm.dividends_paid ?? null, ni = d.ttm.net_income ?? null, mixed = mixedPeriods(d, "dividends_paid", "net_income");
  return {
    hasKap,
    bars: hasKap && hasValues(items) ? items : null,
    payoutTag: published ? ratioTag(d, "payout_ratio") : mixed ? stockTag(d) : flowTag(d, "dividends_paid", "net_income"),
    payoutUnusual: unusualText(d, "payout_ratio"),
    payoutRatio: published ? d.ratios.payout_ratio : dpd !== null && ni !== null && ni > 0 && !mixed ? (Math.abs(dpd) / ni) * 100 : null,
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
export interface CheckItem { title: string; ok: boolean | null; label: "sağlandı" | "sağlanmadı" | "uygulanamaz" | "veri yok"; detail: string; note?: string }
export interface Checklist { items: CheckItem[]; measured: number; passed: number; unmeasured: number; fyYear: string }
export const SHARES_NOTE = "bedelsiz sermaye artırımı da pay sayısını artırır; bu tek başına sulanma anlamına gelmez";
export function checklist(d: StockData): Checklist {
  const R = d.ratios, T = d.ttm, cur = currencyLabel(d);
  const fy = d.annual[d.annual.length - 1];
  const fyY = fy ? String(fy.date).slice(0, 4) : "son yıl";
  // Karşılaştırma yalnızca SON mali yıl satırıyla yapılır; o yılın değeri yoksa eski bir yıla düşülmez (etiket ile değer hep aynı yıl).
  const fyHist = fy ? d.history.find((h) => h.date === fy.date) : undefined;
  const items: CheckItem[] = [];
  const tl = (v: number) => `${money(v)} ${cur}`;
  const chk = (title: string, a: Num, b: Num, la: string, lb: string, fmt: (v: number) => string, rule: (a: number, b: number) => boolean, na: string | false = false, note?: string) => {
    if (na) return items.push({ title, ok: null, label: "uygulanamaz", detail: na });
    if (a === null || b === null) return items.push({ title, ok: null, label: "veri yok", detail: "ölçülemedi — gerekli değerlerden biri kaynakta yok", note });
    const ok = rule(a, b);
    items.push({ title, ok, label: ok ? "sağlandı" : "sağlanmadı", detail: `${la}: ${fmt(a)}  ·  ${lb}: ${fmt(b)}`, note });
  };
  const bank = d.financial;
  const noun = financeNoun(d);
  const bankNa: string | false = bank ? `${noun} için uygulanmaz` : false;
  const cfNa: string | false = bank ? `${noun} için uygulanmaz` : d.isHolding ? HOLDING_CASH_NOTE : false;
  const fyN = (k: string) => nv(fy, k);
  const niTag = flowTag(d, "net_income"), cfoTag = flowTag(d, "cfo");
  // Son mali yılla karşılaştırma yalnızca gerçek TTM değerle anlamlı: yıllık esasta aynı yıl kendisiyle karşılaştırılırdı.
  const ttmOnly = (tag: string | null, v: Num): Num => (tag === "TTM" ? v : null);
  // Bilanço kalemleri: yıllık esaslı hissede "TTM" yazılmaz, bilanço dönemi yazılır.
  const now = stockTag(d) === "TTM" ? "TTM" : qlabel(d.asOf);
  chk("Net kâr pozitif", T.net_income ?? null, 0, tagged(niTag, "net kâr"), "eşik", tl, (a) => a > 0);
  chk("İşletme nakit akışı pozitif", T.cfo ?? null, 0, tagged(cfoTag, "işletme nakit akışı"), "eşik", tl, (a) => a > 0, cfNa);
  chk("İşletme nakit akışı > net kâr", mixedPeriods(d, "cfo", "net_income") ? null : T.cfo ?? null, T.net_income ?? null, "işletme nak. akışı", "net kâr", tl, (a, b) => a > b, cfNa);
  chk("ROA yükseliyor", ttmOnly(ratioTag(d, "roa"), R.roa ?? null), nv(fyHist, "roa"), "TTM ROA", `${fyY} ROA`, (v) => pct(v, 2) as string, (a, b) => a > b);
  const taT = T.total_assets ?? null, taP = fyN("total_assets");
  const levT = T.total_debt != null && taT ? T.total_debt / taT : null;
  const levP = fyN("total_debt") !== null && taP ? (fyN("total_debt") as number) / taP : null;
  chk("Kaldıraç düşüyor (toplam borç ÷ aktif)", levT, levP, now, fyY, (v) => pct(v * 100, 2) as string, (a, b) => a < b);
  chk("Cari oran yükseliyor", R.current_ratio ?? null, nv(fyHist, "current_ratio"), now, fyY, (v) => ratio(v) as string, (a, b) => a > b, bankNa);
  chk("Pay sayısı artmadı", T.shares ?? null, fyN("shares"), `${now} pay`, `${fyY} pay`, (v) => num(v, 0) as string, (a, b) => a <= b, false, SHARES_NOTE);
  chk("Brüt marj yükseliyor", ttmOnly(ratioTag(d, "gross_margin"), R.gross_margin ?? null), nv(fyHist, "gross_margin"), "TTM", fyY, (v) => pct(v, 2) as string, (a, b) => a > b, bankNa);
  const atT = ttmOnly(flowTag(d, "revenue"), T.revenue != null && taT ? T.revenue / taT : null);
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

/** fy: o haftanın değerinde kullanılan mali yıl raporunun yılı */
export interface BandPoint { date: string; value: number; fy: number }
export interface BandStats { min: number; median: number; max: number; current: number; currentDate: string; diffPct: number; years: number; weeks: number }
export interface BandSeries {
  name: "PD/DD" | "F/K";
  points: BandPoint[];
  stats: BandStats;
  sentence: string;
  /** Başlıktaki/Değerleme kartındaki güncel (TTM) değer, kendi etiketiyle; yoksa null */
  ttmLabel: string | null;
  formula: string;
  /** TMS 29 penceresi dışında bırakılan (FY2023 öncesi rapora dayanan) hafta sayısı */
  excludedWeeks: number;
}
export interface HiddenBand { name: "PD/DD" | "F/K"; reason: string }
export type HistoricalBand =
  | { status: "ok"; shares: number; sharesSource: "ttm" | "annual"; series: BandSeries[]; hidden: HiddenBand[]; note: string }
  | { status: "veri yok"; reason: string };

/** Ardışık iki hafta arası bu günden büyükse çizgi kırılır (boşluk interpolasyonla doldurulmaz). */
export const BAND_GAP_DAYS = 14;
/** Noktaları, aralarında BAND_GAP_DAYS'den büyük boşluk olan yerlerden bölerek segmentlere ayırır. */
export function splitSegments<T extends { date: string }>(pts: T[], gapDays = BAND_GAP_DAYS): T[][] {
  const out: T[][] = [];
  for (const p of pts) {
    const cur = out[out.length - 1];
    if (cur && (Date.parse(p.date) - Date.parse(cur[cur.length - 1].date)) / 86400000 <= gapDays) cur.push(p);
    else out.push([p]);
  }
  return out;
}

/** bot/esham/ratios.py MIN_NET_INCOME_TO_EQUITY ile AYNI olmalı (test denetler): yıllık F/K bandının paydası bu paydan küçükse cümlede karşılaştırma kurulmaz. */
export const MIN_NET_INCOME_TO_EQUITY = 0.01;

/** TMS 29 (enflasyon muhasebesi) FY2023 raporlarıyla başladı: öncesi ve sonrası düzeyler karşılaştırılamaz. */
export const TMS_FROM_YEAR = 2023;

const median = (xs: number[]) => {
  const s = [...xs].sort((a, b) => a - b);
  const m = s.length >> 1;
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
};

export function bandStats(points: { date: string; value: number }[]): BandStats {
  const vals = points.map((p) => p.value);
  const last = points[points.length - 1];
  const med = median(vals);
  const days = (Date.parse(last.date) - Date.parse(points[0].date)) / 86400000;
  return { min: Math.min(...vals), median: med, max: Math.max(...vals), current: last.value, currentDate: last.date, diffPct: (last.value / med - 1) * 100, years: days / 365.25, weeks: points.length };
}

function bandSentence(name: string, s: BandStats): string {
  const yrs = num(s.years, 1, 1);
  const span = `son ${yrs} yılın (${s.weeks} hafta)`;
  if (Math.abs(s.diffPct) < 0.05) return `Son yıllık tabloya göre bugünkü ${name} değeri (${ratio(s.current)}), ${span} medyanıyla aynı düzeyde.`;
  return `Son yıllık tabloya göre bugünkü ${name} değeri (${ratio(s.current)}), ${span} medyanının (${ratio(s.median)}) %${num(Math.abs(s.diffPct), 1, 1)} ${s.diffPct > 0 ? "üstünde" : "altında"}.`;
}

export function historicalBand(d: StockData, prices: Price[] | null | undefined, lagDays = REPORT_LAG_DAYS, tmsFromYear = TMS_FROM_YEAR): HistoricalBand {
  const no = (reason: string): HistoricalBand => ({ status: "veri yok", reason });
  const px = prices ?? [];
  if (d.currency !== "TRY") return no(`şirket tutarları ${d.currency} olarak raporlanıyor; geçmiş kur verisi olmadığından TL fiyatla oranlanamadı`);
  if (px.length < BAND_MIN_WEEKS) return no(`haftalık fiyat geçmişi ${BAND_MIN_WEEKS} haftadan kısa`);
  const years: FiscalYear[] = d.annual.filter((a) => isoOk(a.date)).map((a) => ({ date: String(a.date), equity: nv(a, "equity"), netIncome: nv(a, "net_income") }));
  if (years.filter((y) => y.equity !== null).length < 2) return no("özkaynağı bilinen mali yıl sayısı 2'den az");
  const ttmShares = (d.ttm.shares ?? 0) > 0 ? (d.ttm.shares as number) : null;
  const shares = ttmShares ?? [...d.annual].reverse().map((a) => nv(a, "shares")).find((v): v is number => v !== null && v > 0) ?? null;
  if (shares === null) return no("pay adedi kaynakta yok");
  const lastWeek = px[px.length - 1][0];
  const pbAll: BandPoint[] = [], peAll: BandPoint[] = [];
  for (const [date, price] of px) {
    const eq = fiscalYearAsOf(years, date, lagDays, (y) => y.equity !== null && y.equity > 0);
    if (eq) pbAll.push({ date, value: (price * shares) / (eq.equity as number), fy: Number(eq.date.slice(0, 4)) });
    const ni = fiscalYearAsOf(years, date, lagDays); // F/K: son kamuya açık TAM YIL; kârı ≤ 0 ise o hafta atlanır
    if (ni && ni.netIncome !== null && ni.netIncome > 0) peAll.push({ date, value: (price * shares) / ni.netIncome, fy: Number(ni.date.slice(0, 4)) });
  }
  const series: BandSeries[] = [];
  const hidden: HiddenBand[] = [];
  const fy = fiscalYearAsOf(years, lastWeek, lagDays);
  const tinyProfit = fy !== null && fy.netIncome !== null && fy.netIncome > 0 && fy.equity !== null && fy.equity > 0 && fy.netIncome < MIN_NET_INCOME_TO_EQUITY * fy.equity;
  const build = (name: "PD/DD" | "F/K", all: BandPoint[], formula: string, staleReason: string, ttm: Num, tag: string | null) => {
    if (all.length && all[all.length - 1].date !== lastWeek) return void hidden.push({ name, reason: staleReason });
    // TMS 29 penceresi: FY2023 ve sonrası rapora dayanan haftalar; öncesi de kullanılıyorsa o haftalar çıkarılır.
    const post = all.filter((p) => p.fy >= tmsFromYear);
    const win = post.length && post.length < all.length ? post : all;
    if (win.length < BAND_MIN_POINTS) return void hidden.push({ name, reason: "oranı hesaplanabilen hafta sayısı yetersiz" });
    const stats = bandStats(win);
    series.push({
      name, points: win, stats, formula, excludedWeeks: all.length - win.length,
      sentence: name === "F/K" && tinyProfit
        ? `Son yıllık tabloya göre bugünkü F/K değeri (${ratio(stats.current)}) olağan dışı. Payda çok küçük: ${fy.date.slice(0, 4)} net kârı ${money(fy.netIncome)} TL. Geçmiş medyanıyla karşılaştırılmadı.`
        : bandSentence(name, stats),
      ttmLabel: ttm !== null && ttm > 0 ? `Güncel çarpan (${tag ? `${tag}, ` : ""}Değerleme kartındaki): ${ratio(ttm)}${name === "F/K" && d.unusual.pe ? " (olağan dışı)" : ""}` : null,
    });
  };
  const eqNow = d.ttm.equity ?? null;
  if (eqNow !== null && eqNow <= 0) hidden.push({ name: "PD/DD", reason: "güncel özkaynak ≤ 0 olduğu için PD/DD hesaplanmıyor" });
  else build("PD/DD", pbAll, "hafta sonu fiyatı × pay adedi ÷ o tarihte kamuya açık son mali yıl sonu özkaynağı", "son yıllık özkaynak ≤ 0 olduğu için PD/DD hesaplanmıyor", d.ratios.pb ?? null, stockTag(d) === "TTM" ? "TTM" : null);
  build("F/K", peAll, "hafta sonu fiyatı × pay adedi ÷ o tarihte kamuya açık son tam yıl net kârı (kâr ≤ 0 ise hafta atlanır)", "son yıllık net kâr ≤ 0 olduğu için F/K hesaplanmıyor", d.ratios.pe ?? null, ratioTag(d, "pe"));
  if (!series.length) return no(hidden.length ? hidden.map((h) => `${h.name}: ${h.reason}`).join("; ") : "oranı hesaplanabilen hafta sayısı yetersiz");
  const excluded = Math.max(...series.map((x) => x.excludedWeeks));
  return {
    status: "ok", shares, sharesSource: ttmShares !== null ? "ttm" : "annual", series, hidden,
    note: `TMS 29 uyarısı: seri, enflasyon muhasebesine göre yeniden ifade edilmiş yıllık rapor önceki rakamların yerine geçtiğinde basamaklı değişir (ör. OYAKC PD/DD Mart 2024'te 4,21 → 1,97); bu tarihten önceki ve sonraki düzeyler karşılaştırılamaz. ` +
      (excluded > 0 ? `Bu yüzden en düşük / medyan / en yüksek ve çizgi, FY${tmsFromYear} veya sonrası raporu kullanan ilk haftadan başlar (önceki ${excluded} hafta dışarıda). ` : `Pencere, FY${tmsFromYear} öncesi rapora dayanan hafta içermez. `) +
      `Varsayım: mali yıl raporu dönem sonundan ${lagDays} gün sonra kamuya açık sayılır; bir haftanın değeri yalnızca o tarihte açık olan rapora dayanır (ileriye bakış yok). Pay adedi: ${num(shares, 0)} — ${BAND_SHARES_NOTE}. Fiyatlar bedelsiz düzeltmelidir; bu yüzden güncel pay adedi bedelsiz artırımlarda tutarlıdır. Bandın "bugünkü" değeri son yıllık tabloyla hesaplanır; Değerleme kartındaki güncel çarpan son çeyrek özkaynağı / ${tagged(ratioTag(d, "pe"), "kâr")} kullandığından farklı olabilir.`,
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
