/**
 * Fon sayfası aylık serileri (saf TypeScript; dosya okuma `funds-data.ts`'te). Kaynak: bot `jobs/fund_series.py` →
 * funds-series.json (TEFAS toplu büyüklük çağrısı, ay sonları + son nokta).
 *
 * Kural: eksik değer eksik kalır (null); enterpolasyon, doldurma ve uydurma yoktur. Saatten bağımsızdır: "şimdi"
 * her zaman serinin kendi son noktasıdır. Dosya içi göreli değer import'u yok (testler bu dosyayı doğrudan Node ile yükler).
 */

export type Num = number | null;

export interface FundSeriesDoc {
  updated_at?: string;
  source?: string;
  dates: string[];
  funds: Record<string, { aum?: Num[]; shares?: Num[]; flow?: Num[]; investors_hist?: [string, number][] }>;
}

export interface FundSeries {
  dates: string[];
  aum: Num[];
  shares: Num[];
  /** Tahmini net para girişi (TL) — fiyat bilinmiyorsa null */
  flow: Num[];
  investors_hist: [string, number][];
}

const MONTHS = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"];
const MONTHS_LONG = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"];
const ISO = /^\d{4}-\d{2}-\d{2}$/;
const MINUS = "−";

const finite = (v: unknown): Num => (typeof v === "number" && Number.isFinite(v) ? v : null);
const col = (v: unknown, n: number): Num[] => Array.from({ length: n }, (_, i) => (Array.isArray(v) ? finite(v[i]) : null));
const ms = (iso: string) => Date.UTC(+iso.slice(0, 4), +iso.slice(5, 7) - 1, +iso.slice(8, 10));
export const daysBetween = (a: string, b: string): number => Math.round((ms(b) - ms(a)) / 86400000);

/** Belgeden bir fonun serisi; tarih ekseni geçersizse ya da fon yoksa null. Dizi uzunlukları tarihlere hizalanır. */
export function seriesFor(doc: FundSeriesDoc | null | undefined, code: string): FundSeries | null {
  if (!doc || !Array.isArray(doc.dates) || !doc.dates.length || !doc.dates.every((d) => typeof d === "string" && ISO.test(d))) return null;
  const f = doc.funds?.[code];
  if (!f) return null;
  const n = doc.dates.length;
  const hist = (Array.isArray(f.investors_hist) ? f.investors_hist : []).filter(
    (h): h is [string, number] => Array.isArray(h) && typeof h[0] === "string" && ISO.test(h[0]) && typeof h[1] === "number" && Number.isFinite(h[1]),
  );
  return { dates: doc.dates, aum: col(f.aum, n), shares: col(f.shares, n), flow: col(f.flow, n), investors_hist: hist };
}

export const hasValues = (v: Num[]): boolean => v.some((x) => x !== null);

const isMonthEnd = (iso: string): boolean => new Date(ms(iso) + 86400000).getUTCDate() === 1;

/** "Ara 25" (ay sonu) · "11 Ara" (ay içi son nokta) */
export function pointLabel(iso: string): string {
  const m = MONTHS[+iso.slice(5, 7) - 1];
  return isMonthEnd(iso) ? `${m} ${iso.slice(2, 4)}` : `${+iso.slice(8, 10)} ${m}`;
}
/** "11 Ara" */
export const dayLabel = (iso: string): string => `${+iso.slice(8, 10)} ${MONTHS[+iso.slice(5, 7) - 1]}`;
/** "31 Aralık 2025" */
export const longDate = (iso: string): string => `${+iso.slice(8, 10)} ${MONTHS_LONG[+iso.slice(5, 7) - 1]} ${iso.slice(0, 4)}`;

// ---------------------------------------------------------------- tutar biçimi
const nf = (v: number, d: number) =>
  new Intl.NumberFormat("tr-TR", { minimumFractionDigits: d, maximumFractionDigits: d }).format(Math.abs(v));
export interface Unit { div: number; label: string }
/** Seri için tek birim: en büyük mutlak değere göre Mr ₺ / Mn ₺ / ₺ (eksendeki sayılar aynı birimde kalır). */
export function unitFor(vals: Num[]): Unit {
  const mx = Math.max(0, ...vals.filter((v): v is number => v !== null).map(Math.abs));
  if (mx >= 1e9) return { div: 1e9, label: "Mr ₺" };
  if (mx >= 1e6) return { div: 1e6, label: "Mn ₺" };
  return { div: 1, label: "₺" };
}
/** "202,6 Mr ₺" · işaretli: "+3,4 Mr ₺" / "−5,6 Mr ₺" */
export function fmtAmount(v: number, u: Unit, signed = false): string {
  const d = u.div === 1 ? 0 : Math.abs(v / u.div) >= 100 ? 1 : 2;
  const s = nf(v / u.div, d);
  return `${v < 0 ? MINUS : signed && v > 0 ? "+" : ""}${s} ${u.label}`;
}
export function fmtExactTl(v: number, signed = false): string {
  return `${v < 0 ? MINUS : signed && v > 0 ? "+" : ""}${new Intl.NumberFormat("tr-TR", { maximumFractionDigits: 0 }).format(Math.abs(v))} ₺`;
}
export const fmtPctSigned = (p: number): string => `${p >= 0 ? "▲ +" : "▼ " + MINUS}%${nf(p, 1)}`;

// ---------------------------------------------------------------- fon büyüklüğü
export interface Move { label: string; basis: string; pct: Num; why: string | null }
export interface AumView {
  labels: string[];
  vals: Num[];
  unit: Unit;
  current: { value: number; date: string } | null;
  moves: Move[];
  /** Her nokta için bir önceki noktaya göre yüzde değişim (ipucu satırı); ilk nokta/eksik → null */
  step: Num[];
}

function pct(cur: Num, prev: Num): Num {
  return cur === null || prev === null || prev <= 0 ? null : (cur / prev - 1) * 100;
}

/** Son noktaya göre, ``daysBack`` gün öncesine en yakın (± ``tol`` gün) saklı nokta ile değişim; yoksa gerekçeli boş. */
export function moveVs(dates: string[], vals: Num[], daysBack: number, tol: number, label: string): Move {
  const last = (() => {
    for (let i = dates.length - 1; i >= 0; i--) if (vals[i] !== null) return i;
    return -1;
  })();
  if (last < 0) return { label, basis: "", pct: null, why: "veri yok" };
  const want = -daysBack;
  let best = -1;
  let bestGap = Infinity;
  for (let i = 0; i < last; i++) {
    if (vals[i] === null) continue;
    const gap = Math.abs(daysBetween(dates[last], dates[i]) - want);
    if (gap <= tol && gap < bestGap) { best = i; bestGap = gap; }
  }
  if (best < 0) return { label, basis: "", pct: null, why: "karşılaştırılacak nokta yok" };
  const p = pct(vals[last], vals[best]);
  return { label, basis: `${longDate(dates[best])} ile`, pct: p, why: p === null ? "önceki değer ≤ 0" : null };
}

export function aumView(s: FundSeries): AumView | null {
  if (!hasValues(s.aum)) return null;
  const last = s.aum.reduce<number>((a, v, i) => (v !== null ? i : a), -1);
  return {
    labels: s.dates.map(pointLabel),
    vals: s.aum,
    unit: unitFor(s.aum),
    current: { value: s.aum[last] as number, date: s.dates[last] },
    moves: [
      moveVs(s.dates, s.aum, 30, 16, "1 ay"),
      moveVs(s.dates, s.aum, 365, 35, "1 yıl"),
    ],
    step: s.aum.map((v, i) => (i === 0 ? null : pct(v, s.aum[i - 1]))),
  };
}

// ---------------------------------------------------------------- tahmini net para girişi / çıkışı
export interface FlowItem { date: string; label: string; v: Num; partial: boolean; sharesFrom: Num; sharesTo: Num }

/** İlk nokta (önceki nokta yok) hariç her nokta bir aydır; tümü null ise bölüm gösterilmez (boş liste). */
export function flowItems(s: FundSeries): FlowItem[] {
  if (!hasValues(s.flow)) return [];
  return s.dates.flatMap((d, i) =>
    i === 0 ? [] : [{
      date: d,
      label: pointLabel(d),
      v: s.flow[i],
      partial: !isMonthEnd(d),
      sharesFrom: s.shares[i - 1],
      sharesTo: s.shares[i],
    }],
  );
}

// ---------------------------------------------------------------- yatırımcı sayısı
export const MIN_INVESTOR_POINTS = 5;
export const MAX_INVESTOR_CHART_POINTS = 12;

/** En çok ``n`` nokta; eskiden yeniye, ilk ve son korunur, aralar eşit aralıkla seçilir (gerçek noktalar, ara değer yok). */
export function pickEvenly<T>(arr: T[], n: number): T[] {
  if (arr.length <= n) return arr;
  return Array.from({ length: n }, (_, k) => arr[Math.round((k * (arr.length - 1)) / (n - 1))]);
}

export interface InvestorView {
  current: { n: number; date: string } | null;
  /** Grafik için (≥ MIN_INVESTOR_POINTS nokta varsa) etiket + değer; yoksa null → "Geçmiş veri birikiyor" */
  chart: { labels: string[]; vals: number[] } | null;
  points: number;
}

export function investorView(s: FundSeries | null, currentFromDetail: number | null | undefined): InvestorView {
  const h = s?.investors_hist ?? [];
  const sorted = [...h].sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0));
  const lastPoint = sorted.length ? sorted[sorted.length - 1] : null;
  const current = typeof currentFromDetail === "number"
    ? { n: currentFromDetail, date: lastPoint && lastPoint[1] === currentFromDetail ? lastPoint[0] : "" }
    : lastPoint ? { n: lastPoint[1], date: lastPoint[0] } : null;
  if (sorted.length < MIN_INVESTOR_POINTS) return { current, chart: null, points: sorted.length };
  const pick = pickEvenly(sorted, MAX_INVESTOR_CHART_POINTS);
  return { current, chart: { labels: pick.map(([d]) => dayLabel(d)), vals: pick.map(([, n]) => n) }, points: sorted.length };
}
