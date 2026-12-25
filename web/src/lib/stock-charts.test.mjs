import test from "node:test";
import assert from "node:assert/strict";
import { pctChange, changeRow, changeCell, ppChange, periodRefs, periodChanges, bandTipRows, diffLine, quarterlySection, annualSection, normalizeStock } from "./stock-page.ts";

// Yalnızca küçük, elle yazılmış sentetik veri: canlı veri dosyaları okunmaz.
const money = (v) => `${v} TL`;

test("pctChange: pozitif tabanda yüzde, işaret güvenli", () => {
  const c = pctChange(120, 100);
  assert.equal(Math.round(c.pct * 100) / 100, 20);
  assert.equal(changeRow(c), "▲ +%20,0");
  assert.equal(changeRow(pctChange(90, 100)), "▼ −%10,0");
  assert.equal(changeRow(pctChange(0, 100)), "▼ −%100,0");
});

test("pctChange: taban ≤ 0 veya null → yüzde yok, neden yazılı", () => {
  assert.equal(pctChange(-3, -5).why, "önceki dönem ≤ 0");
  assert.equal(pctChange(4, 0).why, "önceki dönem ≤ 0");
  assert.equal(changeRow(pctChange(4, 0)), "—");
  assert.equal(pctChange(4, null).pct, null);
  assert.equal(pctChange(null, 4).pct, null);
  assert.equal(changeCell(null), "—");
});

test("pctChange: kâr↔zarar sözcükle anlatılır, yüzde üretilmez", () => {
  assert.equal(pctChange(-2, 5, "profit").words, "kârdan zarara");
  assert.equal(pctChange(3, -5, "profit").words, "zarardan kâra");
  assert.equal(pctChange(-2, 5, "flow").words, "pozitiften negatife");
  assert.equal(pctChange(3, -5, "flow").words, "negatiften pozitife");
  assert.equal(pctChange(-2, 5, "profit").pct, null);
  assert.equal(changeCell(pctChange(-2, 5, "profit")), "kârdan zarara");
});

test("changeRow: dar alan seviyeleri işareti korur", () => {
  const c = pctChange(1234, 100); // +%1.134,0
  assert.equal(changeRow(c, 0), "▲ +%1.134,0");
  assert.equal(changeRow(c, 1), "▲ +%1.134");
  assert.equal(changeRow(c, 2), "+%1.134");
  assert.equal(changeRow(pctChange(50, 100), 2), `−%50`);
});

test("ppChange: oran değişimi puan olarak", () => {
  assert.equal(ppChange(25.5, 24.3).text, "▲ +1,2 puan");
  assert.equal(ppChange(10, 12.5).text, "▼ −2,5 puan");
  assert.equal(ppChange(10, null).text, null);
  assert.equal(ppChange(10, 10).dir, 0);
});

test("periodRefs: yıl ve çeyrek referansları etiketten", () => {
  const y = periodRefs(["2023", "2024", "2025"], "year");
  assert.equal(y[2].yoy.idx, 1);
  assert.equal(y[0].yoy.idx, null);
  assert.equal(y[0].yoy.label, "2022");
  const q = periodRefs(["2025/6", "2025/9", "2025/12", "2026/3", "2026/6", "2026/9"], "quarter");
  assert.equal(q[4].yoy.idx, 0); // 2026/6 ← 2025/6
  assert.equal(q[5].yoy.idx, 1);
  assert.equal(q[3].qoq.idx, 2); // 2026/3 ← 2025/12 (yıl sınırı)
  assert.equal(q[0].qoq.idx, null);
  assert.equal(q[0].qoq.label, "2025/3");
});

test("periodChanges: çeyreklik seri, yıllık = growth_pct ile uyumlu, çeyreklik hesaplanır", () => {
  const labels = ["2025/6", "2025/9", "2025/12", "2026/3", "2026/6", "2026/9"];
  const vals = [100, 110, 120, 90, 125, 132];
  const dataYoy = [null, null, null, null, 25, 20]; // 125/100, 132/110 → %25, %20
  const r = periodChanges({ labels, vals, mode: "quarter", kind: "flow", money, dataYoy });
  assert.deepEqual(r.discrepancies, []);
  assert.equal(r.chg[4].yoy.pct, 25);
  assert.equal(r.chg[5].yoy.pct, 20);
  assert.equal(r.chg[0].yoy.pct, null); // 2024/6 bu seride yok
  assert.equal(r.chg[0].qoq.pct, null);
  assert.equal(Math.round(r.chg[1].qoq.pct * 10) / 10, 10);
  assert.equal(Math.round(r.chg[3].qoq.pct * 10) / 10, -25);
  assert.ok(r.lines[4][0].includes("Geçen yılın aynı çeyreği (2025/6: 100 TL): ▲ +%25,0"));
  assert.ok(r.lines[4][1].startsWith("Önceki çeyrek (2026/3: 90 TL): ▲ +%38,9"));
  assert.ok(r.lines[0][0].includes("— (karşılaştırma dönemi bu seride yok)"));
});

test("periodChanges: veri ile hesap ayrışırsa veri korunur ve fark raporlanır", () => {
  const r = periodChanges({ labels: ["2024", "2025"], vals: [100, 130], mode: "year", kind: "flow", money, dataYoy: [null, 31.5] });
  assert.equal(r.chg[1].yoy.pct, 31.5);
  assert.equal(r.discrepancies.length, 1);
  assert.ok(Math.abs(r.discrepancies[0].computed - 30) < 1e-9);
  // yuvarlama farkı sayılmaz
  const ok = periodChanges({ labels: ["2024", "2025"], vals: [3, 4], mode: "year", kind: "flow", money, dataYoy: [null, 33.33] });
  assert.deepEqual(ok.discrepancies, []);
});

test("periodChanges: tabanı seride olmayan ama veride growth_pct olan dönem etiketlenir", () => {
  const r = periodChanges({ labels: ["2026/6"], vals: [125], mode: "quarter", kind: "flow", money, dataYoy: [25.83] });
  assert.equal(r.chg[0].yoy.pct, 25.83);
  assert.equal(r.chg[0].yoy.fromData, true);
  assert.ok(r.lines[0][0].includes("veri dosyasındaki growth_pct"));
});

test("periodChanges: taban değeri null ama veride growth_pct var → veri değeri etiketli gösterilir", () => {
  const r = periodChanges({ labels: ["2025", "2026"], vals: [null, 120], mode: "year", kind: "flow", money, dataYoy: [null, 45.74] });
  assert.equal(r.chg[1].yoy.pct, 45.74);
  assert.equal(r.chg[1].yoy.fromData, true);
});

test("periodChanges: zarar tabanı ve işaret değişimi (growth_pct olsa bile yüzde gösterilmez)", () => {
  const r = periodChanges({ labels: ["2023", "2024", "2025"], vals: [100, -2200, -800], mode: "year", kind: "profit", money, dataYoy: [null, -2300, null] });
  assert.equal(r.chg[1].yoy.pct, null);
  assert.equal(r.chg[1].yoy.words, "kârdan zarara");
  assert.equal(r.chg[2].yoy.pct, null);
  assert.equal(r.chg[2].yoy.why, "önceki dönem ≤ 0");
  assert.ok(r.lines[2][0].includes("— (önceki dönem ≤ 0)"));
});

test("diffLine: oran serisinde önceki yıla fark (yüzde değil)", () => {
  assert.equal(diffLine("Fark", ["2024", "2025"], [2, 2.5], 1, "×"), "Fark (2024: 2,0×): ▲ +0,50×");
  assert.ok(diffLine("Fark", ["2024", "2025"], [2, null], 1, "×").includes("veri yok"));
  assert.ok(diffLine("Fark", ["2024", "2025"], [2, 3], 0, "×").includes("bu seride yok"));
});

test("bandTipRows: medyana göre konum", () => {
  const t = bandTipRows("F/K", "2026-03-06", 12, 10);
  assert.equal(t.title, "6 Mar 2026 haftası");
  assert.equal(t.rows[0], "F/K: 12,0");
  assert.ok(t.rows[1].includes("medyanın %20,0 üstünde"));
  assert.ok(bandTipRows("F/K", "2026-03-06", 8, 10).rows[1].includes("%20,0 altında"));
  assert.ok(bandTipRows("F/K", "2026-03-06", 8, 0).rows[1].startsWith("Medyana göre: —"));
});

test("quarterlySection / annualSection: sentetik kayıtta satırlar ve ipucu satırları oluşur", () => {
  const gp = (rows) => rows.map(([date, value, growth_pct]) => ({ date, value, growth_pct }));
  const d = normalizeStock({
    ticker: "TST", currency: "TRY", sector: "X",
    growth: {
      quarterly_revenue_yoy: gp([["2025-06-30", 100, null], ["2025-09-30", 110, null], ["2025-12-31", 120, null], ["2026-03-31", 90, null], ["2026-06-30", 125, 25], ["2026-09-30", 132, 20]]),
      quarterly_net_income_yoy: gp([["2025-06-30", 5, null], ["2025-09-30", -3, null], ["2025-12-31", 2, null], ["2026-03-31", 4, null], ["2026-06-30", -1, null], ["2026-09-30", 6, null]]),
      annual_revenue: gp([["2023-12-31", 80, null], ["2024-12-31", 100, 25], ["2025-12-31", 130, 30]]),
      annual_net_income: gp([["2023-12-31", 10, null], ["2024-12-31", -4, -140], ["2025-12-31", -2, null]]),
    },
    quarterly_history: [{ date: "2025-06-30", ebitda_margin: 10 }, { date: "2026-06-30", ebitda_margin: 20 }],
  });
  const q = quarterlySection(d);
  assert.equal(q.revenue.length, 6);
  assert.equal(q.revenue[4].chg.yoy.pct, 25);
  assert.equal(q.revenue[4].lines.length, 2);
  assert.equal(q.netIncome[4].chg.yoy.words, "kârdan zarara"); // 5 → −1
  assert.equal(q.netIncome[5].chg.qoq.words, "zarardan kâra"); // −1 → 6
  assert.equal(q.ebitda[4].v, 25); // 125 × %20
  assert.equal(q.ebitda[4].chg.yoy.pct, 150); // 25 vs 100 × %10 = 10
  assert.ok(q.ebitda[4].formula.startsWith("hesaplanan:"));
  const a = annualSection(d);
  assert.equal(a.revenue[2].chg.yoy.pct, 30);
  assert.equal(a.netIncome[1].chg.yoy.words, "kârdan zarara"); // growth_pct −140 olsa da yüzde yazılmaz
  assert.equal(a.netIncome[2].chg.yoy.why, "önceki dönem ≤ 0");
  assert.equal(a.revenue[0].chg.yoy.pct, null);
});
