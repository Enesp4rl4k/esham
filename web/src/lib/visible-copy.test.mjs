import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync, existsSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { findBanned } from "./neutral.ts";
import { DATA_EXEMPT, FORBIDDEN, MIN_SIDE_CONTEXT, forbiddenIn, ownForbiddenIn, titleCorpus } from "./visible-copy-scan.mjs";

// Görünen metinlerde (kaynak + varsa derlenmiş çıktı) geri dönmemesi gereken ifadeler; kalıplar visible-copy-scan.mjs içinde.
// Derlenmiş çıktıda bütün kalıplar koşulsuz yasaktır. Tek istisna "yapay zeka/zekâ destekli" ailesidir: eşleşme, bir raporun
// başlık alanından ya da gövdesindeki alıntı başlık satırından (KAP bildirimi başlığı) aynen geliyorsa bizim iddiamız değildir.
const srcRoot = fileURLToPath(new URL("../", import.meta.url));
const outRoot = fileURLToPath(new URL("../../out/", import.meta.url));

function walk(dir, accept, acc = []) {
  for (const n of readdirSync(dir)) {
    const p = join(dir, n);
    if (statSync(p).isDirectory()) walk(p, accept, acc);
    else if (accept(n)) acc.push(p);
  }
  return acc;
}

const isSource = (n) => /\.(ts|tsx)$/.test(n) && !/\.test\./.test(n);

const reportsRoot = fileURLToPath(new URL("../../content/reports/", import.meta.url));

test("kaynak: görünen metinlerde değer yargısı / 'yapay zeka destekli' ifadeleri yok", () => {
  const hits = walk(srcRoot, isSource).flatMap((f) => forbiddenIn(readFileSync(f, "utf-8")).map((m) => `${f}: ${m}`));
  assert.deepEqual(hits, []);
});

test("derlenmiş çıktı (varsa): aynı ifadeler yok (alıntılanan bildirim başlığındaki 'yapay zeka destekli' dışında)", { skip: !existsSync(outRoot) }, () => {
  const corpus = titleCorpus(existsSync(reportsRoot) ? walk(reportsRoot, (n) => n.endsWith(".json")).map((f) => readFileSync(f, "utf-8")) : []);
  const hits = walk(outRoot, (n) => /\.(html|xml|txt|json)$/.test(n)).flatMap((f) => ownForbiddenIn(readFileSync(f, "utf-8"), corpus).map((m) => `${f}: ${m}`));
  assert.deepEqual(hits, []);
});

test("başlık istisnası dar: gerçek KAP başlığı geçer; bizim cümlelerimiz ve rapor gövdesindeki yorum yakalanır", () => {
  const kap = "ARD GRUP BİLİŞİM TEKNOLOJİLERİ A.Ş.: Yapay Zekâ Destekli Yazılım ve Donanım Ürünleri Sözleşme İmzalanması hk.";
  // Gerçek dosyalardaki biçimler: günlük raporun gövdesinde alıntı başlık satırı; haber raporunun başlık alanı; yorum gövdeleri.
  const reports = [
    { title: "BIST & Küresel Piyasalar: Günün Raporu", body: `### KAP\n- **X A.Ş.: Bağlı ortaklık kararı** — Özel Durum Açıklaması\n- **${kap}** — Yeni İş İlişkisi\n` },
    { title: "Ev ofisinizi daha akıllı hale getirebilecek yapay zeka destekli altı cihaz", body: "Not alan kişilerden web kameralarına kadar yapay zeka destekli altı gadget burada." },
    { title: "FORTE: sermaye artırımı", body: "Ancak, Techfor'un yapay zeka destekli robotik otomasyon, inşaat teknolojileri ve veri merkezi alanları öne çıkıyor." },
    { title: "Kredi notu", body: "Bu fon mevduata göre daha avantajlı olabilir. Not, şirketi rakiplerine kıyasla daha avantajlı bir konuma getirir. Şirket daha avantajlı bir konumdadır." },
    { title: "Bedelsiz", body: "Yüksek oranlı bedelsiz artırım genellikle “ucuz hisse” algısı yaratsa da operasyon değişmez." },
    { title: "Temiz başlık", body: "Temiz gövde." },
  ].map((r) => JSON.stringify(r));
  const corpus = titleCorpus(reports);
  assert.equal(corpus.length, 2); // yalnız başlık alanı ve alıntı başlık satırı; yorum gövdeleri derleme girmez
  const own = (html) => ownForbiddenIn(html, corpus);

  // geçmeli: gerçek KAP başlığı (sayfa, RSC yükü, kısaltılmış biçim, HTML varlığı) ve haber başlığı
  assert.deepEqual(own(`<li><strong class="t">${kap}</strong> — Yeni İş İlişkisi</li>`), []);
  assert.deepEqual(own("- **ARD GRUP BİLİŞİM TEKNOLOJİLERİ A.Ş.: Yapay Zekâ Destekli Yazılım ve Donanım Ürünleri Sözleşme İmz…"), []);
  assert.deepEqual(own('{\\"children\\":\\"ARD GRUP B\\u0130L\\u0130\\u015e\\u0130M TEKNOLOJ\\u0130LER\\u0130 A.\\u015e.: Yapay Zek\\u00e2 Destekli Yaz\\u0131l\\u0131m ve Donan\\u0131m\\"}'), []);
  assert.deepEqual(own("<title>Ev ofisinizi daha akıllı hale getirebilecek yapay zeka destekli alt&#x131; cihaz | eSHAM</title>"), []);

  // yakalanmalı: incelemede istisnadan geçebilen beş cümle (bitişikleri rapor gövdelerinde aynen var)
  assert.deepEqual(own("<p>Bu fon mevduata göre daha avantajlı olabilir.</p>"), ["daha avantajlı"]);
  assert.deepEqual(own("<p>Düşük F/K'lı hisse, rakiplerine kıyasla daha avantajlı.</p>"), ["daha avantajlı"]);
  assert.deepEqual(own("<p>Düşük PD/DD: şirket daha avantajlı bir konumdadır.</p>"), ["daha avantajlı"]);
  assert.deepEqual(own("<p>eSHAM özetleri yapay zeka destekli robotik otomasyon ile hazırlanır.</p>"), ["yapay zeka destekli"]);
  assert.deepEqual(own("<p>Yüksek oranlı bedelsiz artırım genellikle “ucuz hisse” fırsatıdır.</p>"), ["ucuz hisse"]);

  // yakalanmalı: yorum gövdesinden aynen taşınan cümle (botun ürettiği yorum istisna değildir)
  assert.deepEqual(own("<p>Ancak, Techfor'un yapay zeka destekli robotik otomasyon, inşaat teknolojileri ve veri merkezi alanları öne çıkıyor.</p>"), ["yapay zeka destekli"]);
  assert.deepEqual(own("<p>Not, şirketi rakiplerine kıyasla daha avantajlı bir konuma getirir.</p>"), ["daha avantajlı"]);
  // yakalanmalı: başlıkla yalnız TEK yanı ortak olan cümle (iki yanda ayrı ayrı en az 8 harf/rakam gerekir)
  assert.deepEqual(own("<p>Sitemiz yapay zeka destekli altı cihaz karşılaştırması sunar.</p>"), ["yapay zeka destekli"]);
  assert.deepEqual(own("<p>Ev ofisinizi daha akıllı hale getirebilecek yapay zeka destekli özetlerimiz.</p>"), ["yapay zeka destekli"]);
  assert.deepEqual(own("<p>Yapay zeka destekli analiz</p>"), ["Yapay zeka destekli"]);
  // yakalanmalı: istisna ailesi dışındaki kalıp, başlıkta aynen geçse bile
  const withTarget = titleCorpus([JSON.stringify({ title: "ABC Yatırım: XYZ için Hedef Fiyat güncellemesi yapay zeka destekli model ile açıklandı", body: "" })]);
  assert.deepEqual(ownForbiddenIn("<h2>ABC Yatırım: XYZ için Hedef Fiyat güncellemesi yapay zeka destekli model ile açıklandı</h2>", withTarget), ["Hedef Fiyat"]);
  // aynı sayfada ikisi birden: yalnız bizimki kalır; derlem boşsa hiçbir eşleşme istisna değildir
  assert.deepEqual(own(`<h2>${kap}</h2><p>Yapay zeka destekli analiz</p>`), ["Yapay zeka destekli"]);
  assert.deepEqual(ownForbiddenIn(`<h2>${kap}</h2>`, []), ["Yapay Zekâ Destekli"]);
  // istisna genişletilirse/eşik düşürülürse/kalıp silinirse bu test bilerek kırılır
  assert.deepEqual(DATA_EXEMPT.map((rx) => rx.source), ["yapay zeka (destekli|ile analiz|tarafından otomatik)", "yapay zekâ (destekli|ile analiz)"]);
  assert.ok(MIN_SIDE_CONTEXT >= 8 && FORBIDDEN.length >= 12);
});

test("üretilmiş metin süzgeci aynı ifadeleri yakalar; olgusal tanım ve şirket adı serbest", () => {
  for (const t of ["Düşük = ucuz", "Yüksek = verimli", "Düşük F/K = ucuz", "Yüksek = fazla ödeme", "Düşük = az borçlu"]) {
    assert.ok(findBanned(t).length > 0, t);
  }
  // Konusu yapay zekâ olan gerçek bildirimler süzgeçten geçer; "yapay zeka destekli" yasağı yalnız sitenin kendi metni için (FORBIDDEN).
  for (const t of ["ASELSAN A.Ş.: Yapay Zeka Destekli Analiz Platformu İçin Sözleşme İmzalanması", "Fiyat / hisse başına kâr", "MEGA METAL Sanayi ve Ticaret A.Ş.", "/hisseler/tarama/dusuk-fk"]) {
    assert.deepEqual(findBanned(t), [], t);
  }
});

test("derlenmiş çıktı (varsa): İsvea eski raporlarının sayfalarında yanlış hisse kodu yok", { skip: !existsSync(outRoot) }, () => {
  const pages = walk(join(outRoot, "rapor"), (n) => n.endsWith(".html") || n.endsWith(".txt")).filter((f) => f.includes("isvea-seramik"));
  assert.ok(pages.length > 0);
  assert.deepEqual(pages.filter((f) => readFileSync(f, "utf-8").includes("AYX")), []);
});
