import test from "node:test";
import assert from "node:assert/strict";
import { slugify, sectorGroups, sectorStats, runScan, SCANS, MIN_INDEXABLE } from "./programmatic.ts";

const fresh = () => new Date().toISOString();
const st = (o) => ({ updated_at: fresh(), ticker: "X", name: "X", sector: "Enerji", financial: false, price: 1, as_of: "", market_cap: 1e10, pe: null, pb: null, ev_ebitda: null, roe: null, net_margin: null, dividend_yield: null, net_debt_ebitda: null, ...o });

test("slugify Türkçe karakterleri ASCII yapar", () => {
  assert.equal(slugify("Bankacılık"), "bankacilik");
  assert.equal(slugify("İçecek"), "icecek");
  assert.equal(slugify("Dayanıklı Tüketim"), "dayanikli-tuketim");
  assert.equal(slugify("İnşaat Malz."), "insaat-malz");
});

test("sektör grupları büyüklüğe göre sıralı ve slug benzersiz", () => {
  const u = { stocks: [st({ ticker: "A" }), st({ ticker: "B" }), st({ ticker: "C", sector: "Cam" })] };
  const g = sectorGroups(u);
  assert.equal(g[0].name, "Enerji");
  assert.equal(new Set(g.map((x) => x.slug)).size, g.length);
});

test("sektör istatistiği şüpheli satırları hariç tutar", () => {
  const s = sectorStats([st({ pe: 10 }), st({ pe: 20 }), st({ pe: 30 }), st({ pe: 1000, suspect: true })]);
  assert.equal(s.pe, 20);
  // en az 3 değer yoksa medyan yok (bot ve hisse sayfasıyla aynı kural)
  assert.equal(sectorStats([st({ pe: 10 }), st({ pe: 20 }), st({ pe: 1000, suspect: true })]).pe, null);
});

test("tarama: şüpheli elenir, sıralama yönü doğru", () => {
  const u = { stocks: [st({ ticker: "A", pe: 5 }), st({ ticker: "B", pe: 3 }), st({ ticker: "C", pe: 2, suspect: true }), st({ ticker: "D", pe: -4 })] };
  const r = runScan(u, SCANS.find((x) => x.slug === "dusuk-fk"));
  assert.deepEqual(r.map((x) => x.ticker), ["B", "A"]);
  assert.ok(MIN_INDEXABLE >= 3);
});

test("tarama slug ve kimlikleri benzersiz", () => {
  assert.equal(new Set(SCANS.map((s) => s.slug)).size, SCANS.length);
});

import { pairSlug, comparePairs, comparePair } from "./programmatic.ts";

test("çift slug alfabetik ve tekil", () => {
  assert.equal(pairSlug("thyao", "PGSUS"), "PGSUS-vs-THYAO");
  assert.equal(pairSlug("PGSUS", "THYAO"), "PGSUS-vs-THYAO");
});

test("çiftler aynı sektörden, tekrarsız ve sıralı slug", () => {
  const mk = (t, mc, sector = "Enerji") => ({ updated_at: fresh(), ticker: t, name: t, sector, financial: false, price: 1, as_of: "", market_cap: mc, pe: 5, pb: 1, ev_ebitda: 4, roe: 10, net_margin: 5, dividend_yield: 1, net_debt_ebitda: 1 });
  const u = { stocks: [mk("D", 4), mk("C", 3), mk("B", 2), mk("A", 1), mk("Z", 9, "Cam")] };
  const p = comparePairs(u, 3);
  assert.equal(p.length, 3);
  assert.equal(new Set(p.map((x) => x.slug)).size, 3);
  for (const x of p) assert.ok(x.a.ticker < x.b.ticker);
});

test("karşılaştırma: düşük iyi/yüksek iyi kazananı ve finansal elemesi", () => {
  const base = { ticker: "A", name: "A", sector: "S", financial: false, price: 1, as_of: "", market_cap: 1, pe: 5, pb: 1, ev_ebitda: 4, roe: 10, net_margin: 5, dividend_yield: 1, net_debt_ebitda: 1 };
  const r = comparePair(base, { ...base, ticker: "B", pe: 8, roe: 20 });
  assert.equal(r.find((x) => x.metric.key === "pe").winner, "a");
  assert.equal(r.find((x) => x.metric.key === "roe").winner, "b");
  const f = comparePair({ ...base, financial: true }, base);
  assert.ok(!f.some((x) => x.metric.key === "ev_ebitda"));
});

import { annualLabel, ttmOnly } from "./programmatic.ts";

test("yıllık esaslı oran medyana, taramaya ve kazanan işaretine girmez; satırda etiketlenir", () => {
  const row = (ticker, pe, extra = {}) => ({ ticker, name: ticker, sector: "S", financial: false, updated_at: new Date().toISOString(), market_cap: 1, pe, pb: 1, roe: 10, ev_ebitda: null, net_margin: null, dividend_yield: null, net_debt_ebitda: null, ...extra });
  const y = row("Y", 2, { annual_ratios: { pe: "2025-12-31" } });
  const rows = [row("A", 4), row("B", 6), row("C", 7), y];
  assert.equal(annualLabel(y, "pe"), "Yıllık · 2025");
  assert.equal(annualLabel(y, "pb"), null);
  assert.equal(annualLabel(rows[0], "pe"), null); // eski satır: alan yok
  assert.equal(ttmOnly(y).pe, null);
  assert.equal(ttmOnly(rows[0]), rows[0]);
  assert.equal(sectorStats(rows).pe, 6);
  assert.deepEqual(runScan({ stocks: rows }, SCANS.find((s) => s.slug === "dusuk-fk")).map((s) => s.ticker), ["A", "B", "C"]);
  const pe = comparePair(rows[0], y).find((r) => r.metric.key === "pe");
  assert.deepEqual([pe.a, pe.b, pe.winner], [4, 2, null]);
});

import { readFileSync } from "node:fs";
import { UNUSUAL_NOTE, isUnusual } from "./programmatic.ts";

test("olağan dışı oran medyana, taramaya ve taraf işaretine girmez; değeri satırda durur", () => {
  const u = st({ ticker: "U", pe: 2, pb: 1, unusual_ratios: ["pe"] });
  const rows = [st({ ticker: "A", pe: 4 }), st({ ticker: "B", pe: 6 }), st({ ticker: "C", pe: 7 }), u];
  assert.equal(isUnusual(u, "pe"), true);
  assert.equal(isUnusual(u, "pb"), false);
  assert.equal(isUnusual(rows[0], "pe"), false); // eski satır: alan yok
  assert.deepEqual([ttmOnly(u).pe, ttmOnly(u).pb, u.pe], [null, 1, 2]);
  assert.equal(sectorStats(rows).pe, 6);
  assert.deepEqual(runScan({ stocks: rows }, SCANS.find((s) => s.slug === "dusuk-fk")).map((s) => s.ticker), ["A", "B", "C"]);
  const pe = comparePair(rows[0], u).find((r) => r.metric.key === "pe");
  assert.deepEqual([pe.a, pe.b, pe.winner], [4, 2, null]);
});

test("olağan dışı işareti her listede çizilir ve açıklanır; metinde sayı olarak anılmaz; yargı sözcüğü yok", () => {
  const read = (p) => readFileSync(new URL(p, import.meta.url), "utf8");
  assert.match(read("../components/AnnualNote.tsx"), /data-unusual-ratio/);
  for (const f of ["StockTable", "StockScreener", "SectorPeersCard"]) assert.match(read(`../components/${f}.tsx`), /<UnusualLegend rows=/, f);
  assert.match(read("../components/StockScreener.tsx"), /ttmOnly\(a\)\[sort\.key\]/);
  assert.match(read("../app/karsilastir/[pair]/page.tsx"), /inText\(a, "pe", "x"\)/);
  assert.doesNotMatch(UNUSUAL_NOTE, /pahalı|ucuz|riskli|kötü|iyi|dikkat/i);
});

import { scanMatch } from "./programmatic.ts";

test("tarama sayfası ile tarayıcı ön ayarı aynı ölçütü okur: şüpheli, izleme ve bayat satır girmez", () => {
  const rows = [st({ ticker: "A", pe: 5 }), st({ ticker: "S", pe: 4, suspect: true }), st({ ticker: "W", pe: 3, watch: true }),
    st({ ticker: "B", pe: 2, stale: true }), st({ ticker: "Y", pe: 1, annual_ratios: { pe: "2025-12-31" } }), st({ ticker: "N", pe: 6, net_margin: 30 }),
    st({ ticker: "F", financial: true, net_debt_ebitda: 0.2 })];
  for (const sc of SCANS) {
    // tarayıcıda "?f=<id>" ile açılan liste = tarama sayfasının listesi
    assert.deepEqual(rows.filter((s) => scanMatch(s, sc)).map((s) => s.ticker).sort(), runScan({ stocks: rows }, sc).map((s) => s.ticker).sort(), sc.slug);
  }
  const by = (slug) => runScan({ stocks: rows }, SCANS.find((s) => s.slug === slug)).map((s) => s.ticker).sort();
  assert.deepEqual(by("dusuk-fk"), ["A", "N"]);
  assert.deepEqual(by("yuksek-net-marj"), ["N"]);
  assert.deepEqual(by("dusuk-borc"), []); // finansal şirket net borç/FAVÖK taramasına girmez
});

test("tarayıcı ön ayarları taramalardan türetilir: her tarama kimliği (?f=) tarayıcıda karşılık bulur", () => {
  const src = readFileSync(new URL("../components/StockScreener.tsx", import.meta.url), "utf8");
  assert.match(src, /const PRESETS: Preset\[\] = SCANS\.map\(/);
  assert.match(src, /scans\.every\(\(sc\) => scanMatch\(s, sc\)\)/);
  assert.doesNotMatch(src, /test: \(s\) =>/); // bileşende ikinci bir koşul tanımı yok
  const page = readFileSync(new URL("../app/hisseler/tarama/[slug]/page.tsx", import.meta.url), "utf8");
  assert.match(page, /\/hisseler\?f=\$\{sc\.id\}/);
  assert.equal(new Set(SCANS.map((s) => s.id)).size, SCANS.length);
  assert.ok(SCANS.some((s) => s.id === "marj"));
});

test("tarayıcı metinleri ölçütle uyumlu: boş durum üç dışlamayı da söyler, altıncı ön ayar diğerlerinin kalıbında", () => {
  const src = readFileSync(new URL("../components/StockScreener.tsx", import.meta.url), "utf8");
  assert.match(src, /Filtrelere uyan hisse yok \(veri tutarsızlığı bayrağı taşıyan, izleme pazarındaki ve bayat satırlar filtre sonuçlarına girmez\)\./);
  assert.match(src, /marj: "Net marj %20'nin üzerinde"/);
  const peers = readFileSync(new URL("../components/SectorPeersCard.tsx", import.meta.url), "utf8");
  assert.match(peers, /\{hasMedian && \(/); // medyanı olmayan sektörde hepsi "—" olan satır çizilmez
});
