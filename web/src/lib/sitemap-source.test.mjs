import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const src = readFileSync(new URL("../app/sitemap.ts", import.meta.url), "utf-8");
// Yorumlar dışındaki kod: kural kodu bağlar, açıklamayı değil.
const code = src.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");

test("site haritası: lastModified derleme anı olamaz (new Date() / Date.now() yok)", () => {
  assert.doesNotMatch(code, /new Date\(\s*\)/);
  assert.doesNotMatch(code, /Date\.now\(/);
});

test("site haritası: /arama listelenmez (sorgusuz hali içeriksiz araç sayfası)", () => {
  assert.doesNotMatch(code, /\/arama\b/);
});
