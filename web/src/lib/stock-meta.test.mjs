import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { stockMeta } from "./stock-meta.ts";

test("KAP kaydı olmayan hissede KAP bildirimi vaat edilmez", () => {
  const meta = stockMeta("AAAAA", "A A.Ş.", false);
  assert.doesNotMatch(Object.values(meta).join(" "), /\bKAP\b/i);
  assert.match(meta.description, /\$AAAAA \(A A\.Ş\.\)/);
});

test("KAP kaydı olan hissede metin eskisi gibi", () => {
  const meta = stockMeta("AAAAA", "A A.Ş.", true);
  assert.equal(
    meta.description,
    "Borsa İstanbul $AAAAA (A A.Ş.) hissesine ait finansal tablolar, bilanço çarpanları, temettü bilgisi ve KAP bildirim özetleri.",
  );
  assert.equal(meta.title, "$AAAAA Hisse: Finansallar, Oranlar & KAP Bildirimleri");
});

test("hisse sayfası metinleri stockMeta'dan alır, KAP vaadini elle yazmaz", () => {
  const page = readFileSync(new URL("../app/hisse/[ticker]/page.tsx", import.meta.url), "utf-8");
  assert.match(page, /stockMeta\(/);
  assert.doesNotMatch(page, /KAP bildirim özetleri|KAP geçmişi|& KAP Bildirimleri/);
});

test("rapor sayfası boş kaynak listesinde satırı gizlemez", () => {
  const page = readFileSync(new URL("../app/rapor/[slug]/page.tsx", import.meta.url), "utf-8");
  assert.match(page, /reportSourcesText\(report\.sources\)/);
  assert.doesNotMatch(page, /report\.sources\.length > 0/);
});
