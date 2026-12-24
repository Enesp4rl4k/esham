// Ağ, sistem saati ve paket istemez (yayın kapısı bot koşusunda da çalıştırır): "şimdi" sabittir.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { MARKET_DATA_MAX_AGE_DAYS, dataDateLabel, dayRange, priceDateText, trDay } from "./data-date.ts";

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

test("fiyat etiketi son işlem gününü yazar: hafta içi, hafta sonu çekilişi, tatil sonrası", () => {
  assert.equal(priceDateText("2026-12-24", "2026-12-24T20:56:00+00:00"), "Fiyat: 24 Aralık 2026 (son işlem günü)");
  // Pazar çekilen cuma fiyatı cuma tarihini taşır
  assert.equal(priceDateText("2026-12-25", "2026-12-27T10:00:00+00:00"), "Fiyat: 25 Aralık 2026 (son işlem günü)");
  // Yılbaşı tatili sonrası sabah: son işlem 31 Aralık
  assert.equal(priceDateText("2026-12-31", "2027-01-02T06:00:00+00:00"), "Fiyat: 31 Aralık 2026 (son işlem günü)");
});

test("son işlem günü yoksa uydurulmaz; alınma günü ayrı adla yazılır", () => {
  assert.equal(priceDateText(null, "2026-12-24T20:56:00+00:00"), "Fiyat tarihi bilinmiyor · veri alındı: 24 Aralık 2026");
  assert.equal(priceDateText(undefined), "Fiyat tarihi bilinmiyor");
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

test("VİOP kartı veri yokken çizilmez; boş halka arz kaydı kart olmaz", () => {
  assert.match(read("../components/MorningCockpit.tsx"), /\{hasViop && \(\r?\n\s+<div className="flex flex-col justify-between/);
  assert.match(read("../app/halka-arz-takvimi/page.tsx"), /recent\.filter\(hasIpoData\)/);
});
