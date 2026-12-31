import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { sectorSummary } from "./programmatic.ts";
import {
  splitSegments, isBank, financeNoun, SHARES_NOTE, num, pct, spct, ratio, money, dmy, normalizeStock, normalizePrices, quarterlySection, annualSection, multiples, yields, margins, capitalReturns,
  debt, cashQuality, workingCapital, dividends, flowTag, ratioTag, periodText, annualText, latestBuybackPrograms, checklist, HOLDING_CASH_NOTE, historicalBand, fiscalYearAsOf, addDays, sparkline, hasValues,
} from "./stock-page.ts";

// Değer doğrulayan testler DONDURULMUŞ fikstürlere bakar (d6a69e7e anındaki veri). Canlı veri dizini her gün değişir ve
// yayın kapısı bu testleri her raporda çalıştırır: canlı dosyadan kesin değer beklemek ilk hisse yenilemesinde yayını kırar.
// Canlı veriyi YALNIZCA "tüm hisselerde hata/NaN yok" gibi değerden bağımsız süpürme testleri okur (live* adlı yardımcılar).
const FIX = new URL("./__fixtures__/stock-page/", import.meta.url);
const LIVE = new URL("../../public/data/", import.meta.url);
const readFrom = (base) => (p) => JSON.parse(readFileSync(new URL(p, base), "utf-8"));
const read = readFrom(FIX);
const readLive = readFrom(LIVE);
const stock = (t) => normalizeStock(read(`stocks/${t}.json`));
const prices = (t) => normalizePrices(read(`prices/${t}.json`));
const universe = read("universe.json");
const DIV = read("kap-dividends.json");
const BUY = read("kap-buybacks.json");
const med = (d) => universe.sector_median[d.sector];
const liveStock = (t) => normalizeStock(readLive(`stocks/${t}.json`));
const livePrices = (t) => normalizePrices(readLive(`prices/${t}.json`));
const liveUniverse = readLive("universe.json");
const LIVE_DIV = readLive("kap-dividends.json");
const LIVE_BUY = readLive("kap-buybacks.json");
const liveMed = (d) => liveUniverse.sector_median[d.sector];
const labels = (items) => items.map((i) => i.label);
const money1 = (items) => items.map((i) => (i.v === null ? null : money(i.v)));

// ---------------------------------------------------------------- biçimleme
test("Türkçe sayı biçimi: binlik nokta, ondalık virgül, U+2212 eksi, sondaki sıfır atılır", () => {
  assert.equal(num(1234.5), "1.234,5");
  assert.equal(num(4861655783, 0), "4.861.655.783");
  assert.equal(num(0.425, 4), "0,425");
  assert.equal(num(-20.3, 1, 1), "−20,3");
  assert.equal(num(-0.001, 2), "0"); // eksi, hiç anlamlı rakam kalmadıysa yazılmaz
  assert.equal(num(null), null);
  assert.equal(num(NaN), null);
  assert.equal(pct(7.98, 2), "%7,98");
  assert.equal(pct(1.5, 2), "%1,50");
  assert.equal(spct(15.3), "+%15,3");
  assert.equal(spct(-12), "−%12,0");
  assert.equal(ratio(4.8), "4,8");
  assert.equal(ratio(13.03), "13,03");
  assert.equal(ratio(0.595, 3), "0,595");
  assert.equal(money(17.8e9), "17,8 mr");
  assert.equal(money(102.5e6), "102,5 mn");
  assert.equal(money(-20.3e9), "−20,3 mr");
  assert.equal(money(2.5e12), "2,50 tn");
  assert.equal(money(950), "950");
  assert.equal(dmy("2026-12-07"), "7 Ara 2026");
  assert.equal(dmy(null), "—");
});

// ---------------------------------------------------------------- OYAKC (referans: tam veri, sanayi)
test("OYAKC: çeyreklik/yıllık seriler taslaktaki değerlerle aynı", () => {
  const d = stock("OYAKC");
  const q = quarterlySection(d);
  assert.deepEqual(labels(q.revenue), ["2025/6", "2025/9", "2025/12", "2026/3", "2026/6", "2026/9"]);
  assert.deepEqual(money1(q.revenue), ["12,4 mr", "15,4 mr", "16,0 mr", "10,7 mr", "15,6 mr", "17,8 mr"]);
  assert.deepEqual(q.revenue.slice(-2).map((i) => i.sub), ["▲ +%25,8", "▲ +%15,3"]);
  assert.deepEqual(money1(q.ebitda), [null, "5,1 mr", "4,0 mr", "2,6 mr", "4,0 mr", "5,8 mr"]); // 2025/6 marj yok → veri yok, sıfır değil
  assert.match(q.ebitda[1].tip, /^hesaplanan: FAVÖK marjı %33,41 × satışlar/);
  assert.deepEqual(money1(q.netIncome), ["2,6 mr", "3,4 mr", "1,5 mr", "102,5 mn", "2,1 mr", "3,0 mr"]);
  assert.deepEqual(q.netIncome.slice(-2).map((i) => i.sub), ["▼ −%18,6", "▼ −%12,0"]);
  const a = annualSection(d);
  assert.deepEqual(labels(a.revenue), ["2021", "2022", "2023", "2024", "2025"]);
  assert.deepEqual(money1(a.revenue), [null, "26,3 mr", "44,3 mr", "58,2 mr", "56,5 mr"]);
  assert.deepEqual(a.revenue.map((i) => i.sub), [null, null, "▲ +%68,5", "▲ +%31,2", "▼ −%2,8"]);
  assert.equal(pct(a.cagr), "%29,0");
});

test("OYAKC: çarpanlar sektör medyanıyla; medyanı olmayan çarpan yalnız şirket değeri", () => {
  const d = stock("OYAKC");
  const m = Object.fromEntries(multiples(d, med(d)).map((r) => [r.name, r]));
  assert.deepEqual(Object.keys(m), ["F/K", "PD/DD", "FD/FAVÖK", "FD/Satış", "F/Satış"]);
  assert.equal(ratio(m["F/K"].value), "13,03");
  assert.equal(m["F/K"].statement, "sektör medyanının %43,0 altında");
  assert.equal(m["PD/DD"].statement, "sektör medyanının %7,2 üstünde");
  assert.equal(m["FD/FAVÖK"].statement, "sektör medyanının %14,1 altında");
  assert.equal(m["FD/Satış"].hasMedian, false);
  assert.equal(m["FD/Satış"].statement, null);
  for (const r of Object.values(m)) assert.ok(r.barFrac > 0 && r.barFrac <= 1 / 1.18 + 1e-9);
});

test("OYAKC: getiri, kârlılık, DuPont, borç, nakit, işletme sermayesi, temettü", () => {
  const d = stock("OYAKC");
  const y = yields(d);
  // verim 0 görünüp TTM'de temettü ödemesi varsa (OYAKC %72,6 dağıtım) 0 olgu değildir: "veri yok"
  assert.deepEqual(y.items.map((i) => pct(i.v, 2)), ["%7,67", "%2,71", null]);
  assert.match(y.note, /verim satırı yok/);
  assert.equal(y.fcfOmitted, null);
  const mg = margins(d);
  assert.deepEqual(mg.yearLabels, ["2022", "2023", "2024", "2025"]);
  assert.deepEqual(mg.yearSeries.map((s) => s.name), ["Brüt marj", "FAVÖK marjı", "Net marj"]);
  assert.deepEqual(mg.yearSeries[0].vals.map((v) => num(v, 1)), ["24,5", "30,2", "28,4", "26,7"]);
  assert.deepEqual(mg.quarterSeries[1].vals.map((v) => (v === null ? null : num(v, 1))), [null, "33,4", "24,9", "24", "25,9", "32,5"]); // boş çeyrek null, interpolasyon yok
  assert.deepEqual(mg.missing, []);
  const c = capitalReturns(d);
  assert.deepEqual(c.bars.map((b) => pct(b.v, 2)), ["%7,98", "%6,59", "%11,31"]);
  assert.equal(pct(c.dupont.netMargin, 2), "%11,08");
  assert.equal(ratio(c.dupont.assetTurnover), "0,59");
  assert.equal(ratio(c.dupont.leverage), "1,21");
  assert.equal(pct(c.dupont.roe, 2), "%7,98");
  const db = debt(d);
  assert.deepEqual(db.tiles.map((t) => t.v), ["net nakit 8,2 mr TL", "21,91×", "0,02", "2,7", "2,01"]);
  assert.deepEqual(db.netDebtBars.map((b) => b.label), ["2022", "2023", "2024", "2025", "TTM"]);
  assert.deepEqual(db.netDebtBars.map((b) => ratio(b.v)), ["−0,1", "−0,33", "−0,58", "−0,68", "−0,5"]);
  const cq = cashQuality(d);
  assert.deepEqual(cq.labels, ["2022", "2023", "2024", "2025", "TTM"]);
  assert.deepEqual(money1(cq.netIncome), ["8,8 mr", "11,7 mr", "9,4 mr", "8,8 mr", "6,7 mr"]);
  assert.deepEqual(money1(cq.cfo), ["3,0 mr", "7,9 mr", "12,2 mr", "10,2 mr", "9,3 mr"]);
  assert.deepEqual(money1(cq.fcf), ["1,6 mr", "5,4 mr", "2,1 mr", "3,2 mr", "2,4 mr"]);
  assert.deepEqual(cq.chips.map((c2) => c2.value), ["0,35×", "0,68×", "1,3×", "1,17×", "1,4×"]);
  const w = workingCapital(d);
  assert.deepEqual(w.rows.map((r) => num(r.days, 0)), ["83", "87", "65"]);
  assert.equal(num(w.cycle, 0), "105");
  const dv = dividends(d, DIV);
  assert.equal(dv.hasKap, true);
  assert.equal(dv.latest.disclosureIndex, "1705722");
  assert.deepEqual(money1(dv.bars), [null, null, null, null, "4,8 mr"]);
  assert.equal(pct(dv.payoutRatio, 1), "%72,6");
  assert.equal(latestBuybackPrograms(BUY, "OYAKC").status, "none");
});

test("OYAKC: kontrol listesi 6 / 9", () => {
  const c = checklist(stock("OYAKC"));
  assert.equal(c.items.length, 9);
  assert.equal(`${c.passed} / ${c.measured}`, "6 / 9");
  assert.equal(c.unmeasured, 0);
  assert.deepEqual(c.items.map((i) => i.ok), [true, true, true, false, true, true, true, false, false]);
  assert.equal(c.items[0].detail, "TTM net kâr: 6,7 mr TL  ·  eşik: 0 TL");
  assert.equal(c.items[6].detail, "TTM pay: 4.861.655.783  ·  2025 pay: 4.861.655.783");
  assert.equal(c.fyYear, "2025");
});

// ---------------------------------------------------------------- GARAN (banka)
test("GARAN: banka kipi — FAVÖK/FD/brüt marj/işletme sermayesi yok, hasılat adı, 4 / 5 madde", () => {
  const d = stock("GARAN");
  assert.equal(d.financial, true);
  const q = quarterlySection(d);
  assert.equal(q.ebitda, null);
  assert.deepEqual(money1(q.revenue), [null, "97,3 mr", "117,2 mr", "132,1 mr", "123,3 mr", "136,6 mr"]);
  assert.match(q.revenue[5].tip, /^Hasılat · 2026\/9/);
  assert.deepEqual(multiples(d, med(d)).map((r) => r.name), ["F/K", "PD/DD"]);
  const y = yields(d);
  assert.deepEqual(y.items.map((i) => i.label), ["Kazanç verimi", "Temettü verimi"]);
  assert.equal(y.fcfOmitted, "bank");
  assert.match(y.note, /bankalar için uygulanmaz/);
  assert.deepEqual(margins(d).yearSeries.map((s) => s.name), ["Net marj"]);
  assert.deepEqual(capitalReturns(d).bars.map((b) => b.label), ["ROE", "ROA"]);
  const db = debt(d);
  assert.equal(db.bank, true);
  assert.equal(db.tiles[0].v, "%9,31");
  assert.equal(db.netDebtBars.length, 0);
  assert.equal(pct(capitalReturns(d).dupont.roe, 2), "%23,69");
  const c = checklist(d);
  assert.equal(`${c.passed} / ${c.measured}`, "4 / 5");
  assert.equal(c.unmeasured, 4);
  assert.deepEqual(c.items.filter((i) => i.label === "uygulanamaz").map((i) => i.title), ["İşletme nakit akışı pozitif", "İşletme nakit akışı > net kâr", "Cari oran yükseliyor", "Brüt marj yükseliyor"]);
});

test("GARAN: KAP temettü verisi yok → bar çizilmez; geri alım yalnız en son kümülatif bildirim", () => {
  const d = stock("GARAN");
  const dv = dividends(d, DIV);
  assert.equal(dv.hasKap, false);
  assert.equal(dv.bars, null);
  assert.equal(pct(dv.payoutRatio, 1), "%15,4"); // TTM oranı gerçek veri; KAP bildirimi olmasa da gösterilir
  const bb = latestBuybackPrograms(BUY, "GARAN");
  assert.equal(bb.status, "ok");
  assert.equal(bb.programs.length, 1);
  const p = bb.programs[0];
  assert.equal(p.noticeCount, 18);
  assert.equal(p.item.disclosureIndex, "1707016"); // 18 bildirimin en sonu (kümülatif)
  assert.equal(p.item.totalNominal, 37813557); // toplam DEĞİL: 18 bildirimin toplamı bunun çok üstünde olurdu
  assert.equal(num(p.usedPct, 1, 1), "49,2");
});

// ---------------------------------------------------------------- SAHOL (holding, en eksik veri)
test("SAHOL: holding — SNA verimi ve nakit kalitesi gösterilmez; eksik alanlar veri yok", () => {
  const d = stock("SAHOL");
  assert.equal(d.isHolding, true);
  const y = yields(d);
  assert.deepEqual(y.items.map((i) => i.label), ["Kazanç verimi", "Temettü verimi"]);
  assert.equal(y.fcfOmitted, "holding");
  assert.match(y.note, /holdingler için gösterilmez: konsolide nakit akışı finansal iştirakleri de içerir/);
  assert.doesNotMatch(JSON.stringify(y), /103/);
  assert.deepEqual(y.items.map((i) => pct(i.v, 2)), ["%14,77", "%1,85"]);
  const m = Object.fromEntries(multiples(d, med(d)).map((r) => [r.name, r]));
  assert.equal(m["FD/FAVÖK"].status, "nodata");
  assert.equal(m["PD/DD"].statement, "sektör medyanının %10,0 altında");
  assert.deepEqual(margins(d).missing, ["Brüt marj", "FAVÖK marjı"]);
  const db = debt(d);
  assert.deepEqual(db.tiles.map((t) => t.v), ["net nakit 25,7 mr TL", "veri yok", "1,6", "veri yok", "veri yok"]);
  assert.equal(hasValues(db.netDebtBars), false);
  assert.equal(workingCapital(d).missingCount, 2);
  assert.equal(workingCapital(d).cycle, null);
  const c = checklist(d);
  // holding: iki nakit akışı maddesi uygulanamaz, "ölçülebilen" sayıya girmez (mock'ta 5 / 7 idi)
  assert.deepEqual(c.items.filter((i) => i.label === "uygulanamaz").map((i) => i.title), ["İşletme nakit akışı pozitif", "İşletme nakit akışı > net kâr"]);
  assert.ok(c.items.filter((i) => i.label === "uygulanamaz").every((i) => i.ok === null && i.detail === HOLDING_CASH_NOTE));
  assert.equal(`${c.passed} / ${c.measured}`, "3 / 5");
  assert.equal(c.unmeasured, 4);
  assert.equal(c.items.find((i) => i.title === "Cari oran yükseliyor").label, "veri yok");
  const q = quarterlySection(d);
  assert.equal(hasValues(q.ebitda), false);
  assert.equal(q.revenue[0].v, null);
});

// ---------------------------------------------------------------- sentetik: tamamen boş ve negatif
test("tamamen boş / bozuk girdi hiçbir fonksiyonda hata fırlatmaz ve NaN üretmez", () => {
  for (const raw of [undefined, null, {}, [], "x", { ratios: "a", ttm: [1], annual: "q", growth: { annual_revenue: [{ date: "x" }, null] } }]) {
    const d = normalizeStock(raw);
    const out = [quarterlySection(d), annualSection(d), multiples(d, undefined), yields(d), margins(d), capitalReturns(d), debt(d), cashQuality(d), workingCapital(d),
      dividends(d, null), latestBuybackPrograms(null, "X"), checklist(d), historicalBand(d, []), historicalBand(d, undefined), sparkline(undefined)];
    assert.doesNotMatch(JSON.stringify(out), /NaN|Infinity|undefined/);
    assert.equal(checklist(d).measured, 0);
    assert.equal(historicalBand(d, []).status, "veri yok");
  }
  assert.deepEqual(normalizePrices([["2026-01-01", NaN], ["bozuk", 3], [null], ["2026-01-02", -1], ["2026-01-03", 5]]), [["2026-01-03", 5]]);
});

test("negatif değerler: negatif F/K çubuk çizmez, negatif net kâr oranı göstermez, eksi işareti U+2212", () => {
  const d = normalizeStock({
    basis: "TTM", sector: "X", financial: false, ratios: { pe: -5, pb: 0.8, roe: -3.2, fcf_yield: -4, dividend_yield: 0 },
    ttm: { net_income: -100, revenue: 1000, total_assets: 5000, equity: 2000, cfo: -50 },
    annual: [{ date: "2024-12-31", net_income: -200, cfo: 30, capex: -10 }, { date: "2025-12-31", net_income: 50, cfo: -20, capex: 5 }],
  });
  const m = multiples(d, { pe: 8, pb: 1 });
  assert.equal(m[0].status, "negative");
  assert.equal(m[1].status, "ok");
  const y = yields(d);
  assert.equal(y.items[0].v, null); // F/K ≤ 0 → kazanç verimi yok
  assert.equal(pct(y.items[1].v, 2), "−%4,00");
  const cq = cashQuality(d);
  assert.deepEqual(cq.chips.map((c) => c.value), [null, "−0,4×", null]); // net kâr ≤ 0 iken oran gösterilmez
  assert.equal(cq.fcf[0].v, 20); // CFO − |capex|: capex işareti kaynağa göre değişir
  assert.equal(cq.fcf[1].v, -25); // capex +5 → yine −|5|
  assert.equal(num(-0.4, 1, 1), "−0,4");
  const c = checklist(d);
  assert.equal(c.items[0].ok, false); // net kâr pozitif: sağlanmadı (veri var, ölçüldü)
  assert.equal(c.items[1].ok, false);
  assert.equal(capitalReturns(d).bars[0].v, -3.2);
});

// ---------------------------------------------------------------- geri alım: kümülatif bildirimler toplanmaz
const bb = (idx, nominal, last, extra = {}) => ({
  ticker: "T", name: "T", disclosureIndex: idx, sourceUrl: `https://kap/${idx}`, publishedAt: `${last}T10:00:00+03:00`, asOf: last, fetchedAt: "2026-12-05T00:00:00Z",
  boardDecisionDate: "2026-09-01", fundTotalTry: 1000, amountTry: nominal * 2, avgPrice: 2, totalNominal: nominal, firstTradeDate: "2026-09-02", lastTradeDate: last, ...extra,
});

test("geri alım: program başına yalnızca en son kümülatif bildirim; sıra karışık gelse de", () => {
  const doc = { items: [bb("3", 300, "2026-11-03"), bb("1", 100, "2026-11-01"), bb("2", 200, "2026-11-02"), bb("9", 50, "2026-12-01", { boardDecisionDate: "2026-11-20" })] };
  const r = latestBuybackPrograms(doc, "T");
  assert.equal(r.status, "ok");
  assert.deepEqual(r.programs.map((p) => [p.boardDecisionDate, p.item.totalNominal, p.noticeCount]), [["2026-09-01", 300, 3], ["2026-11-20", 50, 1]]);
  assert.equal(r.programs[0].usedPct, 60); // 600 / 1000
});

test("geri alım: kümülatiflik bozuksa ya da program tarihi belirsizse temiz çıkarılamaz (kart gizlenir)", () => {
  assert.equal(latestBuybackPrograms({ items: [bb("1", 300, "2026-11-03"), bb("2", 200, "2026-11-04")] }, "T").status, "ambiguous");
  assert.equal(latestBuybackPrograms({ items: [bb("1", 1, "2026-11-03", { boardDecisionDate: null }), bb("2", 2, "2026-11-04", { boardDecisionDate: null })] }, "T").status, "ambiguous");
  assert.equal(latestBuybackPrograms({ items: [bb("1", 1, "2026-11-03", { boardDecisionDate: null })] }, "T").status, "ok");
  assert.equal(latestBuybackPrograms({ items: [bb("1", 1, "2026-11-03")] }, "OTHER").status, "none");
  assert.equal(latestBuybackPrograms({ items: [] }, "T").status, "none");
});

test("geri alım: gerçek dosyada hiçbir hissede toplam, en son bildirimin toplamını aşmaz (tutarlılık)", () => {
  const tickers = [...new Set(LIVE_BUY.items.map((i) => i.ticker))];
  let ok = 0;
  for (const t of tickers) {
    const r = latestBuybackPrograms(LIVE_BUY, t);
    if (r.status !== "ok") continue;
    ok++;
    for (const p of r.programs) {
      const all = LIVE_BUY.items.filter((i) => i.ticker === t && (i.boardDecisionDate ?? null) === p.boardDecisionDate);
      assert.equal(p.item.totalNominal, Math.max(...all.map((i) => i.totalNominal)), t);
    }
  }
  assert.ok(ok >= tickers.length - 2, `${ok}/${tickers.length}`);
});

// ---------------------------------------------------------------- çarpanın kendi geçmişi: as-of mantığı
test("rapor gecikmesi: dönem sonu + 75 gün (artık yıl dahil) ve look-ahead yok", () => {
  assert.equal(addDays("2023-12-31", 75), "2024-03-15"); // 2024 artık yıl: 31 + 29 + 15
  assert.equal(addDays("2022-12-31", 75), "2023-03-16");
  const ys = [{ date: "2022-12-31", equity: 100, netIncome: 10 }, { date: "2023-12-31", equity: 200, netIncome: 40 }];
  assert.equal(fiscalYearAsOf(ys, "2023-03-15"), null); // 2022 raporu henüz kamuya açık değil
  assert.equal(fiscalYearAsOf(ys, "2023-03-16").date, "2022-12-31");
  assert.equal(fiscalYearAsOf(ys, "2024-03-14").date, "2022-12-31"); // 2023 raporuna bir gün var
  assert.equal(fiscalYearAsOf(ys, "2024-03-15").date, "2023-12-31");
  assert.equal(fiscalYearAsOf(ys, "2030-01-01").date, "2023-12-31");
  assert.equal(fiscalYearAsOf([...ys].reverse(), "2024-03-15").date, "2023-12-31"); // sıradan bağımsız
  assert.equal(fiscalYearAsOf(ys, "2024-03-15", 75, (y) => y.equity > 150).date, "2023-12-31");
  assert.equal(fiscalYearAsOf(ys, "2023-06-01", 75, (y) => y.equity > 150), null);
});

const weekly = (start, n, f) => Array.from({ length: n }, (_, i) => [addDays(start, i * 7), f(i)]);
const synth = (over = {}) => normalizeStock({
  ticker: "T", sector: "X", financial: false, currency: "TRY", ttm: { shares: 10 },
  annual: [
    { date: "2021-12-31", equity: 100, net_income: 10, shares: 10 },
    { date: "2022-12-31", equity: 200, net_income: 20, shares: 10 },
    { date: "2023-12-31", equity: 400, net_income: -5, shares: 10 },
    { date: "2024-12-31", equity: 800, net_income: 80, shares: 10 },
  ], ...over,
});

test("çarpan bandı: PD/DD ve F/K hesabı o tarihte açık rapora dayanır, sıçrama rapor gününde olur", () => {
  const px = weekly("2022-01-03", 200, () => 100); // sabit fiyat → değer yalnızca özkaynak/kâr değişiminden gelir
  const b = historicalBand(synth(), px, 75, 0);
  assert.equal(b.status, "ok");
  assert.equal(b.sharesSource, "ttm");
  const pb = b.series.find((s) => s.name === "PD/DD");
  const at = (series, date) => series.points.find((p) => p.date === date)?.value;
  const first = pb.points[0];
  assert.equal(first.date >= "2022-03-16", true); // 2021 raporu 2022-03-16'da açık
  assert.equal(first.value, (100 * 10) / 100); // 1000 / 100 özkaynak(2021)
  // 2022 raporu 2023-03-16'da açık: ondan önceki son hafta hâlâ 2021 özkaynağını kullanır
  const before = pb.points.filter((p) => p.date < "2023-03-16").pop();
  const after = pb.points.find((p) => p.date >= "2023-03-16");
  assert.equal(before.value, 10);
  assert.equal(after.value, 5);
  assert.equal(at(pb, before.date), 10);
  // F/K: 2023 net kârı < 0 → o yılın raporu açıkken hafta atlanır; 2024 raporu (2025-03-16) sonrası geri gelir
  const pe = b.series.find((s) => s.name === "F/K");
  const during = pe.points.filter((p) => p.date >= "2024-03-15" && p.date < "2025-03-16");
  assert.equal(during.length, 0);
  assert.equal(pe.points.find((p) => p.date >= "2025-03-16").value, (100 * 10) / 80);
  // aralık ve medyan
  assert.equal(pb.stats.min, Math.min(...pb.points.map((p) => p.value)));
  assert.equal(pb.stats.max, 10);
  assert.match(pb.sentence, /^Son yıllık tabloya göre bugünkü PD\/DD değeri \(.+\), son \d+,\d yılın \(\d+ hafta\) medyanının \(.+\) %\d+,\d (altında|üstünde)\.$/);
  assert.equal(pb.stats.weeks, pb.points.length);
  assert.match(b.note, /75 gün/);
  assert.match(b.note, /güncel pay adediyle hesaplanan; bedelli sermaye artırımı olan dönemlerde sapar/);
});

test("çarpan bandı: fiyat yeni rapordan önce olan hafta yeni özkaynağı kullanamaz (kasıtlı gelecek verisi)", () => {
  // 2024 özkaynağı çok büyük; yanlışlıkla erken kullanılırsa PD/DD düşerdi
  const px = weekly("2023-04-03", 120, () => 100);
  const pb = historicalBand(synth(), px, 75, 0).series.find((s) => s.name === "PD/DD");
  for (const p of pb.points) {
    const expectedEq = p.date >= "2025-03-16" ? 800 : p.date >= "2024-03-15" ? 400 : 200;
    assert.equal(p.value, 1000 / expectedEq, p.date);
  }
});

test("çarpan bandı: gizleme kuralları (özkaynaklı <2 yıl, <52 hafta, para birimi, pay adedi yok, ≤0 özkaynak)", () => {
  const px = weekly("2022-01-03", 200, () => 50);
  assert.equal(historicalBand(synth({ annual: [{ date: "2024-12-31", equity: 5 }] }), px).status, "veri yok");
  assert.equal(historicalBand(normalizeStock({ ...JSON.parse(JSON.stringify({ ttm: { shares: 10 }, annual: [{ date: "2022-12-31", equity: 1 }, { date: "2023-12-31", equity: 2 }] })) }), weekly("2022-01-03", 51, () => 5)).status, "veri yok");
  assert.equal(historicalBand(synth(), weekly("2022-01-03", 51, () => 5)).status, "veri yok");
  assert.equal(historicalBand(synth(), weekly("2022-01-03", 52 + 80, () => 5), 75, 0).status, "ok");
  assert.match(historicalBand(synth({ currency: "EUR" }), px).reason, /EUR/);
  const noShares = normalizeStock({ annual: [{ date: "2021-12-31", equity: 1 }, { date: "2022-12-31", equity: 2 }] });
  assert.match(historicalBand(noShares, px).reason, /pay adedi/);
  const neg = synth({ annual: [{ date: "2021-12-31", equity: -1, net_income: -1 }, { date: "2022-12-31", equity: -2, net_income: -2 }] });
  assert.equal(historicalBand(neg, px).status, "veri yok"); // özkaynak ≤ 0: PD/DD anlamsız, kâr ≤ 0: F/K atlanır
});

test("çarpan bandı: pay adedi ttm.shares yoksa son yıllık değerden gelir (kaynak etiketi 'annual')", () => {
  const d = synth({ ttm: {} });
  const b = historicalBand(d, weekly("2022-01-03", 200, () => 100), 75, 0);
  assert.equal(b.status, "ok");
  assert.equal(b.sharesSource, "annual");
});

test("çarpan bandı: gerçek veri (OYAKC, GARAN, SAHOL) — ilk nokta rapor gecikmesinden önce başlamaz", () => {
  for (const t of ["OYAKC", "GARAN", "SAHOL"]) {
    const d = stock(t);
    const b = historicalBand(d, prices(t));
    assert.equal(b.status, "ok", t);
    const firstYear = d.annual.find((a) => a.equity !== null && a.equity > 0).date;
    for (const s of b.series) {
      assert.ok(s.points[0].date >= addDays(firstYear, 75), `${t} ${s.name}`);
      assert.ok(s.stats.min <= s.stats.median && s.stats.median <= s.stats.max);
      assert.equal(s.points.every((p) => Number.isFinite(p.value) && p.value > 0), true);
    }
  }
});

// ---------------------------------------------------------------- evren genelinde dayanıklılık
test("evrendeki (canlı) tüm hisselerde tüm hesaplar hata vermez, NaN/Infinity/undefined üretmez", () => {
  let band = 0, kap = 0, total = 0;
  for (const s of liveUniverse.stocks) {
    total++;
    const d = liveStock(s.ticker);
    const px = livePrices(s.ticker);
    const out = [quarterlySection(d), annualSection(d), multiples(d, liveMed(d)), yields(d), margins(d), capitalReturns(d), debt(d), cashQuality(d), workingCapital(d),
      dividends(d, LIVE_DIV), latestBuybackPrograms(LIVE_BUY, s.ticker), checklist(d), historicalBand(d, px), sparkline(px)];
    const txt = JSON.stringify(out);
    assert.doesNotMatch(txt, /NaN|Infinity|undefined/, s.ticker);
    assert.equal(checklist(d).items.length, 9);
    if (historicalBand(d, px).status === "ok") band++;
    if (dividends(d, LIVE_DIV).hasKap) kap++;
    if (d.isHolding) assert.equal(yields(d).items.some((i) => i.label === "SNA verimi"), false, s.ticker);
  }
  assert.equal(total, liveUniverse.count ?? liveUniverse.stocks.length);
  assert.ok(band > 0, `bant ${band}/${total}`);
  assert.ok(kap > 0);
});

test("kontrol listesi: ölçülebilen madde sayısı toplam ile uyumlu", () => {
  for (const s of liveUniverse.stocks) {
    const c = checklist(liveStock(s.ticker));
    assert.equal(c.measured + c.unmeasured, 9, s.ticker);
    assert.ok(c.passed <= c.measured, s.ticker);
  }
});

test("TL dışı raporlayan (EUR) sentetik satır: hiçbir tutar etiketinde TL yok, birim para birimi", () => {
  const d = normalizeStock({
    basis: "TTM", ticker: "E", sector: "X", financial: false, currency: "EUR", fx_to_try: 50, price: 1000,
    ratios: { net_debt: -86840000, pe: 10, pb: 1, fcf: 5e6, fcf_yield: 3, dividend_yield: 1, market_cap: 1e11 },
    ttm: { net_income: 3e7, cfo: 5e7, revenue: 2e8, total_assets: 3e8, equity: 1e8, total_debt: 1e7, dividends_paid: -1e7, shares: 10 },
    annual: [
      { date: "2024-12-31", net_income: 2e7, cfo: 3e7, capex: -1e7, revenue: 1e8, total_assets: 2e8, total_debt: 2e7, equity: 9e7, dividends_paid: -5e6, shares: 10 },
      { date: "2025-12-31", net_income: 2.5e7, cfo: 4e7, capex: -1e7, revenue: 1.5e8, total_assets: 2.5e8, total_debt: 1.5e7, equity: 9.5e7, dividends_paid: -6e6, shares: 10 },
    ],
    growth: { annual_revenue: [{ date: "2025-12-31", value: 1.5e8, growth_pct: 5 }], annual_net_income: [{ date: "2025-12-31", value: 2.5e7, growth_pct: 5 }],
      quarterly_revenue_yoy: [{ date: "2026-09-30", value: 5e7, growth_pct: 2 }], quarterly_net_income_yoy: [{ date: "2026-09-30", value: 1e7, growth_pct: 2 }] },
    quarterly_history: [{ date: "2026-09-30", ebitda_margin: 20 }],
  });
  assert.equal(d.currency, "EUR");
  const strs = [];
  const walk = (v) => { if (typeof v === "string") strs.push(v); else if (Array.isArray(v)) v.forEach(walk); else if (v && typeof v === "object") Object.values(v).forEach(walk); };
  walk([quarterlySection(d), annualSection(d), debt(d), cashQuality(d), checklist(d), dividends(d, null)]);
  assert.ok(strs.some((x) => /EUR/.test(x)), "EUR etiketi yok");
  assert.deepEqual(strs.filter((x) => /TL/.test(x)), []);
  assert.equal(debt(d).tiles[0].v, "net nakit 86,8 mn EUR");
  assert.equal(checklist(d).items[0].detail, "TTM net kâr: 30,0 mn EUR  ·  eşik: 0 EUR");
});

// ---------------------------------------------------------------- inceleme düzeltmeleri
test("DuPont: özkaynak ≤ 0 iken (BIZIM, TKNSA) hesaplanmaz, boş durum nedeniyle", () => {
  for (const t of ["BIZIM", "TKNSA"]) {
    const d = stock(t);
    assert.ok(d.ttm.equity < 0, t);
    const c = capitalReturns(d);
    assert.equal(c.dupont, null, t);
    assert.match(c.dupontReason, /özkaynak ≤ 0/);
  }
  const syn = normalizeStock({ ttm: { net_income: 1, revenue: 10, total_assets: -5, equity: 2 } });
  assert.equal(capitalReturns(syn).dupont, null);
  assert.equal(capitalReturns(stock("OYAKC")).dupontReason, null);
});

test("çarpan bandı: güncel olmayan seri gizlenir (BIZIM, TKNSA: son yıllık kâr ≤ 0; ttm.equity ≤ 0 → PD/DD yok)", () => {
  for (const t of ["BIZIM", "TKNSA"]) {
    const b = historicalBand(stock(t), prices(t));
    assert.equal(b.status, "veri yok", t);
    assert.match(b.reason, /PD\/DD: güncel özkaynak ≤ 0/);
    assert.match(b.reason, /F\/K: son yıllık net kâr ≤ 0 olduğu için F\/K hesaplanmıyor/);
  }
  // sentetik: son yıllık kâr ≤ 0 → F/K serisi son haftaya ulaşmaz → gizlenir, PD/DD kalır
  const d = synth({ annual: [
    { date: "2021-12-31", equity: 100, net_income: 10 }, { date: "2022-12-31", equity: 200, net_income: 20 }, { date: "2023-12-31", equity: 400, net_income: -5 }] });
  const b = historicalBand(d, weekly("2022-04-04", 200, () => 100), 75, 0);
  assert.equal(b.status, "ok");
  assert.deepEqual(b.series.map((x) => x.name), ["PD/DD"]);
  assert.equal(b.hidden[0].name, "F/K");
  for (const x of b.series) assert.equal(x.points[x.points.length - 1].date, weekly("2022-04-04", 200, () => 1).pop()[0]);
  // ttm.equity ≤ 0 → PD/DD yok
  const b2 = historicalBand(synth({ ttm: { shares: 10, equity: -1 } }), weekly("2022-04-04", 200, () => 100), 75, 0);
  assert.deepEqual(b2.hidden.map((x) => x.name), ["PD/DD"]);
});

test("çarpan bandı: boşluklu seri segmentlere bölünür (SAHOL F/K iki parça); cümlede hafta sayısı", () => {
  const b = historicalBand(stock("SAHOL"), prices("SAHOL"));
  const pe = b.series.find((x) => x.name === "F/K");
  assert.equal(splitSegments(pe.points).length, 2);
  assert.ok(pe.points.length < 142); // boşluk: kâr ≤ 0 olan yıl atlandı
  assert.match(pe.sentence, new RegExp(`\\(${pe.stats.weeks} hafta\\)`));
  assert.equal(splitSegments(b.series.find((x) => x.name === "PD/DD").points).length, 1);
  assert.deepEqual(splitSegments([{ date: "2024-01-01" }, { date: "2024-01-08" }, { date: "2024-01-23" }, { date: "2024-01-30" }]).map((x) => x.length), [2, 2]);
  assert.deepEqual(splitSegments([]), []);
});

test("çarpan bandı: TMS 29 penceresi FY2023+ raporuyla başlar, not açıkça uyarır", () => {
  const d = synth({ annual: [
    { date: "2021-12-31", equity: 100, net_income: 10 }, { date: "2022-12-31", equity: 200, net_income: 20 },
    { date: "2023-12-31", equity: 400, net_income: 30 }, { date: "2024-12-31", equity: 800, net_income: 80 }] });
  const px = weekly("2022-04-04", 230, () => 100);
  const b = historicalBand(d, px);
  assert.equal(b.status, "ok");
  for (const s of b.series) {
    assert.ok(s.points[0].date >= "2024-03-15", s.name); // FY2023 raporu 2024-03-15'te açık
    assert.ok(s.points.every((p) => p.fy >= 2023));
    assert.ok(s.excludedWeeks > 0);
  }
  assert.match(b.note, /karşılaştırılamaz/);
  assert.match(b.note, /FY2023 veya sonrası raporu kullanan ilk haftadan başlar/);
  const all = historicalBand(d, px, 75, 0);
  assert.ok(all.series[0].points.length > b.series[0].points.length);
  // gerçek veri: OYAKC penceresi 2024-03'ten başlar
  const o = historicalBand(stock("OYAKC"), prices("OYAKC"));
  assert.ok(o.series.every((s) => s.points[0].date >= "2024-03-15"));
});

test("çarpan bandı: güncel (TTM) değer kendi etiketiyle verilir ve cümle 'son yıllık tabloya göre' der", () => {
  const b = historicalBand(stock("SAHOL"), prices("SAHOL"));
  const pe = b.series.find((x) => x.name === "F/K");
  assert.match(pe.sentence, /^Son yıllık tabloya göre bugünkü F\/K/);
  assert.equal(pe.ttmLabel, "Güncel çarpan (TTM, Değerleme kartındaki): 6,77");
  assert.ok(pe.stats.current > 20); // yıllık kâra göre; başlıktaki 6,77 ile aynı olmak zorunda değil
});

test("yıllık SNA: CFO − |capex|; THYAO 2025 değer taşır", () => {
  const cq = cashQuality(stock("THYAO"));
  assert.equal(cq.labels[0], "2025");
  assert.equal(num(cq.fcf[0].v, 0), "105.696.000.000");
  assert.match(cq.fcf[0].tip, /− \|yatırım harcaması\|/);
});

test("kontrol listesi: karşılaştırma yalnız son mali yıl satırıyla (TCELL 2025'te boş oran → veri yok, eski yıla düşülmez)", () => {
  const c = checklist(stock("TCELL"));
  for (const t of ["ROA yükseliyor", "Cari oran yükseliyor", "Brüt marj yükseliyor"]) {
    const it = c.items.find((i) => i.title === t);
    assert.equal(it.label, "veri yok", t);
  }
  const o = checklist(stock("OYAKC")); // 2025 satırı dolu: etiket ve değer aynı yıl
  assert.match(o.items.find((i) => i.title === "ROA yükseliyor").detail, /2025 ROA: %10,91/);
});

test("temettü verimi: 0 yalnız ödeme de 0/yoksa olgu; ödeme varken 0 → veri yok", () => {
  const mk = (dpd) => normalizeStock({ ratios: { dividend_yield: 0, pe: 10 }, ttm: { dividends_paid: dpd } });
  assert.equal(yields(mk(-5)).items.at(-1).v, null);
  assert.equal(yields(mk(0)).items.at(-1).v, 0);
  assert.equal(yields(mk(null)).items.at(-1).v, 0);
  assert.equal(yields(normalizeStock({ ratios: { dividend_yield: 2 }, ttm: { dividends_paid: -5 } })).items.at(-1).v, 2);
});

test("'banka' yalnız Bankacılık sektöründe; sigorta/aracı kurum 'finansal şirket'", () => {
  const sig = universe.stocks.find((s) => s.sector === "Sigorta").ticker;
  const bk = checklist(stock("GARAN"));
  const fs = checklist(stock(sig));
  assert.equal(isBank(stock("GARAN")), true);
  assert.equal(isBank(stock(sig)), false);
  assert.equal(financeNoun(stock(sig)), "finansal şirket");
  assert.ok(bk.items.some((i) => i.detail === "banka için uygulanmaz"));
  assert.ok(fs.items.some((i) => i.detail === "finansal şirket için uygulanmaz"));
  assert.ok(!fs.items.some((i) => /banka/.test(i.detail)));
  assert.match(yields(stock(sig)).note, /finansal şirketler için uygulanmaz/);
  assert.match(yields(stock("GARAN")).note, /bankalar için uygulanmaz/);
  assert.match(debt(stock("GARAN")).tiles[0].cap, /equity_to_assets/);
});

test("sektör medyanı: n sayılır (şirket dahil); n < 5 iken karşılaştırma cümlesi kurulmaz", () => {
  const d = stock("OYAKC");
  const rows = (k) => ({ pe: k, pb: k, ev_ebitda: k }); // n: medyanla aynı hesaptan gelir (lib/programmatic sectorSummary)
  const small = multiples(d, med(d), rows(3)).find((r) => r.name === "F/K");
  assert.equal(small.n, 3);
  assert.equal(small.statement, "sektörde karşılaştırma için yeterli şirket yok (n = 3)");
  const ok = multiples(d, med(d), rows(5)).find((r) => r.name === "F/K");
  assert.equal(ok.n, 5);
  assert.match(ok.statement, /sektör medyanının %43,0 altında/);
  assert.equal(multiples(d, med(d), { pb: 4 }).find((r) => r.name === "F/K").n, 0); // sayısı gelmeyen oran: 0
  assert.equal(multiples(d, med(d)).find((r) => r.name === "F/K").n, null); // sayım verilmediyse n yazılmaz
  assert.deepEqual([ok.selfIn, multiples(d, med(d), rows(5), false).find((r) => r.name === "F/K").selfIn], [true, false]);
  // THYAO: küçük sektör
  const t = stock("THYAO");
  const real = multiples(t, med(t), sectorSummary(universe.stocks.filter((s) => s.sector === t.sector), Date.parse(universe.updated_at)).n);
  for (const r of real.filter((x) => x.hasMedian)) assert.match(r.statement, /yeterli şirket yok \(n = \d\)/);
});

test("yüzde ve para biçimi: eksi önde, sıfıra yuvarlanan eksi yok, birim sınırı yuvarlanmış değere göre", () => {
  assert.equal(pct(-4.56, 2), "−%4,56");
  assert.equal(pct(-0.001, 2), "%0,00");
  assert.equal(pct(4.5, 1), "%4,5");
  assert.equal(spct(-0.0004), "%0,0");
  assert.equal(spct(0.0004), "%0,0");
  assert.equal(spct(-3), "−%3,0");
  assert.equal(money(999.96e6), "1,0 mr");
  assert.equal(money(999.94e6), "999,9 mn");
  assert.equal(money(999.96e9), "1,00 tn");
  assert.equal(money(-0.4), "0");
  assert.equal(money(-950), "−950");
  assert.equal(money(0), "0");
});

test("kontrol listesi: pay sayısı satırında bedelsiz notu; ölçülemeyen listede 0 ölçülen", () => {
  const c = checklist(stock("OYAKC"));
  assert.equal(c.items.find((i) => i.title === "Pay sayısı artmadı").note, SHARES_NOTE);
  assert.match(SHARES_NOTE, /bedelsiz/);
  assert.equal(checklist(normalizeStock({})).measured, 0);
});

// ---------------------------------------------------------------- rakamların esası ve dönemi (TTM / yıllık)
const T = { basis: "TTM", period: "2026-09-30" }, Y = { basis: "yillik", period: "2025-12-31" };
const basisStock = (extra) => normalizeStock({
  sector: "X", financial: false, as_of: "2026-09-30", ratios: { pe: 8, roe: 10, roa: 4, net_debt_ebitda: 1, fcf: 30, gross_margin: 20 },
  ttm: { net_income: 100, revenue: 1000, total_assets: 2500, equity: 1000, cfo: 50, dividends_paid: -40 },
  annual: [{ date: "2025-12-31", net_income: 100, cfo: 50, capex: -20 }], history: [{ date: "2025-12-31", roa: 3, net_debt_ebitda: 1 }], ...extra,
});
const annualStock = () => basisStock({
  basis: "yillik", period: "2025-12-31", flow_periods: { net_income: Y, revenue: Y, cfo: Y, capex: Y, dividends_paid: Y },
  annual_ratios: Object.fromEntries(["pe", "roe", "roa", "net_debt_ebitda", "fcf", "gross_margin"].map((k) => [k, Y.period])),
});

test("esas: başlık gerçek dönemi yazar; yıllık esasta TTM yazmaz", () => {
  assert.equal(periodText(basisStock({ basis: "TTM", period: "2026-09-30", flow_periods: {}, annual_ratios: {} })), "dönem Eyl 2026 (2026/9) · TTM (son 12 ay)");
  assert.equal(periodText(annualStock()), "dönem Ara 2025 (2025/12) · Yıllık");
  assert.equal(periodText(basisStock({ basis: null, period: null, flow_periods: {}, annual_ratios: {} })), "dönem Eyl 2026 (2026/9)");
  assert.equal(annualText("2026-05-31"), "Yıllık · 2026"); // Mayıs yıl sonlu şirket
});

test("esas: yeni alanları olmayan eski dosya kırılmaz; yıllık esasta as_of o rakamların dönemi gibi yazılmaz", () => {
  assert.equal(periodText(basisStock({ basis: "TTM" })), "dönem Eyl 2026 (2026/9) · TTM (son 12 ay)");
  const old = basisStock({ basis: "yillik" });
  assert.equal(periodText(old), "Yıllık");
  assert.equal(flowTag(old, "net_income"), "Yıllık");
  assert.equal(ratioTag(old, "pe"), "Yıllık");
  assert.doesNotMatch(JSON.stringify([capitalReturns(old).tag, checklist(old), cashQuality(old), debt(old), dividends(old, null).payoutTag]), /TTM/);
  for (const bad of [{ flow_periods: "x", annual_ratios: 3 }, { flow_periods: { net_income: null }, annual_ratios: { pe: 5 } }]) assert.doesNotThrow(() => checklist(basisStock(bad)));
});

test("esas: yıllık esaslı hissede hiçbir hesap TTM etiketi basmaz, yıllık çarpan son 12 aylık medyanla karşılaştırılmaz", () => {
  const d = annualStock();
  const m = multiples(d, { pe: 10, pb: 1 }, { pe: 2 });
  assert.equal(m[0].annual, "Yıllık · 2025");
  assert.equal(m[0].hasMedian, false);
  assert.equal(m[0].statement, null);
  assert.equal(m[0].n, 2);
  assert.equal(capitalReturns(d).tag, "Yıllık · 2025");
  assert.deepEqual(cashQuality(d).labels, ["2025"]); // aynı yıl ikinci kez "TTM" diye çizilmez
  assert.deepEqual(labels(debt(d).netDebtBars), ["2025"]);
  assert.equal(dividends(d, null).payoutTag, "Yıllık · 2025");
  assert.equal(dividends(d, null).payoutRatio, 40);
  const c = checklist(d);
  assert.match(c.items[0].detail, /^Yıllık · 2025 net kâr/);
  assert.equal(c.items.find((i) => i.title === "ROA yükseliyor").label, "veri yok"); // yıl kendisiyle karşılaştırılmaz
  assert.doesNotMatch(JSON.stringify([c, m, capitalReturns(d), cashQuality(d), debt(d)]), /TTM/);
});

test("esas: dağıtım oranı botun yayınladığı değer ve döneminden okunur; yayınlanan boş değer yeniden hesaplanmaz", () => {
  const flow = { net_income: T, revenue: T, dividends_paid: Y };
  const mk = (payout_ratio, annual_ratios) => dividends(basisStock({ basis: "TTM", period: "2026-09-30", flow_periods: flow, annual_ratios, ratios: { payout_ratio } }), null);
  assert.deepEqual([mk(7.57, { payout_ratio: Y.period }).payoutRatio, mk(7.57, { payout_ratio: Y.period }).payoutTag], [7.57, "Yıllık · 2025"]);
  assert.equal(mk(20, {}).payoutTag, "TTM");
  const empty = dividends(basisStock({ basis: "TTM", period: "2026-09-30", flow_periods: { ...flow, dividends_paid: T }, annual_ratios: {}, ratios: { payout_ratio: null } }), null);
  assert.equal(empty.payoutRatio, null);
});

test("esas: hisse geneli TTM iken mali yıldan gelen faiz karşılama ve nakit döngüsü yılıyla etiketlenir", () => {
  const extra = { basis: "TTM", period: "2026-09-30", flow_periods: { net_income: T, revenue: T, interest_expense: Y }, ratios: { interest_coverage: 5.7, dso_days: 20, dio_days: 30, dpo_days: 10, cash_cycle_days: 40 } };
  const mixed = basisStock({ ...extra, annual_ratios: { interest_coverage: Y.period, cash_cycle_days: Y.period } });
  assert.ok(debt(mixed).tiles.some((t) => t.k === "Faiz karşılama (Yıllık · 2025)" && t.v === "5,7×"));
  assert.equal(workingCapital(mixed).cycleTag, "Yıllık · 2025");
  const ttm = basisStock({ ...extra, annual_ratios: {} });
  assert.ok(debt(ttm).tiles.some((t) => t.k === "Faiz karşılama"));
  assert.equal(workingCapital(ttm).cycleTag, null);
});

test("esas: farklı dönemlere dayanan kalemler oranlanmaz (dağıtım oranı, DuPont, nakit/kâr)", () => {
  const d = basisStock({ basis: "TTM", period: "2026-09-30", flow_periods: { net_income: T, revenue: T, cfo: Y, capex: Y, dividends_paid: Y }, annual_ratios: { fcf: Y.period } });
  assert.equal(dividends(d, null).payoutRatio, null);
  assert.equal(dividends(d, null).payoutTag, "TTM");
  assert.equal(checklist(d).items.find((i) => i.title === "İşletme nakit akışı > net kâr").label, "veri yok");
  const cq = cashQuality(d);
  assert.equal(cq.netIncome.at(-1).v, 100);
  assert.equal(cq.cfo.at(-1).v, null);
  assert.equal(cq.fcf.at(-1).v, null);
  const mix = basisStock({ basis: null, period: null, flow_periods: { net_income: T, revenue: Y }, annual_ratios: {} });
  assert.equal(capitalReturns(mix).dupont, null);
});

// ---------------------------------------------------------------- olağan dışı (paydası çok küçük) oranlar
const flag = (numerator_item, numerator, denominator_item, denominator) => ({ reason: "payda-cok-kucuk", numerator_item, numerator, denominator_item, denominator });

test("olağan dışı: değer durur, açıklama ham pay ve paydayı yazar", () => {
  const d = basisStock({ ratios: { pe: 7063.8, payout_ratio: 2444.49, interest_coverage: 1053937.38, net_debt_ebitda: 90 }, unusual: {
    pe: flag("market_cap", 2.9e9, "net_income", 409000), payout_ratio: flag("dividends_paid", -54961585, "net_income", 2248383),
    interest_coverage: flag("ebit", 941166077, "interest_expense", 893), net_debt_ebitda: flag("net_debt", 7e8, "ebitda", 8e6) } });
  const dv = dividends(d, null);
  assert.equal(dv.payoutRatio, 2444.49);
  assert.equal(dv.payoutUnusual, "Olağan dışı. Payda çok küçük: net kâr 2,2 mn TL, temettü 55,0 mn TL");
  const tile = debt(d).tiles.find((t) => t.k.startsWith("Faiz karşılama"));
  assert.equal(tile.v, "1.053.937,38×");
  assert.equal(tile.cap, "Olağan dışı. Payda çok küçük: faiz gideri 893 TL, FVÖK 941,2 mn TL");
  assert.match(debt(d).netDebtUnusual, /FAVÖK 8,0 mn TL, net borç 700,0 mn TL$/);
  const m = multiples(d, { pe: 10 }, { pe: 2 })[0];
  assert.deepEqual([m.value, m.status, m.hasMedian, m.statement, m.medFrac, m.n], [7063.8, "ok", false, null, null, 2]);
  assert.match(m.unusual, /piyasa değeri 2,9 mr TL$/);
});

test("olağan dışı: alanı olmayan ya da bozuk eski dosyada işaret yok, görünüm aynı", () => {
  for (const extra of [{}, { unusual: null }, { unusual: { pe: 5, payout_ratio: { numerator: "x", denominator: 1 } } }]) {
    const d = basisStock(extra);
    assert.deepEqual(d.unusual, {});
    assert.equal(multiples(d, { pe: 10 })[0].hasMedian, true);
    assert.equal(dividends(d, null).payoutUnusual, null);
    assert.equal(debt(d).netDebtUnusual, null);
  }
});

test("olağan dışı: yıllık net kâr çok küçükse F/K bandı cümlesi medyan karşılaştırması kurmaz", () => {
  const prices = Array.from({ length: 80 }, (_, i) => [addDays("2025-04-01", i * 7), 10]);
  const band = (ni) => historicalBand(basisStock({ ttm: { shares: 100, equity: 1000 },
    annual: [{ date: "2024-12-31", net_income: 100, equity: 1000 }, { date: "2025-12-31", net_income: ni, equity: 1000 }] }), prices).series.find((s) => s.name === "F/K").sentence;
  assert.match(band(9.99), /olağan dışı\. Payda çok küçük: 2025 net kârı 10 TL\. Geçmiş medyanıyla karşılaştırılmadı/);
  assert.match(band(10), /medyanı/);
  assert.doesNotMatch(band(10), /olağan dışı/);
});

test("değerleme kartı notu: şirket medyana giriyorsa 'dahildir', girmiyorsa 'dahil değildir' yazar (satırdaki n ile çelişmez)", async () => {
  const { valuationNote } = await import("./stock-page.ts");
  const inNote = valuationNote("Çimento", true);
  assert.equal(inNote, "Sektör: Çimento. Medyan: universe.json sektör medyanları (medyana şirketin kendisi de dahildir; n = medyanın dayandığı şirket sayısı). Çubuk = şirket, dikey çizgi ▾ = sektör medyanı. Bir çarpanın medyanı kaynakta yoksa yalnızca şirket değeri gösterilir. Yüksek/düşük değer bir yargı taşımaz.");
  const outNote = valuationNote("Çimento", false);
  assert.match(outNote, /bu şirket medyana dahil değildir/);
  assert.doesNotMatch(outNote, /kendisi de dahildir/);
  assert.match(outNote, /veri tutarsızlığı bayrağı taşıyan, izleme pazarındaki ve verisi bayat şirketler medyana girmez/);
  assert.equal(outNote.replace(/\(.*?\)/, "()"), inNote.replace(/\(.*?\)/, "()")); // notun geri kalanı aynı
  // kart notu sabit metin değil, satırlarla aynı bayraktan (selfInMedian) kurulur
  const src = readFileSync(new URL("../components/stock/StockSections.tsx", import.meta.url), "utf8");
  assert.match(src, /<Note>\{valuationNote\(d\.sector, selfInMedian \?\? true, inUniverse \?\? true\)\}<\/Note>/);
  // şirket evren dosyasında hiç yoksa gerekçe bilinmez: bayrak/izleme/bayat denmez, yalnız "dahil değildir"
  const absent = valuationNote("Çimento", false, false);
  assert.match(absent, /\(bu şirket medyana dahil değildir; n = medyanın dayandığı şirket sayısı\)/);
  assert.doesNotMatch(absent, /bayrağı|izleme|bayat|kendisi de dahildir/);
  assert.equal(valuationNote("Çimento", true, true), inNote);
  assert.equal(valuationNote("Çimento", false, true), outNote);
  const page = readFileSync(new URL("../app/hisse/[ticker]/page.tsx", import.meta.url), "utf8");
  assert.match(page, /selfInMedian=\{stockRow \? medianEligible\(stockRow\) : false\} inUniverse=\{stockRow !== null\}/);
  assert.doesNotMatch(src, /medyana şirketin kendisi de dahildir/);
  // hesap değişmedi: medyan ve n şirketin kendisini de sayar (bot `sector_medians` ile aynı; şirket dışarıda bırakılmaz)
  const peer = (ticker, pe) => ({ ticker, sector: "S", pe, updated_at: "2026-12-31T10:00:00+00:00" });
  const sum = sectorSummary([peer("A", 10), peer("B", 20), peer("SELF", 90)], Date.parse("2026-12-31T12:00:00+00:00"));
  assert.deepEqual([sum.median.pe, sum.n.pe], [20, 3]);
});
