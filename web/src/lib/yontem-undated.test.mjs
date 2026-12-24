import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dataDateNote } from "./turib-summary.ts";

const page = readFileSync(new URL("../components/DataStatusTable.tsx", import.meta.url), "utf8")
  .replaceAll("&quot;", '"')
  .replace(/\s+/g, " ");

test("/yontem tarihsiz veri iddiası davranışla uyumlu: etiketlenir, güncel sayılmaz", () => {
  assert.ok(page.includes('Kaynağı tarih vermeyen veri gösterilirse "tarih bilinmiyor" diye etiketlenir ve güncel sayılmaz.'));
  assert.ok(!/tarihsiz veri yayınlanmaz/i.test(page));
  const note = dataDateNote([{ stale: true }]);
  assert.match(note, /tarihi bilinmiyor/);
  assert.match(note, /güncel değil/);
});
