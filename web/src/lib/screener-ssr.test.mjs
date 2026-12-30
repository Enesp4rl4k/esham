import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

// /hisseler tablosu derleme anında HTML'e basılmalı: arama motoru hisse bağlantılarını oradan izler.
// useSearchParams statik dışa aktarımda bileşeni tarayıcıya bırakır (HTML'de bağlantı kalmaz).
test("hisse tarayıcı ilk çizimde adres parametresine bağlı değil", () => {
  const src = readFileSync(new URL("../components/StockScreener.tsx", import.meta.url), "utf8");
  assert.doesNotMatch(src, /useSearchParams/);
  assert.match(src, /href=\{`\/hisse\/\$\{s\.ticker\}`\}/);
  const page = readFileSync(new URL("../app/hisseler/page.tsx", import.meta.url), "utf8");
  assert.doesNotMatch(page, /<Suspense/);
});
