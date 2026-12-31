// Sayfanın BASTIĞI kaynak etiketleri: bileşenler gerçekten sunucu tarafında çizilir (react-dom/server).
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { createRequire } from "node:module";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { footerSourceText, headerSourceText, reportSourcesText, stockSources } from "./source-labels.ts";

// .ts/.tsx dosyalarını ve "@/..." takma adını Node'da çalıştıran küçük yükleyici (yeni bağımlılık yok).
const require = createRequire(import.meta.url);
const Module = require("node:module");
const ts = require("typescript");
const SRC = fileURLToPath(new URL("..", import.meta.url));
const resolveOriginal = Module._resolveFilename;
Module._resolveFilename = function (request, ...rest) {
  return resolveOriginal.call(this, request.startsWith("@/") ? join(SRC, request.slice(2)) : request, ...rest);
};
for (const ext of [".ts", ".tsx"]) {
  Module._extensions[ext] = (m, filename) => {
    const { outputText } = ts.transpileModule(readFileSync(filename, "utf8"), {
      compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true },
    });
    m._compile(outputText, filename);
  };
}
Module._extensions[".css"] = () => {};

const React = require("react");
const { renderToStaticMarkup } = require("react-dom/server");
const { StockGrid } = require("../components/stock/StockSections.tsx");
const { FinancialStatements } = require("../components/FinancialStatements.tsx");
const { RatiosCard } = require("../components/RatiosCard.tsx");
const { normalizeStock } = require("./stock-page.ts");

const periods = [{ date: "2025-12-31", revenue: 10, net_income: 2 }, { date: "2026-09-30", revenue: 12, net_income: 3 }];
const fixture = (extra) => ({
  ticker: "TEST", name: "Test", sector: "Sanayi", financial: false, currency: "TRY", price: 10, basis: "TTM",
  as_of: "2026-09-30", updated_at: "2026-12-22T21:00:00+00:00", ratios: {}, ttm: {}, sector_median: {}, quality: [],
  annual: periods, quarterly: periods, history: [], quarterly_history: [], growth: {}, ...extra,
});

/** Bir veri dosyasının hisse sayfasında bastığı kaynak taşıyan parçalar (düz metin). */
function printed(raw) {
  const html = [
    React.createElement(StockGrid, { d: normalizeStock(raw), prices: null, sectorMedian: {}, dividendsDoc: null, buybacksDoc: null }),
    React.createElement(FinancialStatements, { sources: stockSources(raw), annual: raw.annual, quarterly: raw.quarterly, currency: "TRY", asOf: raw.as_of }),
    React.createElement(RatiosCard, { data: raw }),
  ].map((el) => renderToStaticMarkup(el));
  const text = (h) => h.replace(/<!-- -->/g, "").replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");
  const [grid, statements, ratios] = html.map(text);
  return { grid, statements, ratios, header: headerSourceText(stockSources(raw)) };
}

test("Yahoo kaynaklı hissede finansal tablo etiketi Yahoo'dur, KAP kaynak gösterilmez", () => {
  const p = printed(fixture({ data_source: "Yahoo" }));
  assert.equal(p.header, "Finansal tablolar: Yahoo Finance");
  assert.match(p.grid, /Kaynak: çeyreklik tablolar ve TTM: Yahoo Finance; yıllık tablolar: Yahoo Finance;/);
  assert.doesNotMatch(p.grid, /Kaynak: KAP|ham KAP|KAP kaynaklıdır|KAP verisindeki/);
  assert.match(p.statements, /Kaynak \(çeyreklik tablolar\): Yahoo Finance; KAP ile teyit edilmemiştir\./);
  assert.match(p.ratios, /finansal tablolar: Yahoo Finance/);
});

test("KAP kaynaklı hissede tablolar KAP, fiyat Yahoo yazar", () => {
  const p = printed(fixture({ data_source: "KAP", annual_source: "KAP" }));
  assert.equal(p.header, "Finansal tablolar: KAP");
  assert.match(p.grid, /TTM: KAP; yıllık tablolar: KAP; fiyat, piyasa değeri ve temettü verimi: Yahoo Finance\./);
  assert.match(p.statements, /KAP bilançosu/);
  assert.match(p.ratios, /fiyat: Yahoo Finance; finansal tablolar: KAP\)/);
});

test("karışık kaynak: çeyreklik KAP, yıllık Yahoo ayrı ayrı yazar", () => {
  const p = printed(fixture({ data_source: "KAP", annual_source: "Yahoo" }));
  assert.equal(p.header, "Finansal tablolar: KAP (yıllık tablolar: Yahoo Finance)");
  assert.match(p.grid, /TTM: KAP; yıllık tablolar: Yahoo Finance;/);
  assert.match(p.grid, /Kaynak \(yıllık tablolar\): Yahoo Finance\./);
  assert.match(p.ratios, /Yıllık tablo kaynağı: Yahoo Finance/);
});

test("KAP hissede yıllık kaynak kaydı yoksa yıllık tablo için KAP varsayılmaz", () => {
  const p = printed(fixture({ data_source: "KAP" }));
  assert.equal(p.header, "Finansal tablolar: KAP (yıllık tablolar: kaynak bilinmiyor)");
  assert.match(p.grid, /Kaynak \(yıllık tablolar\): kaynak bilinmiyor\./);
});

test("kaynak alanı olmayan veriye asla sabit kaynak adı basılmaz", () => {
  for (const extra of [{}, { data_source: "" }, { data_source: "bloomberg" }]) {
    const p = printed(fixture(extra));
    assert.equal(p.header, "Finansal tablolar: kaynak bilinmiyor");
    assert.match(p.grid, /TTM: kaynak bilinmiyor; yıllık tablolar: kaynak bilinmiyor; fiyat, piyasa değeri ve temettü verimi: kaynak bilinmiyor\./);
    assert.match(p.statements, /Kaynak \(çeyreklik tablolar\): kaynak bilinmiyor\./);
    assert.match(p.ratios, /finansal tablolar: kaynak bilinmiyor/);
    for (const part of [p.statements, p.ratios, footerSourceText(stockSources(extra))]) {
      assert.doesNotMatch(part, /Yahoo|KAP bilanço|: KAP\b/);
    }
    assert.doesNotMatch(p.grid, /Kaynak[^:]{0,40}: (KAP|Yahoo)/);
  }
  assert.equal(reportSourcesText([]), "kaynak bilinmiyor");
});

test("bileşenlerde sabit yazılmış ya da varsayılan kaynak adı yok", () => {
  const files = ["app", "components"].flatMap((d) =>
    readdirSync(join(SRC, d), { recursive: true }).filter((f) => f.endsWith(".tsx")).map((f) => join(SRC, d, f)),
  );
  const banned = [/Veri: (KAP|Yahoo)\b(?! bildirim| \()/, /Kaynak: (KAP|Yahoo)\b(?! bilanço)/, /\?\? "(KAP|Yahoo|TCMB)/, /source = "(KAP|Yahoo)/];
  // Tek kaynaklı bildirim sayfaları: veri yalnızca KAP bildiriminden üretilir.
  const allowed = ["piyasa/temettu-takvimi/page.tsx", "piyasa/geri-alimlar/page.tsx"];
  for (const f of files) {
    if (allowed.some((a) => f.replaceAll("\\", "/").endsWith(a))) continue;
    for (const re of banned) assert.doesNotMatch(readFileSync(f, "utf8"), re, `${f}: ${re}`);
  }
});

test("hisse sayfası başlık ve tablo etiketini veri dosyasından üretir", () => {
  const page = readFileSync(join(SRC, "app/hisse/[ticker]/page.tsx"), "utf8");
  assert.match(page, /headerSourceText\(stockSources\(stockRatios\)\)/);
  assert.match(page, /<FinancialStatements sources=\{stockSources\(stockRatios\)\}/);
});

test("oran kartı ve sayfa altı satırı rakamların gerçek esasını ve dönemini yazar", () => {
  const Y = { basis: "yillik", period: "2025-12-31" };
  const yearly = { basis: "yillik", period: "2025-12-31", flow_periods: { net_income: Y, revenue: Y }, annual_ratios: { pe: "2025-12-31" }, ratios: { pe: 6.5, pb: 1 }, ttm: { net_income: 2, revenue: 10 }, sector_median: { pe: 9, pb: 2 } };
  const p = printed(fixture(yearly));
  assert.match(p.ratios, /Yıllık · Aralık 2025 · tablolar TRY/);
  assert.match(p.ratios, /F\/K Yıllık · 2025 6,50x (?!.{0,40}med\. 9,00x)/); // son 12 aylık medyanla karşılaştırılmaz
  assert.match(p.ratios, /med\. 2,00x/);
  assert.match(p.grid, /Finansal tablo dönemi: Ara 2025 · Yıllık\./);
  assert.match(p.grid, /Dağıtım oranı \(Yıllık · 2025\)/);
  assert.doesNotMatch(p.grid.replaceAll("çeyreklik tablolar ve TTM", ""), /TTM/);
  assert.match(printed(fixture({})).ratios, /Son 12 ay · Eylül 2026 · tablolar TRY/); // eski TTM dosyası
  assert.match(printed(fixture({ basis: "yillik" })).ratios, /Yıllık · tablolar TRY/); // eski yıllık dosya: dönemi bilinmiyor
  assert.match(printed(fixture({})).grid, /Finansal tablo dönemi: Eyl 2026 · TTM\./);
});
