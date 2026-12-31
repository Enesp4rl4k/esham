import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync, existsSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { findBanned } from "./neutral.ts";
import { FORBIDDEN, MIN_SHARED_CONTEXT, dataCorpus, forbiddenIn, ownForbiddenIn } from "./visible-copy-scan.mjs";

// Görünen metinlerde (kaynak + varsa derlenmiş çıktı) geri dönmemesi gereken ifadeler: kalıplar ve veri/arayüz ayrımı
// visible-copy-scan.mjs içindedir. Tarama yalnız BİZİM yazdığımız arayüz metnini denetler; web/content ve
// web/public/data içinden sayfaya aynen taşınan kaynak metni (KAP başlığı, haber başlığı, rapor gövdesi) denetlenmez.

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

const contentRoot = fileURLToPath(new URL("../../content/", import.meta.url));
const dataRoot = fileURLToPath(new URL("../../public/data/", import.meta.url));
const isText = (n) => /\.(html|xml|txt|json|md)$/.test(n);

test("kaynak: görünen metinlerde değer yargısı / 'yapay zeka destekli' ifadeleri yok", () => {
  const hits = walk(srcRoot, isSource).flatMap((f) => forbiddenIn(readFileSync(f, "utf-8")).map((m) => `${f}: ${m}`));
  assert.deepEqual(hits, []);
});

test("derlenmiş çıktı (varsa): bizim metnimizde aynı ifadeler yok (kaynak verisinden aynen gelen metin sayılmaz)", { skip: !existsSync(outRoot) }, () => {
  const corpus = dataCorpus([contentRoot, dataRoot].filter(existsSync).flatMap((d) => walk(d, isText)).map((f) => readFileSync(f, "utf-8")));
  const hits = walk(outRoot, (n) => /\.(html|xml|txt|json)$/.test(n)).flatMap((f) => ownForbiddenIn(readFileSync(f, "utf-8"), corpus).map((m) => `${f}: ${m}`));
  assert.deepEqual(hits, []);
});

test("veri/arayüz ayrımı: gerçek KAP başlığı ve rapor gövdesi alarm vermez; bizim cümlemiz ve tek başına etiket yine yakalanır", () => {
  const kap = "ARD GRUP BİLİŞİM TEKNOLOJİLERİ A.Ş.: Yapay Zekâ Destekli Güvenlik Cihazları ile Toplu Taşıma Araçlarının Dijital Dönüşümü";
  const report = JSON.stringify({ title: kap, body: "### Bağlam\nKredi notu, şirketi rakiplerine kıyasla **daha avantajlı** finansman koşullarına eriştirebilir.\n\nBildirimde Hedef Fiyat açıklanmadı." });
  const news = JSON.stringify({ title: "Ev ofisinizi daha akıllı hale getirebilecek yapay zeka destekli altı cihaz" });
  const corpus = dataCorpus([report, news, JSON.stringify({ title: "Temiz başlık" })]);
  assert.equal(corpus.length, 2); // ifade içermeyen veri saklanmaz
  const own = (html) => ownForbiddenIn(html, corpus);

  // kaynak verisi: başlık, kısaltılmış/ekli başlık, markdown'dan çevrilmiş gövde, RSC yükü, HTML varlığı
  assert.deepEqual(own(`<h2 class="t">${kap}</h2>`), []);
  assert.deepEqual(own("<title>ARD GRUP BİLİŞİM TEKNOLOJİLERİ A.Ş.: Yapay Zekâ Destekli Güvenlik Cihazları | eSHAM</title>"), []);
  assert.deepEqual(own("<li><strong>ARD GRUP BİLİŞİM TEKNOLOJİLERİ A.Ş.: Yapay Zekâ Destekli Güvenlik Cihazları ile Toplu…</strong> — Yeni İş İlişkisi</li>"), []);
  assert.deepEqual(own("<p>Kredi notu, şirketi rakiplerine kıyasla <strong>daha avantajlı</strong> finansman koşullarına eriştirebilir.</p>"), []);
  assert.deepEqual(own('self.__next_f.push([1,"{\\"title\\":\\"ARD GRUP B\\u0130L\\u0130\\u015e\\u0130M TEKNOLOJ\\u0130LER\\u0130 A.\\u015e.: Yapay Zek\\u00e2 Destekli G\\u00fcvenlik Cihazlar\\u0131 ile Toplu\\"}"])'), []);
  assert.deepEqual(own('<meta name="description" content="Ev ofisinizi daha akıllı hale getirebilecek yapay zeka destekli alt&#x131; cihaz"/>'), []);
  assert.deepEqual(own(`<a href="/rapor/x">${kap}</a><span>Yeni İş İlişkisi</span>`), []);

  // bizim metnimiz: çevresi veride geçmeyen cümle, aynı sözcükler veride olsa bile yakalanır
  assert.deepEqual(own("<p>eSHAM, yapay zeka destekli analiz platformudur.</p>"), ["yapay zeka destekli"]);
  assert.deepEqual(own("<p>Yapay zeka destekli özetimiz hazır.</p>"), ["Yapay zeka destekli"]);
  assert.deepEqual(own("<th>Hedef Fiyat</th><td>12,50 TL</td>"), ["Hedef Fiyat"]); // veride "Bildirimde Hedef Fiyat açıklanmadı" var; etiket yine bizim
  assert.deepEqual(own("<p>Bu fon rakiplerinden daha avantajlı.</p>"), ["daha avantajlı"]);
  assert.deepEqual(own("<span>Düşük = ucuz</span>"), ["Düşük = ucuz"]);
  // aynı sayfada ikisi birden: yalnız bizimki kalır
  assert.deepEqual(own(`<h2>${kap}</h2><p>Yapay zeka destekli analiz</p>`), ["Yapay zeka destekli"]);
  // veri derlemi yoksa hiçbir eşleşme veriye sayılmaz
  assert.deepEqual(ownForbiddenIn(`<h2>${kap}</h2>`, []), ["Yapay Zekâ Destekli"]);
  assert.deepEqual(forbiddenIn(`<h2>${kap}</h2>`), ["Yapay Zekâ Destekli"]);
  assert.ok(MIN_SHARED_CONTEXT >= 16 && FORBIDDEN.length >= 12); // eşik düşürülürse/kalıp silinirse bu test bilerek kırılır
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
