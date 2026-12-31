/** Fon JSON okuyucuları (sunucu tarafı, build zamanı). Dosya yoksa boş döner; sayfalar zarifçe düşmelidir. */
import fs from "fs";
import path from "path";
import type { FundDetail, FundUniverse } from "./funds";
import { blankBrokenDetail, blankBrokenRows, lastImpliedPriceBreak, lastPriceBreak } from "./funds.ts";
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

let breakCache: Record<string, string> | undefined;

/**
 * Fiyat serisi kırık fonlar: kod → son kırılma günü (bkz. lib/funds "Kırık fiyat serisi"). Ayrıntı dosyası olan fonda günlük
 * fiyat serisine, olmayanda aylık seriden türeyen birim fiyata (büyüklük ÷ pay) bakılır. Süreç başına bir kez okunur.
 */
export function fundPriceBreaks(): Record<string, string> {
  if (breakCache) return breakCache;
  const out: Record<string, string> = {};
  const series = loadFundSeriesDoc();
  for (const f of readUniverse()?.funds ?? []) {
    const detail = f.detail === true ? readFund(f.code) : null;
    const s = series?.funds?.[f.code];
    let at: string | null = null;
    if (detail) at = lastPriceBreak(detail.prices);
    else if (s && Array.isArray(series?.dates)) at = lastImpliedPriceBreak(series.dates, s.aum, s.shares);
    if (at) out[f.code] = at;
  }
  breakCache = out;
  return out;
}

/** Fon evreni; fiyat serisi kırık fonların etkilenen getiri ve risk alanları boşaltılmış olarak döner. */
export function loadFundUniverse(): FundUniverse | null {
  if (uniCache !== undefined) return uniCache;
  const raw = readUniverse();
  uniCache = raw ? { ...raw, funds: blankBrokenRows(raw.funds, fundPriceBreaks()) } : null;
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
