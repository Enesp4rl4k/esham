// Site–bot tarafsız dil eşliği (Python tarafı: bot/tests/test_neutral_parity.py; aynı örnekler).
// 1) Botun gömülü tavsiye dedektörünün (bot/esham/evals/checks.py ADVICE_PATTERNS) yakaladığı kalıpları ortak kurallar da
//    yakalar; meşru cümleler geçer (neutral-vectors.json → site_bot_parity).
// 2) Sitenin kendi metin taramasındaki (visible-copy-scan.mjs FORBIDDEN) tavsiye/yargı ifadeleri ortak kurallarda da
//    yasaktır: bot aynı ifadeyi üretirse yayın öncesi süzülür. Yalnız siteye özgü (tavsiye olmayan) kalıplar adıyla sayılır.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { findBanned } from "./neutral.ts";
import { FORBIDDEN, forbiddenIn } from "./visible-copy-scan.mjs";

const parity = JSON.parse(readFileSync(new URL("./neutral-vectors.json", import.meta.url), "utf-8")).site_bot_parity;

test("eşlik: botun gömülü dedektörünün yakaladığı tavsiye kalıplarını site de yakalar", () => {
  const missed = parity.block.filter((t) => findBanned(t).length === 0);
  assert.deepEqual(missed, []);
  assert.ok(parity.block.length >= 25);
});

test("eşlik: meşru cümleler sitede de geçer", () => {
  const over = parity.keep.filter((t) => findBanned(t).length > 0).map((t) => [t, findBanned(t)]);
  assert.deepEqual(over, []);
  assert.ok(parity.keep.length >= 12);
});

test("eşlik: bilinen fark — botun gömülü dedektörü daha sıkı; ortak kurallar bu meşru cümleleri geçirir", () => {
  const over = parity.bot_stricter.filter((t) => findBanned(t).length > 0).map((t) => [t, findBanned(t)]);
  assert.deepEqual(over, []);
});

// FORBIDDEN kalıbı (kaynak metni) → ortak kurallarda da yakalanması gereken örnekler. Büyük harfli biçim de sınanır:
// FORBIDDEN ham metne bakar, ortak süzgeç Türkçe katlama yapar.
const ADVICE_SAMPLES = new Map([
  ["(düşük|yüksek)\\s*=\\s*(ucuz|pahalı|verimli|kârlı|fazla ödeme|az borçlu)", ["Düşük = ucuz", "YÜKSEK = PAHALI"]],
  ["medyandan (iyi|zayıf)", ["F/K medyandan iyi", "MEDYANDAN ZAYIF"]],
  ["daha avantajlı", ["Daha avantajlı konumda", "DAHA AVANTAJLI"]],
  ["(düşük|yüksek) iyi\\)", ["Borç/Özkaynak (düşük iyi)", "ROE (YÜKSEK İYİ)"]],
  ["ucuzluğa işaret|ucuzluk işareti", ["Ucuzluğa işaret eder", "UCUZLUK İŞARETİ"]],
  ["Yüksek Prim Potansiyeli|Piyasada Pahalı", ["Yüksek Prim Potansiyeli", "Piyasada Pahalı", "PİYASADA PAHALI"]],
  ["\\bUcuz hisse(ler)?\\b", ["Ucuz hisse", "UCUZ HİSSELER"]],
  // "Hedef Değer" etiketi tek başına yalnız sitenin kendi listesinde yasaktır ("hedef değerlendirmesi", "enflasyon hedef
  // değeri" gibi meşru kullanımlar yüzünden); ortak kural yalnız hisse bağlamını ve "Hedef Değer: 150 TL" biçimini yakalar.
  ["Hedef Fiyat|Hedef Değer", ["Hedef Fiyat", "Hedef Değer: 150 TL", "HİSSE BAŞINA HEDEF DEĞER"]],
]);
// Tavsiye/yargı olmayan, yalnız sitenin kendi vaadi/etiketiyle ilgili kalıplar: ortak süzgeçte karşılığı YOKTUR
// (gerçek KAP başlıklarında geçebilir; bkz. visible-copy.test.mjs).
const SITE_ONLY = [
  "yapay zeka (destekli|ile analiz|tarafından otomatik)",
  "yapay zekâ (destekli|ile analiz)",
  "Anlık fiyat",
  "Kamuya Açık Bildirim ve Veri Özetleri|İstihbarat Platformu",
];

test("eşlik: sitenin metin taramasındaki tavsiye ifadeleri ortak kurallarda da yasak", () => {
  for (const rx of FORBIDDEN) {
    if (SITE_ONLY.includes(rx.source)) continue;
    const samples = ADVICE_SAMPLES.get(rx.source);
    assert.ok(samples, `yeni FORBIDDEN kalıbı sınıflandırılmamış (ADVICE_SAMPLES ya da SITE_ONLY): ${rx.source}`);
    assert.ok(forbiddenIn(samples[0]).length > 0, samples[0]);
    for (const t of samples) assert.ok(findBanned(t).length > 0, `ortak kurallar kaçırdı: ${t}`);
  }
  assert.ok(forbiddenIn("Hedef Değer").length > 0); // etiket sitenin kendi listesinde hâlâ yakalanır
  for (const t of ["Yıl sonu hedef değerlendirmesi yapıldı.", "Enflasyon hedef değeri yüzde 5."]) {
    assert.deepEqual(findBanned(t), [], t);
  }
  assert.equal(ADVICE_SAMPLES.size + SITE_ONLY.length, FORBIDDEN.length);
});
