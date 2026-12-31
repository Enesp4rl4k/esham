import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { runScan, sectorStats, comparePairs, SCANS } from "./programmatic.ts";

const NOW = new Date().toISOString();
const row = (t, extra = {}) => ({ ticker: t, name: t, sector: "S", financial: false, price: 1, as_of: "2026-09-30", suspect: false,
  market_cap: 1e10, pe: 5, pb: 1, ev_ebitda: 4, roe: 20, net_margin: 10, dividend_yield: 3, net_debt_ebitda: 1, updated_at: NOW, ...extra });
const uni = (stocks) => ({ updated_at: NOW, count: stocks.length, sector_median: {}, stocks });

test("watch satırı tarama sonucuna girmez", () => {
  const sc = SCANS.find((s) => s.slug === "dusuk-fk");
  const rows = runScan(uni([row("A"), row("W", { watch: true })]), sc);
  assert.deepEqual(rows.map((r) => r.ticker), ["A"]);
});

test("watch satırı sektör medyanını etkilemez ama sayıda listelenir", () => {
  const st = sectorStats([row("A", { pe: 4 }), row("B", { pe: 6 }), row("C", { pe: 8 }), row("W", { pe: 1000, watch: true })]);
  assert.equal(st.count, 4);
  assert.equal(st.pe, 6);
});

test("watch satırı karşılaştırma havuzuna girmez ve ≥4 hisse şartına sayılmaz", () => {
  const four = ["A", "B", "C", "D"].map((t, i) => row(t, { market_cap: 1e10 - i }));
  assert.equal(comparePairs(uni([...four, row("W", { watch: true, market_cap: 9e12 })])).length, 6);
  const pairs = comparePairs(uni([row("A"), row("B"), row("C"), row("W", { watch: true })]));
  assert.equal(pairs.length, 0); // 3 normal + 1 watch: sektör 4 sayılmaz
});

test("StockTable watch rozetini gösterir", () => {
  const src = readFileSync(new URL("../components/StockTable.tsx", import.meta.url), "utf8");
  assert.match(src, /data-watch-row/);
});
