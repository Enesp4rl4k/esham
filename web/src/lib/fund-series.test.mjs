import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  seriesFor, aumView, flowItems, investorView, pickEvenly, moveVs, unitFor, fmtAmount, fmtExactTl, pointLabel, longDate, hasValues,
  MIN_INVESTOR_POINTS,
} from "./fund-series.ts";

// Dondurulmuş fikstür; saatten ve canlı veriden bağımsız (tüm "şimdi" değerleri serinin kendi son noktasıdır).
const doc = JSON.parse(readFileSync(new URL("./__fixtures__/fund-series/series.json", import.meta.url), "utf-8"));

test("seriesFor: bilinmeyen fon ve bozuk eksen null", () => {
  assert.equal(seriesFor(doc, "ZZZ"), null);
  assert.equal(seriesFor(null, "AAA"), null);
  assert.equal(seriesFor({ dates: ["bozuk"], funds: { AAA: {} } }, "AAA"), null);
  assert.equal(seriesFor({ dates: [], funds: {} }, "AAA"), null);
});

test("seriesFor: diziler tarih eksenine hizalanır, sayı olmayanlar null olur", () => {
  const s = seriesFor({ dates: ["2026-01-31", "2026-02-28", "2026-03-31"], funds: { X: { aum: [1, "a"], shares: [NaN, 2, 3], investors_hist: [["x", 1], ["2026-01-01", 5]] } } }, "X");
  assert.deepEqual(s.aum, [1, null, null]);
  assert.deepEqual(s.shares, [null, 2, 3]);
  assert.deepEqual(s.flow, [null, null, null]);
  assert.deepEqual(s.investors_hist, [["2026-01-01", 5]]);
});

test("etiketler: ay sonu 'Ara 25', ay içi son nokta '11 Ara'", () => {
  assert.equal(pointLabel("2025-12-31"), "Ara 25");
  assert.equal(pointLabel("2026-02-28"), "Şub 26");
  assert.equal(pointLabel("2026-12-11"), "11 Ara");
  assert.equal(longDate("2025-12-31"), "31 Aralık 2025");
});

test("birim ve tutar biçimi: Mr/Mn, işaret U+2212, ondalık virgül", () => {
  assert.deepEqual(unitFor([1.2e11, null]), { div: 1e9, label: "Mr ₺" });
  assert.equal(unitFor([5e7]).label, "Mn ₺");
  assert.equal(unitFor([null, null]).label, "₺");
  const u = unitFor([5e9]);
  assert.equal(fmtAmount(-5.55e9, u, true), "−5,55 Mr ₺");
  assert.equal(fmtAmount(3.4e9, u, true), "+3,40 Mr ₺");
  assert.equal(fmtAmount(3.4e9, u), "3,40 Mr ₺");
  assert.equal(fmtExactTl(-1234567, true), "−1.234.567 ₺");
});

test("aumView: güncel değer son dolu nokta; 1 ay / 1 yıl değişimi en yakın saklı tarihle ve tarihi yazılı", () => {
  const v = aumView(seriesFor(doc, "AAA"));
  assert.deepEqual(v.current, { value: 160e9, date: "2026-12-11" });
  const [m1, y1] = v.moves;
  // 11 Ara − 30 gün = 11 Kas; en yakın saklı nokta 31 Eki (11 gün) — 30 Kas (19 gün) değil
  assert.equal(m1.basis, "31 Ekim 2026 ile");
  assert.ok(Math.abs(m1.pct - (160 / 150 - 1) * 100) < 1e-9);
  assert.equal(y1.basis, "31 Aralık 2025 ile");
  assert.ok(Math.abs(y1.pct - (160 / 100 - 1) * 100) < 1e-9);
});

test("aumView: boş (null) nokta enterpole edilmez; adım değişimi null olur", () => {
  const v = aumView(seriesFor(doc, "AAA"));
  assert.equal(v.vals[5], null);
  assert.equal(v.step[0], null);
  assert.equal(v.step[5], null);
  assert.equal(v.step[6], null); // önceki nokta boş → karşılaştırma yok, atlayıp başka noktaya bakılmaz
  assert.ok(Math.abs(v.step[1] - 5) < 1e-9);
});

test("aumView: tamamen boş fon için null (bölüm gizlenir)", () => {
  assert.equal(aumView(seriesFor(doc, "CCC")), null);
});

test("moveVs: yeterince yakın nokta yoksa gerekçeli boş", () => {
  const r = moveVs(["2026-11-30", "2026-12-11"], [1, 2], 365, 35, "1 yıl");
  assert.equal(r.pct, null);
  assert.match(r.why, /nokta yok/);
  assert.equal(moveVs(["2026-11-30"], [null], 30, 16, "1 ay").pct, null);
  assert.equal(moveVs(["2026-10-31", "2026-12-11"], [0, 5], 30, 16, "1 ay").why, "önceki değer ≤ 0");
});

test("flowItems: ilk nokta atlanır, işaret doğru (giriş +, çıkış −), eksik fiyat null kalır, son ay kısmi", () => {
  const items = flowItems(seriesFor(doc, "AAA"));
  assert.equal(items.length, 12);
  assert.equal(items[0].date, "2026-01-31");
  assert.equal(items[0].v, (1010 - 1000) * 11);
  const mart = items.find((i) => i.date === "2026-03-31");
  assert.equal(mart.v, -5e9);
  assert.ok(mart.v < 0);
  assert.equal(items.find((i) => i.date === "2026-05-31").v, null); // pay adedi boş
  assert.equal(items.find((i) => i.date === "2026-06-30").v, null); // önceki ayın payı boş
  const last = items[items.length - 1];
  assert.equal(last.v, null);
  assert.equal(last.partial, true);
  assert.equal(last.label, "11 Ara");
  assert.equal(items[0].partial, false);
});

test("flowItems: akış hiç yoksa (fiyatsız fon) boş liste → bölüm gizlenir", () => {
  assert.deepEqual(flowItems(seriesFor(doc, "BBB")), []);
  assert.deepEqual(flowItems(seriesFor(doc, "CCC")), []);
  assert.equal(hasValues(seriesFor(doc, "BBB").flow), false);
});

test("investorView: < 5 nokta → grafik yok (birikiyor); ≥ 5 → grafik; güncel değer ayrıntıdan", () => {
  const few = investorView(seriesFor(doc, "BBB"), 60);
  assert.equal(few.chart, null);
  assert.equal(few.points, 2);
  assert.deepEqual(few.current, { n: 60, date: "" });
  const many = investorView(seriesFor(doc, "AAA"), 1050);
  assert.equal(many.points, 7);
  assert.ok(many.points >= MIN_INVESTOR_POINTS);
  assert.deepEqual(many.chart.vals, [1000, 1010, 1020, 1015, 1030, 1040, 1050]);
  assert.equal(many.chart.labels[0], "1 Kas");
  assert.deepEqual(many.current, { n: 1050, date: "2026-12-01" });
});

test("investorView: seri yok → yalnızca ayrıntıdaki sayı; ikisi de yoksa null", () => {
  assert.deepEqual(investorView(null, 321), { current: { n: 321, date: "" }, chart: null, points: 0 });
  assert.equal(investorView(null, null).current, null);
  assert.equal(investorView(null, undefined).current, null);
});

test("pickEvenly: gerçek noktalar, ilk ve son korunur, üst sınır", () => {
  const a = Array.from({ length: 100 }, (_, i) => i);
  const p = pickEvenly(a, 12);
  assert.equal(p.length, 12);
  assert.equal(p[0], 0);
  assert.equal(p[11], 99);
  assert.ok(p.every((x) => a.includes(x)));
  assert.deepEqual(pickEvenly([1, 2, 3], 12), [1, 2, 3]);
});
