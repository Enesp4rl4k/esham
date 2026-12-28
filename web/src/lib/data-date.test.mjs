// Ağ, sistem saati ve paket istemez (yayın kapısı bot koşusunda da çalıştırır): "şimdi" sabittir.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { MARKET_DATA_MAX_AGE_DAYS, dataDateLabel, dayRange, priceDateText, priceKind, headerPriceStamp, trDay } from "./data-date.ts";
import { bandTipRows, weekOf } from "./stock-page.ts";

const NOW = Date.parse("2026-12-25T02:00:00+03:00");
const read = (p) => readFileSync(new URL(p, import.meta.url), "utf-8");

test("eşik bot'un piyasa verisi tazelik kuralıyla aynı", () => {
  const py = read("../../../bot/esham/freshness.py");
  assert.equal(Number(py.match(/^MARKET_DATA_MAX_AGE_DAYS = (\d+)/m)[1]), MARKET_DATA_MAX_AGE_DAYS);
});

test("veri tarihi yazılır; eşikten eskisi 'güncel değil' olur", () => {
  assert.equal(dataDateLabel("2026-12-24", NOW), "24 Aralık 2026");
  assert.equal(dataDateLabel("2026-12-21", NOW), "21 Aralık 2026"); // 4 gün: sınırda
  assert.equal(dataDateLabel("2026-12-15", NOW), "güncel değil · 15 Aralık 2026");
  assert.equal(dataDateLabel("2026-12-24", NOW, true), "güncel değil · 24 Aralık 2026"); // taşınan değer
  assert.equal(dataDateLabel(undefined, NOW), "veri tarihi bilinmiyor");
});

test("gün Europe/Istanbul'a göre belirlenir", () => {
  assert.equal(trDay("2026-12-23T22:30:00+00:00"), "2026-12-24");
  assert.equal(dayRange(["2026-12-24T20:56:00+00:00", "2026-12-22T10:00:00+03:00", null]), "22 Aralık 2026 – 24 Aralık 2026");
  assert.equal(dayRange([]), "bilinmiyor");
});

test("fiyat etiketi işlem gününü ve çekiliş zamanını ayrı ayrı yazar", () => {
  // Kapanıştan sonra çekildi (TSİ 23:56)
  assert.equal(priceDateText("2026-12-24", "2026-12-24T20:56:00+00:00"), "Fiyat: 24 Aralık 2026 kapanışı · veri alındı 24 Aralık 2026 23:56");
  // Pazar çekilen cuma fiyatı cuma tarihini taşır
  assert.equal(priceDateText("2026-12-25", "2026-12-27T10:00:00+00:00"), "Fiyat: 25 Aralık 2026 kapanışı · veri alındı 27 Aralık 2026 13:00");
});

test("seans içinde alınan fiyata 'kapanış' denmez; çekiliş zamanı yoksa da denmez", () => {
  assert.equal(priceDateText("2026-12-24", "2026-12-24T09:00:00+00:00"), "Fiyat: 24 Aralık 2026 (gün içi) · veri alındı 24 Aralık 2026 12:00");
  assert.equal(priceKind("2026-12-24", "2026-12-24T18:29:00+03:00"), "(gün içi)");
  assert.equal(priceKind("2026-12-24", "2026-12-24T18:30:00+03:00"), "kapanışı");
  assert.equal(priceDateText("2026-12-24"), "Fiyat: 24 Aralık 2026 (son işlem günü)");
});

test("son işlem günü yoksa uydurulmaz; çekiliş zamanı kendi adıyla yazılır", () => {
  assert.equal(priceDateText(null, "2026-12-24T23:36:43+03:00"), "Fiyat tarihi bilinmiyor · veri alındı: 24 Aralık 2026 23:36");
  assert.equal(priceDateText(undefined), "Fiyat tarihi bilinmiyor");
});

test("bant fiyatı hisse dosyasınınkinden farklıysa onun işlem günü ödünç alınmaz", () => {
  const stock = { price: 340.25, priceDate: "2026-12-24", updatedAt: "2026-12-24T20:56:00+00:00" };
  const at = "2026-12-24T23:36:43+03:00";
  assert.equal(headerPriceStamp({ price: 340.25, fetchedAt: at }, stock), "Fiyat: 24 Aralık 2026 kapanışı · veri alındı 24 Aralık 2026 23:56");
  assert.equal(headerPriceStamp({ price: 341, fetchedAt: at }, stock), "Fiyat tarihi bilinmiyor · veri alındı: 24 Aralık 2026 23:36");
  assert.equal(headerPriceStamp(null, stock), "Fiyat: 24 Aralık 2026 kapanışı · veri alındı 24 Aralık 2026 23:56");
  assert.equal(headerPriceStamp(null, null), "Fiyat tarihi bilinmiyor");
  assert.match(read("../app/hisse/[ticker]/page.tsx"), /headerPriceStamp\(/);
  assert.match(read("../components/HomeHero.tsx"), /priceKind\(s\.price_date, s\.updated_at\)/);
});

test("bant fiyatı kendi işlem gününü taşıyorsa o yazılır; yoksa ya da bozuksa uydurulmaz", () => {
  const stock = { price: 340.25, priceDate: "2026-12-24", updatedAt: "2026-12-24T20:56:00+00:00" };
  const at = "2026-12-25T17:55:36+03:00";
  const live = { price: 336.25, fetchedAt: at, priceDate: "2026-12-25" };
  assert.equal(headerPriceStamp(live, stock), "Fiyat: 25 Aralık 2026 (gün içi) · veri alındı 25 Aralık 2026 17:55");
  assert.equal(headerPriceStamp(live, null), "Fiyat: 25 Aralık 2026 (gün içi) · veri alındı 25 Aralık 2026 17:55");
  // Fiyat iki dosyada aynı olsa da bandın günü esastır
  assert.equal(headerPriceStamp({ ...live, price: 340.25 }, stock), "Fiyat: 25 Aralık 2026 (gün içi) · veri alındı 25 Aralık 2026 17:55");
  for (const priceDate of [null, undefined, "bozuk"]) {
    assert.equal(headerPriceStamp({ ...live, priceDate }, stock), "Fiyat tarihi bilinmiyor · veri alındı: 25 Aralık 2026 17:55");
  }
  assert.match(read("../app/hisse/[ticker]/page.tsx"), /priceDate: liveQuote\?\.price_date/);
});

test("haftalık serinin tarihi 'haftası' diye yazılır (başlık grafiği, çarpan bandı, grafik ucu)", () => {
  assert.equal(weekOf("2026-12-21"), "21 Ara 2026 haftası");
  assert.equal(weekOf(null), "—");
  assert.equal(bandTipRows("F/K", "2026-12-21", 3, 3).title, "21 Ara 2026 haftası");
  const spark = read("../components/stock/Sparkline.tsx");
  assert.doesNotMatch(spark, /dmy\(points/);
  const band = read("../components/stock/BandChart.tsx");
  assert.doesNotMatch(band, /"Bugünkü"|\$\{dmy\(last\.date\)\}:/);
  assert.match(band, /"Son hafta", ratio\(last\.value\) \?\? "", weekOf\(last\.date\)/);
  assert.match(read("../components/PriceChart.tsx"), /given \? "" : " haftaları"/);
});

test("hisse sayfası fiyat tarihini haftalık serinin hafta-başı tarihinden almaz", () => {
  const sec = read("../components/stock/StockSections.tsx");
  assert.doesNotMatch(sec, /dmy\(prices\[prices\.length - 1\]\[0\]\)/);
  assert.match(sec, /priceDateText\(d\.priceDate/);
  assert.match(read("../components/PriceChart.tsx"), /haftası/);
});

test("ana sayfa rakamları veri tarihiyle gösterilir", () => {
  const page = read("../app/page.tsx");
  assert.match(page, /<DataDate asOf=\{trbHub\?\.asOf\}/);
  assert.match(page, /<DataDate asOf=\{bugdaySpot\?\.asOf\}/);
  assert.match(read("../components/TickerBand.tsx"), /Kaynak: \{source\} · alındı:/);
  assert.match(read("../components/HomeHero.tsx"), /hisse verileri alındı/);
  assert.match(read("../components/HomeDiscovery.tsx"), /Hisse verileri alındı/);
  assert.match(read("../components/MorningCockpit.tsx"), /TradingView · \{calDate/);
});

test("bant: değişim yoksa hiç yazılmaz; başka güne ait fiyat kendi tarihini taşır", () => {
  const band = read("../components/TickerBand.tsx");
  assert.match(band, /\{item\.change && \(/);
  assert.match(band, /item\.price_date !== undefined && trDay\(item\.price_date\) !== trDay\(data\.updatedAt\)/);
  assert.match(band, /\{otherDay && \(\s*<span[^>]*>\s*<DataDate asOf=\{item\.price_date\}/);
});

test("VİOP kartı veri yokken çizilmez; boş halka arz kaydı kart olmaz", () => {
  assert.match(read("../components/MorningCockpit.tsx"), /\{hasViop && \(\r?\n\s+<div className="flex flex-col justify-between/);
  assert.match(read("../app/halka-arz-takvimi/page.tsx"), /recent\.filter\(hasIpoData\)/);
});
