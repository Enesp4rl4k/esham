import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { DESC_MAX, TITLE_MAX } from "./seo.ts";
import { FOOTER_TAGLINE, HOME_TITLE, PROMISE_H1, promiseDescription, stocksPhrase } from "./site-copy.ts";

test("başlık ≤60, açıklama ≤155 (en kötü durum: 4 haneli hisse sayısı)", () => {
  assert.ok(HOME_TITLE.length <= TITLE_MAX, HOME_TITLE);
  assert.ok(promiseDescription(9999).length <= DESC_MAX);
  assert.ok(promiseDescription(null).length <= DESC_MAX);
});

test("sayı veriden gelir: 594 sabit yazılmaz", () => {
  assert.match(promiseDescription(612), /^612 BIST hissesinin/);
  assert.equal(stocksPhrase(612), "612 hissenin");
  assert.equal(stocksPhrase(null), "Hisselerin");
  for (const f of ["site-copy.ts", "seo.ts"]) assert.ok(!/\b594\b/.test(readFileSync(new URL(`./${f}`, import.meta.url), "utf8")));
});

test("vaat her yüzeyde aynı: h1, başlık, alt bilgi ve eski ifadeler yok", () => {
  assert.equal(PROMISE_H1, "Her hisseyi rakamlarla anla.");
  assert.ok(HOME_TITLE.includes("Her hisseyi rakamlarla anla"));
  assert.ok(FOOTER_TAGLINE.includes("kaynağı ve tarihi yanında yazar"));
  assert.ok(promiseDescription(594).includes("kaynağı ve tarihi yanında yazar"));
  const layout = readFileSync(new URL("../app/layout.tsx", import.meta.url), "utf8");
  assert.ok(!/İstihbarat Platformu|Kamuya Açık Bildirim ve Veri Özetleri/.test(layout));
  assert.ok(!/canonical:\s*"\/"/.test(layout), "kök düzende sabit canonical olmamalı");
});
