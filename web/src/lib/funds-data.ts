/** Fon JSON okuyucuları (sunucu tarafı, build zamanı). Dosya yoksa boş döner; sayfalar zarifçe düşmelidir. */
import fs from "fs";
import path from "path";
import type { FundDetail, FundUniverse } from "./funds";
import { blankBrokenDetail, cleanFundRows, lastImpliedPriceBreak, lastPriceBreak, rowDetailFix, type FundRowCleanup } from "./funds.ts";
import type { FundSeriesDoc } from "./fund-series";

const DATA = () => path.join(process.cwd(), "public", "data");
let uniCache: FundUniverse | null | undefined;

function readUniverse(): FundUniverse | null {
  try {
    return JSON.parse(fs.readFileSync(path.join(DATA(), "universe-funds.json"), "utf-8")) as FundUniverse;
  } catch {
    return null;
  }
}

function readFund(code: string): FundDetail | null {
  if (!/^[A-Z0-9]{2,6}$/.test(code)) return null;
  try {
    return JSON.parse(fs.readFileSync(path.join(DATA(), "funds", `${code}.json`), "utf-8")) as FundDetail;
  } catch {
    return null;
  }
}

let cleanupCache: FundRowCleanup | undefined;

/**
 * Fon listesi temizliğinin girdisi (bkz. lib/funds). Süreç başına bir kez okunur.
 * `breaks`: fiyat serisi kırık fonlar, kod → son kırılma günü. Ayrıntı dosyası olan fonda günlük fiyat serisine, olmayanda
 * aylık seriden türeyen birim fiyata (büyüklük ÷ pay) bakılır.
 * `fixes`: ayrıntı dosyası olan fonda liste satırı ayrıntıdan büyük ayrışıyorsa satıra yazılacak getiriler.
 */
export function fundRowCleanup(): FundRowCleanup {
  if (cleanupCache) return cleanupCache;
  const out: FundRowCleanup = { breaks: {}, fixes: {} };
  const series = loadFundSeriesDoc();
  for (const f of readUniverse()?.funds ?? []) {
    const detail = f.detail === true ? readFund(f.code) : null;
    const s = series?.funds?.[f.code];
    let at: string | null = null;
    if (detail) at = lastPriceBreak(detail.prices);
    else if (s && Array.isArray(series?.dates)) at = lastImpliedPriceBreak(series.dates, s.aum, s.shares);
    if (at) out.breaks[f.code] = at;
    const fix = detail ? rowDetailFix(f, detail) : null;
    if (fix) out.fixes[f.code] = fix;
  }
  cleanupCache = out;
  return out;
}

/** Fiyat serisi kırık fonlar: kod → son kırılma günü. */
export const fundPriceBreaks = (): Record<string, string> => fundRowCleanup().breaks;

/** Fon evreni; ayrıntıdan ayrışan satırlar ayrıntıya uydurulmuş, kırık serili fonların etkilenen alanları boşaltılmış olarak döner. */
export function loadFundUniverse(): FundUniverse | null {
  if (uniCache !== undefined) return uniCache;
  const raw = readUniverse();
  uniCache = raw ? { ...raw, funds: cleanFundRows(raw.funds, fundRowCleanup()) } : null;
  return uniCache;
}

/** Fon ayrıntısı; fiyat serisi kırıksa etkilenen getiri ve risk alanları boşaltılmış olarak döner. */
export function loadFund(code: string): FundDetail | null {
  const raw = readFund(code);
  return raw ? blankBrokenDetail(raw, lastPriceBreak(raw.prices)) : null;
}

/** Yalnızca ayrıntı sayfası olan (`detail: true`) fonlar: liste düzeyindeki fonlar için `/fon/<KOD>` üretilmez. */
export const getFundCodes = (): string[] => (loadFundUniverse()?.funds ?? []).filter((f) => f.detail === true).map((f) => f.code);


let seriesCache: FundSeriesDoc | null | undefined;

/** Aylık seri dosyasını (tek dosya, tüm fonlar) YALNIZCA build zamanında okur; sayfaya yalnız ilgili fonun dilimi geçer. */
export function loadFundSeriesDoc(): FundSeriesDoc | null {
  if (seriesCache !== undefined) return seriesCache;
  try {
    seriesCache = JSON.parse(fs.readFileSync(path.join(DATA(), "funds-series.json"), "utf-8")) as FundSeriesDoc;
  } catch {
    seriesCache = null;
  }
  return seriesCache;
}
