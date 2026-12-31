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

import { PRICE_BREAK_LOW, PRICE_BREAK_HIGH, blankBrokenDetail, blankBrokenRow, blankBrokenRows, lastImpliedPriceBreak, lastPriceBreak, periodBroken } from "./funds.ts";

// HPH (para piyasası katılım fonu) serisinden alınmış gerçek noktalar: tek adımda 0,616952 → 0,004635.
const HPH_PRICES = [["2026-11-25", 0.61597], ["2026-11-26", 0.616485], ["2026-11-27", 0.616952], ["2026-12-02", 0.004635], ["2026-12-03", 0.00473], ["2026-12-28", 0.007997]];

test("kırık fiyat serisi: tek adımda aşırı oran yakalanır, olağan büyük hareket yakalanmaz", () => {
  assert.deepEqual([PRICE_BREAK_LOW, PRICE_BREAK_HIGH], [0.5, 2]);
  assert.equal(lastPriceBreak(HPH_PRICES), "2026-12-02");
  assert.equal(lastPriceBreak([["2026-01-02", 1], ["2026-01-05", 0.6], ["2026-01-06", 1.15]]), null); // bir günde −%40 ve +%92: kırılma değil
  assert.equal(lastPriceBreak([["2026-01-02", 1], ["2026-01-05", 0.49]]), "2026-01-05");
  assert.equal(lastPriceBreak([["2026-01-02", 1], ["2026-01-05", 2.01], ["2026-02-05", 2.1]]), "2026-01-05");
  assert.equal(lastPriceBreak([["2022-02-10", 1], ["2022-02-17", 0.003], ["2022-02-24", 1.8], ["2026-12-30", 3]]), "2022-02-24"); // son kırılma
  assert.equal(lastPriceBreak([]), null);
  assert.equal(lastPriceBreak(null), null);
  assert.equal(lastPriceBreak([["2026-01-02", 1], ["2026-01-05", 0], ["2026-01-06", null], ["2026-01-07", 1.01]]), null); // geçersiz nokta atlanır
});

test("kırık fiyat serisi: ayrıntısız fonda aylık büyüklük ÷ pay sayısından aynı ölçüt", () => {
  const dates = ["2026-09-30", "2026-10-31", "2026-11-30", "2026-12-30"];
  assert.equal(lastImpliedPriceBreak(dates, [100, 110, 2, 2.1], [100, 100, 100, 100]), "2026-11-30");
  assert.equal(lastImpliedPriceBreak(dates, [100, 110, 90, 95], [100, 100, 100, 100]), null);
  assert.equal(lastImpliedPriceBreak(dates, [100, 50, 40, 30], [100, 50, 40, 30]), null); // para çıkışı fiyat değişimi değildir
  assert.equal(lastImpliedPriceBreak(dates, [100, null, 2, 2], [100, 100, null, 100]), "2026-12-30"); // eksik ay atlanır
  assert.equal(lastImpliedPriceBreak(dates, undefined, undefined), null);
});

test("kırılma yalnız içine düştüğü dönemleri boşaltır", () => {
  assert.equal(periodBroken("2026-12-28", "1m", "2026-12-02"), true);
  assert.equal(periodBroken("2026-12-28", "1m", "2026-11-28"), false); // dönem başı gününe kadar olan adım dönemin dışında
  assert.equal(periodBroken("2026-12-28", "1y", "2025-12-02"), false);
  assert.equal(periodBroken("2026-12-28", "3y", "2025-12-02"), true);
  assert.equal(periodBroken("2026-12-28", "ytd", "2026-01-02"), true);
  assert.equal(periodBroken("2026-12-28", "ytd", "2025-12-31"), false);
  assert.equal(periodBroken("2026-03-31", "1m", "2026-02-28"), false); // ay sonu taşması: 31 Mart − 1 ay = 28 Şubat
  assert.equal(periodBroken(null, "1m", "2020-01-01"), true); // veri günü bilinmiyorsa güvenilmez
  assert.equal(periodBroken("2026-12-28", "5y", null), false);
});

test("kırık serili fonun getiri ve risk alanları boş gösterilir; sıralamaya ve en yüksek/en düşük seçimine girmez", () => {
  const hph = row({ code: "HPH", as_of: "2026-12-28", daily: 2.6, r1m: -98.7, r3m: -99.65, r6m: -99.62, ytd: -99.55, r1y: -99.55, real_1y: -99.65, vol: 126.72, mdd: -99.81, sharpe: -1.11, rank: 80, rank_of: 80 });
  const b = blankBrokenRow(hph, lastPriceBreak(HPH_PRICES));
  assert.deepEqual([b.r1m, b.r3m, b.r6m, b.ytd, b.r1y, b.r3y, b.r5y, b.real_1y, b.vol, b.mdd, b.sharpe, b.rank, b.rank_of], Array(13).fill(null));
  assert.deepEqual([b.daily, b.price, b.aum, b.code], [2.6, 1, 1e9, "HPH"]); // kırılma son adım değil: günlük değişim ve diğer alanlar durur
  assert.equal(fmtSigned(b.r1y), "—");
  assert.equal(hph.r1y, -99.55); // girdi değişmez
  assert.equal(blankBrokenRow(hph, null), hph);
  assert.equal(blankBrokenRow({ ...hph, as_of: "2026-12-02" }, "2026-12-02").daily, null); // son adım kırılmaysa günlük değişim de boş

  // kategori sayfasındaki seçimle aynı çağrılar: en düşük getiri artık kırık fon değil
  const cat = blankBrokenRows([hph, row({ code: "A", r1y: 40 }), row({ code: "B", r1y: 55 }), row({ code: "C", r1y: 12 })], { HPH: "2026-12-02" });
  const worst = sortBy(cat.filter((f) => f.r1y !== null && !isTefasClosed(f)), "r1y", 1)[0];
  assert.deepEqual([topBy(cat, "r1y", 1)[0].code, worst.code], ["B", "C"]);
  assert.deepEqual(sortBy(cat, "r1y", -1).map((f) => f.code), ["B", "A", "C", "HPH"]); // boş değer listenin sonunda

  // eski kırılma: 1 yıllık getiri gerçek, yalnız kırılmayı içeren uzun dönem boşalır
  const old = blankBrokenRow(row({ code: "NBH", as_of: "2026-12-30", r1y: 66.6, r3y: 245.9, r5y: 1575.2, vol: 2.25, rank: 6, rank_of: 376 }), "2022-03-31");
  assert.deepEqual([old.r1y, old.r3y, old.r5y, old.vol, old.rank], [66.6, 245.9, null, 2.25, 6]);
});

test("kırık serili fon sayfası: getiri cümlesi kurulmaz, sayılar boşalır, fiyat serisi değişmez", () => {
  const d = detail({ code: "HPH", category: "Katılım", as_of: "2026-12-28", returns: { "1m": -98.7, "3m": -99.67, "6m": -99.65, ytd: -99.57, "1y": -99.57, "3y": null, "5y": null },
    real_1y: -99.65, usd_1y: -99.6, metrics: { volatility: 126.72, max_drawdown: -99.81, sharpe: -1.11 }, category_rank: { rank: 80, of: 80, by: "1y" }, prices: HPH_PRICES });
  assert.match(describeFund(d).join(" "), /−%99,57/); // düzeltmeden önce: sahte getiri gerçek gibi yazılıyordu
  const b = blankBrokenDetail(d, lastPriceBreak(d.prices));
  assert.deepEqual(Object.values(b.returns), Array(7).fill(null));
  assert.deepEqual([b.real_1y, b.usd_1y, b.category_rank, b.metrics], [null, null, null, { volatility: null, max_drawdown: null, sharpe: null }]);
  assert.equal(b.prices, d.prices);
  const text = describeFund(b).join(" ");
  assert.doesNotMatch(text, /99|getirisi|oynaklığı|düşüş|Sharpe|sırada/);
  assert.equal(blankBrokenDetail(d, null), d);
});

test("fon okuyucuları kırık seriyi kaynakta temizler; istemci tam listeye aynı kuralı uygular", () => {
  const read = (f) => fs.readFileSync(new URL(f, import.meta.url), "utf8");
  const data = read("./funds-data.ts");
  assert.match(data, /uniCache = raw \? \{ \.\.\.raw, funds: cleanFundRows\(raw\.funds, fundRowCleanup\(\)\) \}/);
  assert.match(data, /blankBrokenDetail\(raw, lastPriceBreak\(raw\.prices\)\)/);
  assert.match(read("../components/FundScreenerClient.tsx"), /setAll\(cleanFundRows\(d\.funds, cleanup\)\)/);
  assert.match(read("../app/fonlar/page.tsx"), /cleanup=\{fundRowCleanup\(\)\}/);
});

test("fon fiyat grafiği: kırık adımı içeren aralıkta dönem değişimi yazılmaz", () => {
  const read = (f) => fs.readFileSync(new URL(f, import.meta.url), "utf8");
  assert.match(read("../components/PriceChart.tsx"), /const broken = breakDate !== null && pts\[0\]\[0\] < breakDate;/);
  assert.match(read("../app/fon/[kod]/page.tsx"), /breakDate=\{priceBreak\}/);
});

import { PRICE_BREAK_NOTE, ROW_DETAIL_MAX_GAP, cleanFundRows, rowDetailFix } from "./funds.ts";

test("liste satırı ayrıntıdan büyük ayrışıyorsa ayrıntıdaki getiriler yazılır (BTJ)", () => {
  // BTJ: toplu çağrı satırı −%89, fonun kendi günlük serisi +%12; günlük seride kırılma yok
  const btj = row({ code: "BTJ", category: "Serbest", detail: true, as_of: "2026-12-28", r1m: -90.2388, r3m: -91.4534, r6m: -90.8199, ytd: -89.3696, r1y: -89.3187, real_1y: -91.7885, vol: 20.17, mdd: -19.39, rank: 347, rank_of: 376 });
  const d = { returns: { "1m": 2.3334, "3m": -10.2226, "6m": -3.6909, ytd: 11.4457, "1y": 12.3351, "3y": null, "5y": null }, real_1y: -13.6394, category_rank: { rank: 231, of: 376, by: "1y" } };
  assert.equal(ROW_DETAIL_MAX_GAP, 25);
  const fix = rowDetailFix(btj, d);
  // kategori sırası uydurulmaz: evren satırındaki sıra bot tarafından zaten temiz getirilerden hesaplanır (ayrıntıdaki kopya eski günün paydasını taşır)
  assert.deepEqual(fix, { real_1y: -13.6394, r1m: 2.3334, r3m: -10.2226, r6m: -3.6909, ytd: 11.4457, r1y: 12.3351, r3y: null, r5y: null });
  const [b] = cleanFundRows([btj], { breaks: {}, fixes: { BTJ: fix } });
  assert.deepEqual([b.r1m, b.r1y, b.real_1y, b.rank, b.rank_of, b.vol, b.mdd], [2.3334, 12.3351, -13.6394, 347, 376, 20.17, -19.39]);
  // kategori sayfasındaki "en düşük getiri" seçimi artık BTJ değil
  const cat = cleanFundRows([btj, row({ code: "A", r1y: 40 }), row({ code: "C", r1y: -30 })], { breaks: {}, fixes: { BTJ: fix } });
  assert.equal(sortBy(cat.filter((f) => f.r1y !== null && !isTefasClosed(f)), "r1y", 1)[0].code, "C");
});

test("ayrıntıya uydurma: eşik altı fark ve uzun dönem farkı satırı değiştirmez; kırık seri boşaltması sonra uygulanır", () => {
  const d = (returns) => ({ returns: { "1m": null, "3m": null, "6m": null, ytd: null, "1y": null, "3y": null, "5y": null, ...returns }, real_1y: null, category_rank: null });
  assert.equal(rowDetailFix(row({ r1y: -1.1186, r1m: -15.7634 }), d({ "1y": 20.086, "1m": -0.2134 })), null); // 21,2 puan: eşiğin altında
  assert.equal(rowDetailFix(row({ r1y: 10 }), d({ "1y": 35 })), null); // tam 25: aşmıyor
  assert.notEqual(rowDetailFix(row({ r1y: 10 }), d({ "1y": 35.01 })), null);
  assert.equal(rowDetailFix(row({ r1y: 30, r5y: 2230.6 }), d({ "1y": 30, "5y": 2054.1 })), null); // 5 yıllıkta mutlak fark ölçüt değil
  assert.equal(rowDetailFix(row({ r1y: null }), d({ "1y": 50 })), null); // karşılaştırılacak değer yok
  const fix = rowDetailFix(row({ r1m: -37.3592, r1y: -51.7476 }), d({ "1m": 2.6362, "1y": -20.3414 })); // KLH: 1 ayda 40, 1 yılda 31 puan
  assert.deepEqual([fix.r1m, fix.r1y], [2.6362, -20.3414]);
  // uydurulan satırda günlük seri kırıksa boşaltma yine geçerli
  const [x] = cleanFundRows([row({ code: "X", as_of: "2026-12-28", r1y: -99 })], { breaks: { X: "2026-12-02" }, fixes: { X: { r1y: -98, r5y: 5 } } });
  assert.deepEqual([x.r1y, x.r5y], [null, null]);
});

test("kırık serili fon sayfasında tek açıklama cümlesi, yalnız kırılma varken", () => {
  const read = (f) => fs.readFileSync(new URL(f, import.meta.url), "utf8");
  assert.equal(PRICE_BREAK_NOTE, "Fiyat serisinde açıklanamayan bir sıçrama olduğu için bu sıçramayı içeren dönemlerin getirileri gösterilmiyor.");
  assert.match(read("../app/fon/[kod]/page.tsx"), /\{priceBreak !== null && <p [^>]*data-price-break-note>\{PRICE_BREAK_NOTE\}<\/p>\}/);
});

// ─── Bot ile ortak kural ───────────────────────────────────────────────────
// Bot kategori medyanını bu temizlikten geçen satırlardan hesaplar (bot/esham/fund_clean.py). Aynı vektörler iki tarafta
// koşar (bot/tests/test_fund_clean.py): kural bir tarafta değişirse diğer tarafın testi kırılır.
import { MIN_CATEGORY_FUNDS, buildFundRowCleanup } from "./funds.ts";
const VECTORS = JSON.parse(fs.readFileSync(new URL("./fund-clean-vectors.json", import.meta.url), "utf8"));

test("ortak vektörler: sabitler, kırılma günü ve dönem ölçütü bot ile aynı", () => {
  assert.deepEqual(VECTORS.constants, { price_break_low: PRICE_BREAK_LOW, price_break_high: PRICE_BREAK_HIGH, row_detail_max_gap: ROW_DETAIL_MAX_GAP, min_category_funds: MIN_CATEGORY_FUNDS });
  for (const v of VECTORS.last_price_break) assert.equal(lastPriceBreak(v.prices), v.want, JSON.stringify(v.prices));
  for (const v of VECTORS.last_implied_price_break) assert.equal(lastImpliedPriceBreak(v.dates, v.aum ?? undefined, v.shares ?? undefined), v.want, JSON.stringify(v));
  for (const v of VECTORS.period_broken) assert.equal(periodBroken(v.as_of, v.key, v.break), v.want, JSON.stringify(v));
  assert.ok(VECTORS.last_price_break.length >= 10 && VECTORS.period_broken.length >= 20);
});

test("ortak vektörler: temizlenen satırlar ve onlardan çıkan kategori medyanı bot ile aynı", () => {
  assert.ok(VECTORS.clean_and_median.length >= 5);
  for (const v of VECTORS.clean_and_median) {
    const cleanup = buildFundRowCleanup(v.rows, (code) => v.details[code] ?? null, v.series);
    assert.deepEqual(cleanup, { breaks: v.want.breaks, fixes: v.want.fixes }, v.name);
    const clean = cleanFundRows(v.rows, cleanup);
    assert.deepEqual(clean, v.want.rows, v.name);
    assert.deepEqual(Object.fromEntries(clean.map((f) => [f.code, f.r1y])), v.want.r1y, v.name);
    // botun medyan ölçütü: yalnız YAT, TEFAS'ta işlem görmeyen hariç, kategoride en az MIN_CATEGORY_FUNDS değer
    const by = {};
    for (const f of clean) if (f.fund_type === "YAT" && f.tefas_open !== false && f.r1y !== null) (by[f.category] ??= []).push(f.r1y);
    const med = {};
    for (const [cat, a] of Object.entries(by)) {
      if (a.length < MIN_CATEGORY_FUNDS) continue;
      a.sort((x, y) => x - y);
      med[cat] = Math.round((a.length % 2 ? a[(a.length - 1) / 2] : (a[a.length / 2 - 1] + a[a.length / 2]) / 2) * 100) / 100;
    }
    assert.deepEqual(med, v.want.category_median_1y, v.name);
  }
});

test("fon okuyucusu temizlik girdisini ortak kuraldan kurar (ayrı bir kopya yok)", () => {
  const data = fs.readFileSync(new URL("./funds-data.ts", import.meta.url), "utf8");
  assert.match(data, /cleanupCache = buildFundRowCleanup\(readUniverse\(\)\?\.funds \?\? \[\], readFund, loadFundSeriesDoc\(\)\);/);
  assert.doesNotMatch(data, /lastImpliedPriceBreak|rowDetailFix/);
});

// ─── Fon sayfası: getiri, medyan ve sıra aynı günün verisinden ──────────────
test("fon sayfası cümlesinin üç sayısı (getiri, kategori medyanı, sıra) aynı ayrıntı dosyasından gelir; evrendeki bugünkü değerlerle karıştırılmaz", () => {
  // IIH sınıfı: ayrıntı dosyası eski gün (getiri %5,82, o günün medyanı %4, sıra 60/171); evrende bugünkü medyan %7,64 ve satır getirisi %10,44.
  // Eski günün getirisini bugünün medyanıyla kıyaslamak fonu medyanın yanlış tarafında gösterirdi.
  const d = detail({ code: "IIH", as_of: "2026-12-22", returns: { "1m": 1, "3m": 2, "6m": 3, ytd: 4, "1y": 5.82, "3y": null, "5y": null }, category_median_1y: 4, category_rank: { rank: 60, of: 171, by: "1y" } });
  const text = describeFund(blankBrokenDetail(d, lastPriceBreak(d.prices))).join(" ");
  assert.match(text, /Son 1 yılda nominal getirisi %5,82\./);
  assert.match(text, /medyan 1 yıllık getirisi %4,00; fon bu medyanın 1,82 puan üzerinde/);
  assert.match(text, /kategorideki 171 fon arasında 1 yıllık getiriye göre 60\. sırada/); // medyanın üstünde ve üst yarıda: çelişmez
  // okuyucu ayrıntıyı evrenle harmanlamaz; sayfa medyanı ve sırayı ayrıntıdan yazar
  const read = (f) => fs.readFileSync(new URL(f, import.meta.url), "utf8");
  const loader = read("./funds-data.ts").split("export function loadFund(")[1].split("\n}")[0];
  assert.match(loader, /return raw \? blankBrokenDetail\(raw, lastPriceBreak\(raw\.prices\)\) : null;/);
  assert.doesNotMatch(loader, /[Uu]niverse/);
  assert.doesNotMatch(read("./funds.ts"), /withUniverseCategory/);
  const page = read("../app/fon/[kod]/page.tsx");
  assert.match(page, /const medianByPeriod = f\.category_median_1y;/);
  assert.match(page, /f\.category_rank \? `\$\{f\.category_rank\.rank\} \/ \$\{f\.category_rank\.of\}` : "—"/);
  assert.doesNotMatch(page, /loadFundUniverse\(\)\??\.category_median_1y/);
});
