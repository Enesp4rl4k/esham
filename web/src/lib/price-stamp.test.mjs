import test from "node:test";
import assert from "node:assert/strict";
import { priceStampLabel } from "./price-stamp.ts";

test("fiyat etiketi verinin zaman damgasını Türkiye saatiyle yazar ve 'anlık' demez", () => {
  const t = priceStampLabel("2026-12-11T07:55:21+00:00");
  assert.equal(t, "Fiyat: 11 Aralık 2026 10:55 itibarıyla");
  assert.ok(!/anlık/i.test(t));
});

test("zaman damgası yoksa bunu açıkça söyler", () => {
  assert.match(priceStampLabel(undefined), /veri zamanı bilinmiyor/);
  assert.match(priceStampLabel("bozuk"), /veri zamanı bilinmiyor/);
});
