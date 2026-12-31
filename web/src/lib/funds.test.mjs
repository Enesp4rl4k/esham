import test from "node:test";
import assert from "node:assert/strict";
import { categoryGroups, fundSlug, sortBy, topBy, describeFund, fmtMoney, fmtPct, fmtPrice, fmtSigned, riskLabel, hasDetail, detailRows, NO_DETAIL_HINT, isTefasClosed, filterByTefas, tefasCounts, TEFAS_CLOSED_LABEL, TEFAS_CLOSED_NOTICE, BYF_NOTICE } from "./funds.ts";
import fs from "node:fs";
import { loadFund } from "./funds-data.ts";

const row = (o) => ({ code: "X", name: "X", category: "Hisse Senedi", risk: 6, price: 1, daily: 0, aum: 1e9, investors: 1, fee: 2, as_of: "2026-11-20",
  r1m: null, r3m: null, r6m: null, ytd: null, r1y: null, r3y: null, r5y: null, real_1y: null, vol: null, mdd: null, sharpe: null, rank: null, rank_of: null, ...o });

test("fundSlug Türkçe karakterleri ASCII yapar", () => {
  assert.equal(fundSlug("Para Piyasası"), "para-piyasasi");
  assert.equal(fundSlug("Değişken"), "degisken");
  assert.equal(fundSlug("Kıymetli Madenler"), "kiymetli-madenler");
});

test("kategori grupları fon sayısına göre azalan sıralanır", () => {
  const g = categoryGroups([row({ code: "A", category: "Serbest" }), row({ code: "B", category: "Değişken" }), row({ code: "C", category: "Değişken" })]);
  assert.deepEqual(g.map((x) => [x.slug, x.funds.length]), [["degisken", 2], ["serbest", 1]]);
});

test("sortBy boşları sonda tutar; topBy boşları eler", () => {
  const f = [row({ code: "A", r1y: 5 }), row({ code: "B", r1y: null }), row({ code: "C", r1y: 20 })];
  assert.deepEqual(sortBy(f, "r1y", -1).map((x) => x.code), ["C", "A", "B"]);
  assert.deepEqual(sortBy(f, "r1y", 1).map((x) => x.code), ["A", "C", "B"]);
  assert.deepEqual(topBy(f, "r1y", 5).map((x) => x.code), ["C", "A"]);
});

test("biçimleyiciler", () => {
  assert.equal(fmtMoney(14066966700.8), "14,07 Mr ₺");
  assert.equal(fmtMoney(5_500_000), "5,50 Mn ₺");
  assert.equal(fmtSigned(-2.5), "▼ %2,50");
  assert.equal(fmtSigned(null), "—");
  assert.equal(fmtSigned(0), "%0,00"); // sıfır artış değildir: ▲ çizilmez
  assert.equal(riskLabel(6), "6/7 · yüksek");
});

const detail = (o = {}) => ({ code: "AFT", name: "AK PORTFÖY YENİ TEKNOLOJİLER", category: "Hisse Senedi", risk: 6, updated_at: "", as_of: "2026-11-20",
  price: 0.86, daily: 2.3, aum: 14066966700, units: 1, investors: 124384, market_share: 10, fee: 2.9,
  returns: { "1m": -11, "3m": -12, "6m": -13, ytd: 0.3, "1y": 8.68, "3y": 171, "5y": 510 }, real_1y: -16.2, usd_1y: -8.8,
  metrics: { volatility: 27.7, max_drawdown: -22.5, sharpe: -1.15 }, category_rank: { rank: 99, of: 170, by: "1y" }, category_median_1y: 11.09,
  benchmarks: { cpi: 29.77, usd: 19.17, deposit: 40.54 }, allocation: null, prices: [], source: "TEFAS", ...o });

test("describeFund nötr, veriye dayalı paragraflar üretir", () => {
  const p = describeFund(detail());
  assert.equal(p.length, 4);
  assert.match(p[1], /medyan/);
  assert.match(p[1], /99\. sırada/);
  assert.match(p[2], /reel/);
  assert.doesNotMatch(p.join(" "), /\b(al|sat|öneriyoruz|tavsiye ederiz)\b/i);
});

test("describeFund eksik veriyi yazmaz", () => {
  const p = describeFund(detail({ returns: { "1m": null, "3m": null, "6m": null, ytd: null, "1y": null, "3y": null, "5y": null }, fee: null,
    metrics: { volatility: null, max_drawdown: null, sharpe: null } }));
  assert.equal(p.length, 1);
  assert.doesNotMatch(p[0], /yönetim ücreti/);
});

test("loadFund geçersiz kodu reddeder (yol gezintisi)", () => {
  assert.equal(loadFund("../universe"), null);
  assert.equal(loadFund(""), null);
});

// ---- liste düzeyi (ayrıntı sayfası olmayan) fonlar: yalnızca sentetik satırlar
const listOnly = (o) => row({ detail: false, fund_type: "YAT", price: null, daily: null, investors: null, as_of: null, real_1y: null, vol: null, mdd: null, sharpe: null, ...o });

test("yalnızca detail:true satırların ayrıntı sayfası vardır (bayrağı olmayan eski satır da dahil değil)", () => {
  const f = [row({ code: "A", detail: true }), listOnly({ code: "B" }), row({ code: "C" })];
  assert.deepEqual(detailRows(f).map((x) => x.code), ["A"]);
  assert.equal(hasDetail(listOnly({})), false);
  assert.equal(NO_DETAIL_HINT, "ayrıntı sayfası yok");
});

test("liste düzeyi satırlar sıralanır, gruplanır ve boş alanlar NaN yazdırmaz", () => {
  const f = [listOnly({ code: "A", r1y: 5, aum: 10 }), listOnly({ code: "B", r1y: null, aum: null, vol: null }), row({ code: "C", detail: true, r1y: 20, vol: 3 })];
  assert.deepEqual(sortBy(f, "vol", -1).map((x) => x.code), ["C", "A", "B"]);
  assert.deepEqual(sortBy(f, "aum", -1).map((x) => x.code), ["C", "A", "B"]);
  assert.deepEqual(topBy(f, "r1y", 5).map((x) => x.code), ["C", "A"]);
  assert.equal(categoryGroups(f)[0].funds.length, 3);
  for (const k of ["price", "vol", "mdd", "sharpe", "real_1y", "investors", "aum"]) {
    const out = [fmtPct(f[1][k]), fmtMoney(f[1][k]), fmtPrice(f[1][k]), fmtSigned(f[1][k])].join(" ");
    assert.doesNotMatch(out, /NaN|undefined|null/);
  }
});

test("kaynak: ayrıntı sayfası/yol/site haritası yalnızca detail satırlardan üretilir", () => {
  const read = (p) => fs.readFileSync(new URL(p, import.meta.url), "utf-8");
  assert.match(read("./funds-data.ts"), /getFundCodes.*detail === true/);
  assert.match(read("../app/sitemap.ts"), /detailRows\(fu\.funds\)\.map\(\(f\) => \(\{ url: `\$\{SITE_URL\}\/fon\//);
  assert.match(read("../components/FundScreenerClient.tsx"), /hasDetail\(f\) \?/);
  assert.match(read("../components/FundCategoryView.tsx"), /hasDetail\(f\) \?/);
  assert.match(read("../app/fon/[kod]/page.tsx"), /detailRows\(u\.funds\)/);
});

test("erişim sınıflaması liste düzeyi satırlar için de çalışır (ad + kategori yeterli)", async () => {
  const { fundAccess, accessCounts } = await import("./fund-access.ts");
  const rows = [listOnly({ code: "S1", category: "Serbest", name: "X SERBEST FON" }), listOnly({ code: "H1", category: "Hisse Senedi", name: "Y HİSSE FONU" }),
    listOnly({ code: "S2", category: "Değişken", name: "Z SERBEST (DÖVİZ) ÖZEL FON" })];
  assert.deepEqual(rows.map(fundAccess), ["nitelikli", "genel", "nitelikli"]);
  assert.deepEqual(accessCounts(rows), { all: 3, nitelikli: 2, genel: 1 });
});

test("kaynak: ayrıntı sayfası olmayan fona /fon/<kod> bağlantısı yazılmaz (statik dışa aktarımda 404 olurdu)", () => {
  const read = (p) => fs.readFileSync(new URL(p, import.meta.url), "utf-8");
  for (const p of ["../components/FundScreenerClient.tsx", "../components/FundCategoryView.tsx", "../app/fonlar/page.tsx"]) {
    const lines = read(p).split("\n");
    lines.forEach((ln, i) => {
      if (!/href=\{`\/fon\/\$\{/.test(ln)) return;
      const ctx = lines.slice(Math.max(0, i - 3), i).join("\n");
      assert.match(ctx, /hasDetail\(/, `${p}:${i + 1} hasDetail koruması yok`);
    });
  }
  const page = read("../app/fon/[kod]/page.tsx");
  const peerLine = page.split("\n").findIndex((l) => l.includes("/fon/${p.code}"));
  assert.ok(peerLine > 0 && /detailRows\(u\.funds\)/.test(page));
});

// ---- TEFAS'ta işlem görmeyen (kapalı) fonlar: yalnız sentetik satırlar
test("TEFAS filtresi: acik/kapali/tümü ve sayılar; null (BYF) yalnız Tümü'nde", () => {
  const f = [row({ code: "A", tefas_open: true }), row({ code: "B", tefas_open: false }), row({ code: "C", tefas_open: null, fund_type: "BYF" }), row({ code: "D" })];
  assert.deepEqual(filterByTefas(f, "acik").map((x) => x.code), ["A"]);
  assert.deepEqual(filterByTefas(f, "kapali").map((x) => x.code), ["B"]);
  assert.equal(filterByTefas(f, "").length, 4);
  assert.deepEqual(tefasCounts(f), { "": 4, acik: 1, kapali: 1 });
  assert.equal(isTefasClosed(f[2]), false);
});

test("kapalı fon en iyi/sıralama listelerine girmez ama ana tabloda (sortBy) ve kategori gruplarında kalır", () => {
  const f = [row({ code: "A", r1y: 10, tefas_open: true }), row({ code: "B", r1y: 99, tefas_open: false }), row({ code: "C", r1y: 5, tefas_open: null })];
  assert.deepEqual(topBy(f, "r1y", 5).map((x) => x.code), ["A", "C"]);
  assert.deepEqual(sortBy(f, "r1y", -1).map((x) => x.code), ["B", "A", "C"]);
  assert.equal(categoryGroups(f)[0].funds.length, 3);
});

test("metinler nötr; rozet/bildirim kaynakta bağlı", () => {
  assert.equal(TEFAS_CLOSED_LABEL, "TEFAS'ta işlem görmüyor");
  assert.match(TEFAS_CLOSED_NOTICE, /alınıp satılamıyor/);
  assert.doesNotMatch(`${TEFAS_CLOSED_NOTICE} ${BYF_NOTICE}`, /öneriyoruz|tavsiye|satın al|fırsat/i);
  const read = (p) => fs.readFileSync(new URL(p, import.meta.url), "utf-8");
  assert.match(read("../components/FundScreenerClient.tsx"), /isTefasClosed\(f\) && .*data-tefas-closed/);
  assert.match(read("../components/FundScreenerClient.tsx"), /params\.get\("tefas"\)/);
  assert.match(read("../components/FundCategoryView.tsx"), /isTefasClosed\(f\) && /);
  const page = read("../app/fon/[kod]/page.tsx");
  assert.match(page, /isTefasClosed\(listRow\)/);
  assert.match(page, /listRow\?\.fund_type === "BYF"/);
});
