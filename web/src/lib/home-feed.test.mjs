import test from "node:test";
import assert from "node:assert/strict";
import { isHomeFeedItem, isKapSummary, isTurkishTitle, noticeKind, selectHomeFeed } from "./home-feed.ts";

const rep = (extra = {}) => ({
  slug: "x", title: "AKBANK T.A.Ş.: Yurtdışı Piyasalara Tahvil İhracı", category: "bist", summary: "", body: "", publishedAt: "2026-12-15T01:03:00Z",
  author: "Esham AI", aiGenerated: true, sources: ["KAP", "AKBNK"], tags: ["AKBNK", "KAP", "BIST"], ...extra,
});

test("KAP bildirimi özeti ana sayfa akışına girer; kaynak ve tarih zorunlu", () => {
  assert.equal(isHomeFeedItem(rep()), true);
  assert.equal(isHomeFeedItem(rep({ sources: [] })), false);
  assert.equal(isHomeFeedItem(rep({ publishedAt: "" })), false);
});

test("küresel haber, kripto, teknoloji, gündem akışa girmez (izinli kategori listesi)", () => {
  for (const category of ["global", "kripto", "teknoloji", "gundem", "viop"]) {
    assert.equal(isHomeFeedItem(rep({ category, tags: ["KAP"], title: "Küresel piyasalar güne düşüşle başladı" })), false, category);
  }
});

test("KAP etiketi olmayan şablon raporlar (sabah bülteni, makro) akışta değil", () => {
  assert.equal(isHomeFeedItem(rep({ title: "BIST & Küresel Piyasalar Sabah Raporu", tags: ["BIST100", "Sabah Raporu", "Makro"], sources: ["KAP", "BIST", "Ekonomik Takvim"] })), false);
});

test("eski (yalın görünümlü) kayıtlar ana sayfaya girmez", () => {
  assert.equal(isHomeFeedItem(rep({ legacyMinimal: true })), false);
});

test("İngilizce başlık elenir, Türkçe başlık kalır", () => {
  assert.equal(isTurkishTitle("Trezor says more data leaked from Skladon, affecting 114K customers"), false);
  assert.equal(isTurkishTitle("S&P 500 önceki kapanışa göre -%1,15 (6.984,58)."), true);
  assert.equal(isTurkishTitle("AKBANK T.A.Ş.: Yurtdışı Piyasalara Tahvil İhracı"), true);
  assert.equal(isHomeFeedItem(rep({ title: "Trezor says more data leaked from Skladon" })), false);
});

test("fon veri notu (TEFAS etiketi) akışa girebilir", () => {
  assert.equal(isHomeFeedItem(rep({ title: "Fon verisi güncellendi", tags: ["TEFAS", "Fon"], sources: ["TEFAS"] })), true);
});

test("selectHomeFeed sırayı korur ve limit uygular", () => {
  const list = [rep({ slug: "a" }), rep({ slug: "b", category: "kripto" }), rep({ slug: "c" }), rep({ slug: "d" })];
  assert.deepEqual(selectHomeFeed(list, 2).map((r) => r.slug), ["a", "c"]);
});

test("uyarı türü: yalnızca gerçek KAP bildirimi özeti 'KAP' uyarısı alır (sabah bülteni KAP kaynağı listelese de)", () => {
  assert.equal(noticeKind(rep()), "kap");
  assert.equal(noticeKind(rep({ kap: { url: "https://www.kap.org.tr/x" }, tags: [] })), "kap");
  assert.equal(noticeKind(rep({ tags: ["BIST100", "Sabah Raporu"], sources: ["KAP", "BIST", "Ekonomik Takvim"] })), "generic");
  assert.equal(noticeKind(rep({ category: "viop", tags: ["VİOP"], sources: ["TradingView", "Takasbank"] })), "generic");
  assert.equal(isKapSummary(rep({ category: "ipo", tags: ["Halka Arz"], sources: ["KAP", "İzahname"] })), true);
});
