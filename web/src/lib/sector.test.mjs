import { test } from "node:test";
import assert from "node:assert/strict";
import { median, sectorPositions } from "./sector.ts";
import { medianEligible, round2, sectorMedian, sectorSummary } from "./programmatic.ts";

const mk = (ticker, o = {}) => ({
  ticker, name: ticker, sector: "S", financial: false, price: 1, as_of: "2026-09-30", suspect: false, updated_at: new Date().toISOString(),
  market_cap: 1e10, pe: null, pb: null, ev_ebitda: null, roe: null, net_margin: null, dividend_yield: null, net_debt_ebitda: null, ...o,
});

test("median: tek/çift sayıda eleman", () => {
  assert.equal(median([3, 1, 2]), 2);
  assert.equal(median([1, 2, 3, 4]), 2.5);
  assert.equal(median([]), null);
});

test("sıra: F/K'da düşük iyi, ROE'de yüksek iyi", () => {
  const all = [mk("A", { pe: 5, roe: 10 }), mk("B", { pe: 8, roe: 30 }), mk("C", { pe: 12, roe: 20 }), mk("D", { pe: 20, roe: 5 })];
  const a = sectorPositions(all[0], all);
  const pe = a.find((m) => m.def.key === "pe");
  const roe = a.find((m) => m.def.key === "roe");
  assert.equal(pe.rank, 1);   // en düşük F/K = 1.
  assert.equal(roe.rank, 3);  // 10 → 30 ve 20'nin altında
  assert.equal(pe.of, 4);
  assert.equal(pe.median, 10); // (8+12)/2
});

test("şüpheli hisseler istatistikten hariç; zarar eden (F/K null) için sıra yok", () => {
  const all = [mk("A", { pe: 5 }), mk("B", { pe: 8 }), mk("C", { pe: 12 }), mk("X", { pe: 0.5, suspect: true }), mk("L", { pe: null })];
  const pos = sectorPositions(all[0], all).find((m) => m.def.key === "pe");
  assert.equal(pos.of, 3);          // X sayılmaz, L'nin değeri yok
  assert.equal(pos.rank, 1);        // X (0.5) olsaydı 2. olurdu
  const loss = sectorPositions(all[4], all).find((m) => m.def.key === "pe");
  assert.equal(loss.value, null);
  assert.equal(loss.rank, null);
});

test("sektörde 3'ten az geçerli değer varsa medyan ve sıra yok", () => {
  const all = [mk("A", { pe: 5 }), mk("B", { pe: 8 })];
  const pos = sectorPositions(all[0], all).find((m) => m.def.key === "pe");
  assert.equal(pos.median, null);
  assert.equal(pos.rank, null);
});

test("finansal şirkette FD/FAVÖK ve Net borç/FAVÖK yok", () => {
  const bank = mk("B", { financial: true, pe: 5 });
  const keys = sectorPositions(bank, [bank]).map((m) => m.def.key);
  assert.ok(!keys.includes("ev_ebitda") && !keys.includes("net_debt_ebitda"));
});

test("konum 0-1 aralığına sıkıştırılır (uç değer çubuğu bozmaz)", () => {
  const all = [mk("A", { roe: 10 }), mk("B", { roe: 12 }), mk("C", { roe: 14 }), mk("D", { roe: 16 }), mk("E", { roe: 190 })];
  const e = sectorPositions(all[4], all).find((m) => m.def.key === "roe");
  assert.equal(e.pos, 1);
  const a = sectorPositions(all[0], all).find((m) => m.def.key === "roe");
  assert.ok(a.pos >= 0 && a.pos <= 1);
});

test("yıllık esaslı oran son 12 aylık medyana ve sıraya girmez, etiketiyle gösterilir", () => {
  const row = (ticker, pe, extra = {}) => ({ ticker, sector: "S", financial: false, updated_at: new Date().toISOString(), pe, pb: null, ev_ebitda: null, roe: null, net_margin: null, dividend_yield: null, net_debt_ebitda: null, ...extra });
  const y = row("Y", 1, { annual_ratios: { pe: "2025-12-31" } });
  const all = [row("A", 4), row("B", 6), row("C", 8), y];
  const pe = (s) => sectorPositions(s, all).find((m) => m.def.key === "pe");
  assert.deepEqual([pe(all[0]).median, pe(all[0]).rank, pe(all[0]).of, pe(all[0]).annual], [6, 1, 3, null]);
  assert.deepEqual([pe(y).value, pe(y).rank, pe(y).pos, pe(y).annual], [1, null, null, "Yıllık · 2025"]);
});

test("olağan dışı oran medyana ve sıraya girmez, değeri işaretiyle gösterilir", () => {
  const u = mk("U", { pe: 1, unusual_ratios: ["pe"] });
  const all = [mk("A", { pe: 4 }), mk("B", { pe: 6 }), mk("C", { pe: 8 }), u];
  const pe = (s) => sectorPositions(s, all).find((m) => m.def.key === "pe");
  assert.deepEqual([pe(all[0]).median, pe(all[0]).rank, pe(all[0]).of, pe(all[0]).unusual], [6, 1, 3, false]);
  assert.deepEqual([pe(u).value, pe(u).rank, pe(u).pos, pe(u).unusual], [1, null, null, true]);
});

test("medyan tek kuraldan: izleme pazarındaki ve bayat satır medyana, sıraya ve n'e girmez", () => {
  const NOW = Date.parse("2026-12-30T12:00:00Z");
  const at = (h) => new Date(NOW - h * 3600 * 1000).toISOString();
  const r = (ticker, pe, extra = {}) => mk(ticker, { pe, updated_at: at(1), ...extra });
  // /hisse/AFYON örneğinin küçültülmüşü: izleme pazarındaki satır dahil edilince medyan 10,72 yerine 23,32 çıkıyordu
  const all = [r("GOLTS", 5.51), r("LMKDC", 5.95), r("KLKIM", 10.72), r("KONYA", 36.55), r("ISVEA", 41), r("CMENT", 35.92, { watch: true }),
    r("OLD", 1, { updated_at: at(24 * 30) }), r("FLAG", 2, { stale: true }), r("AFYON", 29.19, { suspect: true })];
  const pe = sectorPositions(all.at(-1), all, NOW).find((m) => m.def.key === "pe");
  assert.deepEqual([pe.median, pe.of], [10.72, 5]);
  assert.deepEqual([sectorMedian(all, "pe", NOW).median, sectorMedian(all, "pe", NOW).n], [10.72, 5]);
  assert.deepEqual([sectorSummary(all, NOW).median.pe, sectorSummary(all, NOW).n.pe], [10.72, 5]);
  assert.equal(medianEligible(all[5], NOW), false);
  // medyana girmeyen hisse sıralanmaz ("5 hissede 4." çıkmaz); değeri ve sektör medyanı yine gösterilir
  assert.deepEqual([pe.rank, pe.value], [null, 29.19]);
  const w = sectorPositions(all[5], all, NOW).find((m) => m.def.key === "pe");
  assert.deepEqual([w.rank, w.median, w.of], [null, 10.72, 5]);
  assert.equal(sectorPositions(all[2], all, NOW).find((m) => m.def.key === "pe").rank, 3);
});

test("medyan bot gibi 2 ondalığa yuvarlanır; 3'ten az değerde anahtar hiç yok", () => {
  const NOW = Date.parse("2026-12-30T12:00:00Z");
  const r = (ticker, o) => mk(ticker, { updated_at: new Date(NOW).toISOString(), ...o });
  const all = [r("A", { pe: 1.001, pb: 1 }), r("B", { pe: 2.006, pb: 2 }), r("C", { pe: 3.337 }), r("D", { pe: 4.449 })];
  const s = sectorSummary(all, NOW);
  assert.equal(s.median.pe, 2.67); // (2.006 + 3.337) / 2 = 2.6715
  assert.equal("pb" in s.median, false);
  assert.equal(s.n.pb, 2);
  // Python round(x, 2) ile aynı sonuçlar (bot universe.json'a böyle yazar)
  assert.deepEqual([2.465, 7.225, 16.395, -0.445, -0.755, 0.125, 0.375, 2.675, 1.005, 10.72].map(round2), [2.46, 7.22, 16.39, -0.45, -0.76, 0.12, 0.38, 2.67, 1.0, 10.72]);
});
