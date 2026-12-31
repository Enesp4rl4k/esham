import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { UNKNOWN_DATE, reportDate, reportText, reportXUrl, stockReport } from "./report-error.ts";
import { headerPriceDay, headerPriceStamp } from "./data-date.ts";
import { headerSourceText, sourceName, statementsSourceText, stockSources } from "./source-labels.ts";
import { findBanned } from "./neutral.ts";

const url = "https://ornek.test/hisse/THYAO";
const page = { source: "fiyat: Yahoo Finance; finansal tablolar: KAP", date: "fiyat 22 Aralık 2026, mali tablo dönemi 30 Eylül 2026" };

test("metin kod, rakam, kaynak, veri tarihi ve sayfa adresini taşır", () => {
  const t = reportText("THYAO", url, { label: "Fiyat", value: "333,50 ₺", source: "Yahoo Finance", date: reportDate("2026-12-23") }, page);
  assert.equal(
    t,
    `Hata bildirimi: THYAO\nRakam: Fiyat, sayfada 333,50 ₺\nKaynak: Yahoo Finance\nVeri tarihi: 23 Aralık 2026\n${url}\n@eshamcomtr`,
  );
});

test("rakam seçilmezse yer tutucu ve sayfa düzeyi kaynak/tarih yazılır", () => {
  const t = reportText("THYAO", url, null, page);
  assert.match(t, /^Hata bildirimi: THYAO\nRakam: \[hangi rakam\?\]\n/);
  assert.ok(t.includes(page.source) && t.includes(page.date));
});

test("tarih yoksa uydurulmaz", () => {
  assert.equal(reportDate(null), null);
  assert.equal(reportDate("bozuk"), null);
  assert.equal(reportDate("2026-09-30"), "30 Eylül 2026");
  assert.match(reportText("ABC", url, null, { source: "TEFAS", date: null }), /Veri tarihi: tarih bilinmiyor/);
});

test("X bağlantısı yalnız metni taşır ve gönderi sınırına sığar", () => {
  const t = reportText("THYAO", url, null, page);
  const x = new URL(reportXUrl(t));
  assert.equal(x.origin + x.pathname, "https://x.com/intent/post");
  assert.deepEqual([...x.searchParams.keys()], ["text"]);
  assert.equal(x.searchParams.get("text"), t);
  // X her adresi 23 karakter sayar
  assert.ok(t.replace(url, "x".repeat(23)).length <= 280, String(t.length));
});

// Sayfanın kurduğu girdinin aynısı: bant (live), hisse dosyası (raw).
const build = (raw, live, over = {}) => {
  const stock = raw && { price: raw.price, priceDate: raw.price_date ?? null, updatedAt: raw.updated_at };
  const s = stockSources(raw);
  return stockReport({
    price: "340,25 ₺", priceDay: headerPriceDay(live, stock), marketCap: raw ? "466,9 mr TL" : null, marketCapDay: stock?.priceDate ?? null,
    range52: "264 – 340,25 ₺", range52Week: "2026-12-21", priceSource: sourceName(s.price),
    tables: raw ? { source: statementsSourceText(s), period: raw.as_of } : null, ...over,
  });
};
const raw = { price: 340.25, updated_at: "2026-12-26T20:56:17+00:00", as_of: "2026-09-30", data_source: "KAP", annual_source: "KAP" };
const FETCHED = /2[67] Aralık|\d{2}:\d{2}/; // çekiliş günleri (26-27 Aralık) ve saatleri
const pick = (r, label) => r.figures.find((f) => f.label === label);

test("veri tarihi işlem günüdür, çekiliş zamanı değil", () => {
  const live = { price: 336.25, fetchedAt: "2026-12-27T10:00:00+03:00", priceDate: "2026-12-25" };
  const r = build({ ...raw, price_date: "2026-12-24" }, live);
  assert.equal(pick(r, "Fiyat").date, "25 Aralık 2026");
  assert.equal(pick(r, "Piyasa değeri").date, "24 Aralık 2026");
  assert.equal(pick(r, "52 hafta aralığı").date, "21 Aralık 2026 haftası");
  assert.equal(r.page.date, "fiyat 25 Aralık 2026, mali tablo dönemi 30 Eylül 2026");
  assert.ok(headerPriceStamp(live, null).includes(pick(r, "Fiyat").date)); // başlıktaki günle aynı
});

test("işlem günü yoksa tarih bilinmiyor yazılır; çekiliş zamanı yerine geçmez", () => {
  for (const live of [null, { price: 336.25, fetchedAt: "2026-12-27T10:00:00+03:00" }, { price: 336.25, fetchedAt: "2026-12-27T10:00:00+03:00", priceDate: "bozuk" }]) {
    const r = build(raw, live);
    assert.equal(pick(r, "Fiyat").date, null);
    assert.equal(pick(r, "Piyasa değeri").date, null);
    assert.equal(r.page.date, "mali tablo dönemi 30 Eylül 2026");
    assert.ok(reportText("THYAO", url, pick(r, "Fiyat"), r.page).includes(`Veri tarihi: ${UNKNOWN_DATE}`));
    for (const f of [...r.figures, null]) assert.doesNotMatch(reportText("THYAO", url, f, r.page), FETCHED);
  }
});

test("kaynak sayfada yazanla aynıdır; tanınmayan kaynak bilinmiyor kalır", () => {
  const cases = [
    [{ data_source: "KAP", annual_source: "KAP" }, "KAP", "Yahoo Finance"],
    [{ data_source: "KAP", annual_source: "Yahoo" }, "KAP (yıllık tablolar: Yahoo Finance)", "Yahoo Finance"],
    [{ data_source: "Yahoo", annual_source: undefined }, "Yahoo Finance", "Yahoo Finance"],
    [{ data_source: "bloomberg", annual_source: undefined }, "kaynak bilinmiyor", "kaynak bilinmiyor"],
    [{ data_source: undefined, annual_source: undefined }, "kaynak bilinmiyor", "kaynak bilinmiyor"],
  ];
  for (const [extra, tables, price] of cases) {
    const doc = { ...raw, ...extra };
    const r = build(doc, null);
    assert.equal(pick(r, "Finansal tablo kalemi").source, tables);
    assert.equal(headerSourceText(stockSources(doc)), `Finansal tablolar: ${tables}`);
    for (const label of ["Fiyat", "Piyasa değeri", "52 hafta aralığı"]) assert.equal(pick(r, label).source, price);
    assert.equal(r.page.source, `fiyat: ${price}; finansal tablolar: ${tables}`);
  }
  const none = build(null, { price: 340.25, fetchedAt: "2026-12-27T10:00:00+03:00", priceDate: "2026-12-25" });
  assert.equal(none.page.source, "kaynak bilinmiyor");
  assert.equal(pick(none, "Finansal tablo kalemi"), undefined);
});

test("en uzun kaynak ve tarihle de X gönderi sınırına sığar", () => {
  const r = build({ ...raw, annual_source: undefined, price_date: "2026-12-24" }, null);
  for (const f of [...r.figures, null]) {
    const t = reportText("THYAO", url, f, r.page);
    assert.ok(t.replace(url, "x".repeat(23)).length <= 280, String(t.length));
  }
});

test("sayfalar bildirime çekiliş zamanı ya da sabit kaynak adı vermez", () => {
  const stockPage = readFileSync(new URL("../app/hisse/[ticker]/page.tsx", import.meta.url), "utf8");
  const call = stockPage.match(/stockReport\(\{[\s\S]*?\n  \}\);/)[0];
  assert.match(call, /priceDay: headerPriceDay\(bandQuote, sd\)/);
  assert.match(call, /priceSource: sourceName\(sources\.price\)/);
  assert.doesNotMatch(call, /updated_?at|fetched|Yahoo|KAP/i);
  const fundPage = readFileSync(new URL("../app/fon/[kod]/page.tsx", import.meta.url), "utf8");
  assert.match(fundPage, /const dataDate = reportDate\(f\.as_of\)/);
});

test("metinler nötr; hisse ve fon sayfasında bileşen var", () => {
  assert.deepEqual(findBanned(readFileSync(new URL("../components/ReportError.tsx", import.meta.url), "utf8")), []);
  for (const p of ["../app/hisse/[ticker]/page.tsx", "../app/fon/[kod]/page.tsx"]) {
    assert.match(readFileSync(new URL(p, import.meta.url), "utf8"), /<ReportError\b/, p);
  }
});
