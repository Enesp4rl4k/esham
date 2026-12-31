/**
 * TEFAS fon verisi: tipler + saf yardımcılar (kategori grupları, sıralamalar, metin üretimi). İstemci bileşenleri de
 * kullanır, bu yüzden `fs` içermez; dosya okuyucular `funds-data.ts` içindedir.
 * Bot: `python -m esham.main funds` → public/data/universe-funds.json ve public/data/funds/<KOD>.json.
 */

export interface FundRow {
  /** Satırın kendi veri zamanı; bot son turda alamadıysa `stale: true` */
  updated_at?: string;
  stale?: boolean;
  /** YAT = menkul kıymet yatırım fonu, BYF = borsa yatırım fonu (emeklilik fonları kapsam dışı). */
  fund_type?: "YAT" | "BYF";
  /** Yalnızca `true` ise `/fon/<KOD>` sayfası ve `funds/<KOD>.json` vardır; liste düzeyi satırlarda fiyat/oynaklık gibi alanlar null'dır. */
  /** TEFAS'ın verdiği değer: false = TEFAS üzerinden alınıp satılamıyor; null/yok = TEFAS değer vermedi (BYF). Tahmin edilmez. */
  tefas_open?: boolean | null;
  detail?: boolean;
  detail_at?: string | null;
  code: string;
  name: string;
  category: string;
  risk: number | null;
  price: number | null;
  daily: number | null;
  aum: number | null;
  investors: number | null;
  fee: number | null;
  as_of: string | null;
  r1m: number | null;
  r3m: number | null;
  r6m: number | null;
  ytd: number | null;
  r1y: number | null;
  r3y: number | null;
  r5y: number | null;
  real_1y: number | null;
  vol: number | null;
  mdd: number | null;
  sharpe: number | null;
  rank: number | null;
  rank_of: number | null;
}

export interface FundUniverse {
  updated_at: string;
  source: string;
  count: number;
  count_by_type?: Record<string, number>;
  detail_count?: number;
  detail_top_n?: number;
  category_median_1y: Record<string, number>;
  funds: FundRow[];
}

export interface FundDetail {
  code: string;
  name: string;
  category: string;
  risk: number | null;
  updated_at: string;
  as_of: string | null;
  price: number | null;
  daily: number | null;
  aum: number | null;
  units: number | null;
  investors: number | null;
  market_share: number | null;
  fee: number | null;
  returns: Record<"1m" | "3m" | "6m" | "ytd" | "1y" | "3y" | "5y", number | null>;
  real_1y: number | null;
  usd_1y: number | null;
  metrics: { volatility: number | null; max_drawdown: number | null; sharpe: number | null };
  category_rank: { rank: number; of: number; by: string } | null;
  /** TEFAS'ın kendi kategori sırası (dayanak dönemi API'de belirtilmez); eski dosyalarda ve alınamazsa yok */
  tefas_category_rank?: { rank: number; of: number } | null;
  category_median_1y: number | null;
  benchmarks: Record<string, number>;
  allocation: { type: string; pct: number }[] | null;
  prices: [string, number][];
  source: string;
}

// Not: sade Node test koşucusu uzantısız göreli import çözemediği için küçük yardımcılar burada tekrarlanır.
const fold = (s: string) =>
  s.replace(/İ/g, "i").replace(/I/g, "i").toLowerCase().replace(/ı/g, "i").normalize("NFD").replace(/[̀-ͯ]/g, "");
export const fundSlug = (s: string) => fold(s).replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");

export const MIN_CATEGORY_FUNDS = 3;

/** Ayrıntı sayfası (ve veri dosyası) yalnızca `detail: true` satırlarda vardır. */
export const hasDetail = (f: Pick<FundRow, "detail">): boolean => f.detail === true;
export const detailRows = (funds: FundRow[]): FundRow[] => funds.filter(hasDetail);
export const NO_DETAIL_HINT = "ayrıntı sayfası yok";

/** TEFAS'ta işlem görmeyen (kapalı) fon: listede kalır, "en iyi/sıralama" listelerine ve kategori medyanına girmez. */
export const isTefasClosed = (f: Pick<FundRow, "tefas_open">): boolean => f.tefas_open === false;
export const TEFAS_CLOSED_LABEL = "TEFAS'ta işlem görmüyor";
export const TEFAS_CLOSED_NOTICE = "Bu fon TEFAS üzerinden alınıp satılamıyor; yalnızca kurucusu/dağıtıcısı aracılığıyla işlem görür.";
export const BYF_NOTICE = "Borsa yatırım fonu: Borsa İstanbul'da hisse gibi alınıp satılır.";

export type TefasFilter = "" | "acik" | "kapali";
/** "acik" = TEFAS'ta işlem gören (true), "kapali" = işlem görmeyen (false); değeri olmayan (null) yalnız "Tümü"nde. */
export function filterByTefas<T extends Pick<FundRow, "tefas_open">>(funds: T[], f: TefasFilter): T[] {
  if (f === "acik") return funds.filter((x) => x.tefas_open === true);
  if (f === "kapali") return funds.filter(isTefasClosed);
  return funds;
}
export function tefasCounts(funds: Pick<FundRow, "tefas_open">[]): Record<TefasFilter, number> {
  return { "": funds.length, acik: funds.filter((x) => x.tefas_open === true).length, kapali: funds.filter(isTefasClosed).length };
}

export interface FundCategory {
  name: string;
  slug: string;
  funds: FundRow[];
}

/** Kategori grupları (fon sayısına göre azalan); az fonlu kategoriler listelenir ama dizine alınmaz. */
export function categoryGroups(funds: FundRow[]): FundCategory[] {
  const by = new Map<string, FundRow[]>();
  for (const f of funds) by.set(f.category, [...(by.get(f.category) ?? []), f]);
  return [...by.entries()]
    .map(([name, fs]) => ({ name, slug: fundSlug(name), funds: fs }))
    .sort((a, b) => b.funds.length - a.funds.length || a.name.localeCompare(b.name, "tr"));
}

export type ReturnKey = "r1m" | "r3m" | "r6m" | "ytd" | "r1y" | "r3y" | "r5y";

/** Verilen getiri anahtarına göre sırala (boşlar sonda); `dir` -1 = yüksekten düşüğe. */
export function sortBy(funds: FundRow[], key: keyof FundRow, dir: 1 | -1 = -1): FundRow[] {
  return [...funds].sort((a, b) => {
    const av = a[key], bv = b[key];
    if (av === null || av === undefined) return 1;
    if (bv === null || bv === undefined) return -1;
    if (typeof av === "string" || typeof bv === "string") return dir * String(av).localeCompare(String(bv), "tr");
    return dir * ((av as number) - (bv as number));
  });
}

export function topBy(funds: FundRow[], key: ReturnKey, n = 10): FundRow[] {
  return sortBy(funds.filter((f) => f[key] !== null && !isTefasClosed(f)), key, -1).slice(0, n);
}

// ─── Kırık fiyat serisi ────────────────────────────────────────────────────
// Kaynaktaki birim fiyat serisi bazı fonlarda tek adımda kat kat sıçrıyor (örn. para piyasası fonunda 0,616952 → 0,004635).
// Böyle bir adımı içine alan dönemin getirisi ve risk ölçüleri gerçek bir getiri değildir: o alanlar boş ("—") gösterilir,
// fon o dönemin sıralamasına ve "en yüksek / en düşük" cümlesine girmez. Fiyat serisinin kendisi değiştirilmez.

/** Ardışık iki birim fiyatın oranı bu aralığın dışındaysa adım "kırılma" sayılır (tek adımda yarıdan fazla düşüş ya da iki katı aşan artış). */
export const PRICE_BREAK_LOW = 0.5;
export const PRICE_BREAK_HIGH = 2;
/** Fon sayfasında, serisinde kırılma olan fonun getiri tablosunun altındaki açıklama. */
export const PRICE_BREAK_NOTE = "Fiyat serisinde açıklanamayan bir sıçrama olduğu için bu sıçramayı içeren dönemlerin getirileri gösterilmiyor.";

const isBreak = (prev: number, next: number): boolean => prev > 0 && next > 0 && (next / prev < PRICE_BREAK_LOW || next / prev > PRICE_BREAK_HIGH);

/** Serideki SON kırılmanın tarihi (kırılmadan sonraki ilk noktanın günü); kırılma yoksa null. Geçersiz noktalar atlanır. */
export function lastPriceBreak(prices: readonly (readonly [string, number])[] | null | undefined): string | null {
  let prev: number | null = null;
  let at: string | null = null;
  for (const p of Array.isArray(prices) ? prices : []) {
    if (!Array.isArray(p) || typeof p[0] !== "string" || typeof p[1] !== "number" || !Number.isFinite(p[1]) || p[1] <= 0) continue;
    if (prev !== null && isBreak(prev, p[1])) at = p[0];
    prev = p[1];
  }
  return at;
}

/**
 * Günlük fiyat serisi olmayan (ayrıntı sayfasız) fonlar için aynı denetim, aylık seriden: birim fiyat = büyüklük ÷ pay sayısı.
 * Eksik ay atlanır (doldurulmaz); ölçüt günlük seridekiyle aynıdır.
 */
export function lastImpliedPriceBreak(dates: readonly string[], aum: readonly (number | null)[] | undefined, shares: readonly (number | null)[] | undefined): string | null {
  const pts: [string, number][] = [];
  dates.forEach((d, i) => {
    const a = aum?.[i], s = shares?.[i];
    if (typeof a === "number" && typeof s === "number" && a > 0 && s > 0) pts.push([d, a / s]);
  });
  return lastPriceBreak(pts);
}

type DetailPeriod = keyof FundDetail["returns"];
const PERIOD_MONTHS: Record<Exclude<DetailPeriod, "ytd">, number> = { "1m": 1, "3m": 3, "6m": 6, "1y": 12, "3y": 36, "5y": 60 };

/** Dönemin başlangıç günü (YYYY-AA-GG): `asOf`tan geriye; yılbaşından beri için önceki yılın son günü. */
function periodStart(asOf: string, key: DetailPeriod): string {
  const y = +asOf.slice(0, 4), m = +asOf.slice(5, 7), d = +asOf.slice(8, 10);
  if (key === "ytd") return `${y - 1}-12-31`;
  const t = new Date(Date.UTC(y, m - 1 - PERIOD_MONTHS[key], 1));
  const last = new Date(Date.UTC(t.getUTCFullYear(), t.getUTCMonth() + 1, 0)).getUTCDate();
  return new Date(Date.UTC(t.getUTCFullYear(), t.getUTCMonth(), Math.min(d, last))).toISOString().slice(0, 10);
}

/** Kırılma bu dönemin içinde mi (dönem başından sonra)? `asOf` bilinmiyorsa dönem güvenilmez sayılır. */
export function periodBroken(asOf: string | null | undefined, key: DetailPeriod, breakDate: string | null | undefined): boolean {
  if (!breakDate) return false;
  if (!asOf || !/^\d{4}-\d{2}-\d{2}/.test(asOf)) return true;
  return breakDate > periodStart(asOf.slice(0, 10), key);
}

const ROW_PERIODS: [ReturnKey, DetailPeriod][] = [["r1m", "1m"], ["r3m", "3m"], ["r6m", "6m"], ["ytd", "ytd"], ["r1y", "1y"], ["r3y", "3y"], ["r5y", "5y"]];

/** Liste satırı: kırılmayı içeren dönemlerin getirisi ve (1 yıl kırıksa) reel getiri, risk ölçüleri ve kategori sırası boşaltılır. */
export function blankBrokenRow<T extends FundRow>(f: T, breakDate: string | null | undefined): T {
  if (!breakDate) return f;
  const out: T = { ...f };
  for (const [rk, pk] of ROW_PERIODS) if (periodBroken(f.as_of, pk, breakDate)) out[rk] = null;
  if (periodBroken(f.as_of, "1y", breakDate)) Object.assign(out, { real_1y: null, vol: null, mdd: null, sharpe: null, rank: null, rank_of: null });
  if (f.as_of && breakDate >= f.as_of.slice(0, 10)) out.daily = null; // son adımın kendisi kırılma
  return out;
}

/** Fon sayfası verisi: `blankBrokenRow` ile aynı kural. Fiyat serisi (grafik) olduğu gibi kalır. */
export function blankBrokenDetail(f: FundDetail, breakDate: string | null | undefined): FundDetail {
  if (!breakDate) return f;
  const returns = { ...f.returns };
  for (const k of Object.keys(returns) as DetailPeriod[]) if (periodBroken(f.as_of, k, breakDate)) returns[k] = null;
  const year = periodBroken(f.as_of, "1y", breakDate);
  return {
    ...f,
    returns,
    daily: f.as_of && breakDate >= f.as_of.slice(0, 10) ? null : f.daily,
    real_1y: year ? null : f.real_1y,
    usd_1y: year ? null : f.usd_1y,
    metrics: year ? { volatility: null, max_drawdown: null, sharpe: null } : f.metrics,
    category_rank: year ? null : f.category_rank,
  };
}

/** Kod → son kırılma günü eşlemesiyle bir fon listesini temizler (istemcide tam liste yüklenince de aynı kural uygulanır). */
export function blankBrokenRows<T extends FundRow>(funds: T[], breaks: Record<string, string>): T[] {
  return funds.map((f) => blankBrokenRow(f, breaks[f.code]));
}

// ─── Liste satırı ile ayrıntı dosyası ayrışması ────────────────────────────
// Ayrıntı sayfası olan fonda liste satırının getirisi (toplu çağrıdan) ile ayrıntı dosyasının getirisi (fonun kendi
// günlük fiyat serisinden) aynı dönemde çok farklıysa satırdaki değer güvenilmez: satırın getirileri ayrıntıdakilerle
// değiştirilir, böylece liste, kategori sayfası ve fon sayfası aynı sayıyı yazar.

/** 1 yıla kadarki bir dönemde satır ile ayrıntı getirisi arasındaki mutlak fark (yüzde puanı) bunu aşarsa satır ayrıntıya uydurulur. */
export const ROW_DETAIL_MAX_GAP = 25;
/** Karşılaştırılan dönemler: 3 ve 5 yıllık getiriler yüzlerce puan olduğundan mutlak fark orada ölçüt değildir. */
const GAP_PERIODS: [ReturnKey, DetailPeriod][] = [["r1m", "1m"], ["r3m", "3m"], ["r6m", "6m"], ["ytd", "ytd"], ["r1y", "1y"]];

/** Satır ayrıntıdan büyük ayrışıyorsa satıra yazılacak alanlar (ayrıntı dosyasındaki değerler); ayrışmıyorsa null. */
export function rowDetailFix(row: FundRow, d: Pick<FundDetail, "returns" | "real_1y" | "category_rank">): Partial<FundRow> | null {
  const apart = GAP_PERIODS.some(([rk, dk]) => {
    const a = row[rk], b = d.returns?.[dk];
    return typeof a === "number" && typeof b === "number" && Math.abs(a - b) > ROW_DETAIL_MAX_GAP;
  });
  if (!apart) return null;
  const fix: Partial<FundRow> = { real_1y: d.real_1y ?? null, rank: d.category_rank?.rank ?? null, rank_of: d.category_rank?.of ?? null };
  for (const [rk, dk] of ROW_PERIODS) fix[rk] = d.returns[dk] ?? null;
  return fix;
}

/** Fon listesi temizliği: önce ayrıntıya uydurma (`fixes`), sonra kırık seri boşaltması (`breaks`). Sunucu ve istemci aynı girdiyi kullanır. */
export interface FundRowCleanup {
  /** kod → son kırılma günü */
  breaks: Record<string, string>;
  /** kod → ayrıntı dosyasından alınan getiri alanları */
  fixes: Record<string, Partial<FundRow>>;
}

export function cleanFundRows<T extends FundRow>(funds: T[], c: FundRowCleanup): T[] {
  return funds.map((f) => blankBrokenRow(c.fixes[f.code] ? { ...f, ...c.fixes[f.code] } : f, c.breaks[f.code]));
}

/** Aylık seri belgesinin temizlikte okunan kısmı (fund-series.ts `FundSeriesDoc` bununla uyumludur). */
export interface CleanupSeries {
  dates?: readonly string[];
  funds?: Record<string, { aum?: readonly (number | null)[]; shares?: readonly (number | null)[] }>;
}

/**
 * Temizliğin girdisini kurar. Ayrıntı dosyası olan fonda (`detail: true` ve dosya okunabiliyor) günlük fiyat serisine,
 * olmayanda aylık seriden türeyen birim fiyata (büyüklük ÷ pay) bakılır; ayrıntısı olan fonda satır ayrıntıdan büyük
 * ayrışıyorsa `fixes` dolar.
 *
 * BOT İLE ORTAK KURAL: bot kategori medyanını bu temizlikten geçen satırlardan hesaplar (bot/esham/fund_clean.py aynı
 * kuralın Python karşılığıdır). İki taraf `fund-clean-vectors.json` ortak vektörleriyle sınanır (funds.test.mjs,
 * bot/tests/test_fund_clean.py): buradaki bir kural değişikliği vektörleri ve Python tarafını da değiştirmeyi gerektirir.
 */
export function buildFundRowCleanup(
  funds: readonly FundRow[],
  detailOf: (code: string) => Pick<FundDetail, "prices" | "returns" | "real_1y" | "category_rank"> | null,
  series: CleanupSeries | null | undefined,
): FundRowCleanup {
  const out: FundRowCleanup = { breaks: {}, fixes: {} };
  for (const f of funds) {
    const detail = f.detail === true ? detailOf(f.code) : null;
    const s = series?.funds?.[f.code];
    let at: string | null = null;
    if (detail) at = lastPriceBreak(detail.prices);
    else if (s && Array.isArray(series?.dates)) at = lastImpliedPriceBreak(series.dates, s.aum, s.shares);
    if (at) out.breaks[f.code] = at;
    const fix = detail ? rowDetailFix(f, detail) : null;
    if (fix) out.fixes[f.code] = fix;
  }
  return out;
}

/**
 * Fon sayfası: kategori medyanı ve kategori sırası evren dosyasındaki GÜNCEL değerden okunur, böylece fon sayfası
 * kategori sayfasıyla aynı sayıyı gösterir. Ayrıntı dosyasındaki kopya o dosyanın yazıldığı günün değeridir (ayrıntılar
 * günlerce sonra yenilenir). Evrende değer yoksa (kategori medyanı yok, satır yok, satırın sırası boş) kopyaya düşülür.
 */
export function withUniverseCategory(f: FundDetail, u: Pick<FundUniverse, "category_median_1y" | "funds"> | null | undefined): FundDetail {
  if (!u) return f;
  const m = u.category_median_1y?.[f.category];
  const r = u.funds?.find((x) => x.code === f.code);
  const ranked = r !== undefined && typeof r.rank === "number" && typeof r.rank_of === "number";
  return {
    ...f,
    category_median_1y: typeof m === "number" ? m : f.category_median_1y,
    category_rank: ranked ? { rank: r.rank as number, of: r.rank_of as number, by: "1y" } : f.category_rank,
  };
}

/** Ortalama ± getiri tablosunda gösterilen dönemler. */
export const PERIODS: { key: ReturnKey; label: string }[] = [
  { key: "r1m", label: "1 Ay" },
  { key: "r3m", label: "3 Ay" },
  { key: "r6m", label: "6 Ay" },
  { key: "ytd", label: "Yılbaşından beri" },
  { key: "r1y", label: "1 Yıl" },
  { key: "r3y", label: "3 Yıl" },
  { key: "r5y", label: "5 Yıl" },
];

const nf = new Intl.NumberFormat("tr-TR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
export const fmtPct = (v: number | null | undefined): string =>
  v === null || v === undefined ? "—" : `${v < 0 ? "−" : ""}%${nf.format(Math.abs(v))}`;
export const fmtSigned = (v: number | null | undefined): string =>
  v === null || v === undefined ? "—" : `${v > 0 ? "▲ " : v < 0 ? "▼ " : ""}%${nf.format(Math.abs(v))}`; // 0 ne artış ne düşüş: ok yok
export function fmtMoney(v: number | null | undefined): string {
  if (v === null || v === undefined) return "—";
  if (v >= 1e9) return `${nf.format(v / 1e9)} Mr ₺`;
  if (v >= 1e6) return `${nf.format(v / 1e6)} Mn ₺`;
  return `${nf.format(v)} ₺`;
}
export const fmtPrice = (v: number | null | undefined): string =>
  v === null || v === undefined ? "—" : new Intl.NumberFormat("tr-TR", { minimumFractionDigits: 4, maximumFractionDigits: 6 }).format(v);
export const fmtInt = (v: number | null | undefined): string => (v === null || v === undefined ? "—" : new Intl.NumberFormat("tr-TR").format(v));

/** TEFAS risk değeri 1-7 (düşük → yüksek). */
export function riskLabel(r: number | null): string {
  if (r === null) return "—";
  return `${r}/7 · ${r <= 2 ? "düşük" : r <= 4 ? "orta" : r <= 5 ? "orta-yüksek" : "yüksek"}`;
}

/**
 * Fon sayfası için yalnızca veriden türeyen, nötr dilli açıklama paragrafları (tavsiye/yönlendirme yok).
 * Kalite kapısı: her cümle bir ölçüme dayanır; veri eksikse cümle hiç yazılmaz.
 */
export function describeFund(f: FundDetail): string[] {
  const out: string[] = [];
  const r = f.returns;
  const first: string[] = [`${f.code} (${f.name}), TEFAS'ta işlem gören bir ${f.category.toLocaleLowerCase("tr")} fonudur.`];
  if (f.aum) first.push(`Portföy büyüklüğü ${fmtMoney(f.aum)}${f.investors ? `, yatırımcı sayısı ${fmtInt(f.investors)}` : ""}.`);
  if (f.fee !== null && f.fee !== undefined) first.push(`Uygulanan yıllık yönetim ücreti %${nf.format(f.fee)}.`);
  out.push(first.join(" "));

  if (r["1y"] !== null) {
    const s = [`Son 1 yılda nominal getirisi ${fmtPct(r["1y"])}.`];
    if (f.category_median_1y !== null && f.category_median_1y !== undefined) {
      const d = r["1y"] - f.category_median_1y;
      s.push(`Aynı kategorideki fonların medyan 1 yıllık getirisi ${fmtPct(f.category_median_1y)}; fon bu medyanın ${nf.format(Math.abs(d))} puan ${d >= 0 ? "üzerinde" : "altında"}.`);
    }
    if (f.category_rank) s.push(`Esham'ın hesabına göre kategorideki ${f.category_rank.of} fon arasında 1 yıllık getiriye göre ${f.category_rank.rank}. sırada (1 = en yüksek getiri).`);
    out.push(s.join(" "));
  }

  const infl = f.benchmarks?.cpi, dep = f.benchmarks?.deposit, usd = f.benchmarks?.usd;
  if (r["1y"] !== null && (infl !== undefined || dep !== undefined)) {
    const s: string[] = [];
    if (infl !== undefined && f.real_1y !== null) s.push(`Aynı dönemde TÜFE %${nf.format(infl)} olduğundan reel (enflasyondan arındırılmış) getiri ${fmtPct(f.real_1y)}.`);
    if (usd !== undefined && f.usd_1y !== null) s.push(`ABD doları %${nf.format(usd)} arttığı için dolar bazında getiri ${fmtPct(f.usd_1y)}.`);
    if (dep !== undefined) s.push(`Karşılaştırma için TCMB ağırlıklı ortalama mevduat faizi %${nf.format(dep)}.`);
    if (s.length) out.push(s.join(" "));
  }

  const m = f.metrics;
  if (m.volatility !== null || m.max_drawdown !== null) {
    const s: string[] = [];
    if (m.volatility !== null) s.push(`Son 1 yılda günlük getirilerin yıllıklandırılmış oynaklığı ${fmtPct(m.volatility)}.`);
    if (m.max_drawdown !== null) s.push(`Aynı dönemde zirveden en büyük düşüş ${fmtPct(m.max_drawdown)}.`);
    if (m.sharpe !== null) s.push(`Mevduat faizine göre hesaplanan Sharpe oranı ${nf.format(m.sharpe)}.`);
    if (f.risk !== null) s.push(`TEFAS risk değeri ${riskLabel(f.risk)}.`);
    out.push(s.join(" "));
  }
  return out;
}
