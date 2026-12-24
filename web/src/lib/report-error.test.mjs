import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { reportDate, reportText, reportXUrl } from "./report-error.ts";
import { findBanned } from "./neutral.ts";

const url = "https://ornek.test/hisse/THYAO";
const page = { source: "fiyat: Yahoo Finance; finansal tablolar: KAP", date: "fiyat 22 Aralık 2026, mali tablo dönemi 30 Eylül 2026" };

test("metin kod, rakam, kaynak, veri tarihi ve sayfa adresini taşır", () => {
  const t = reportText("THYAO", url, { label: "Fiyat", value: "333,50 ₺", source: "Yahoo Finance", date: reportDate("2026-12-22T21:09:54+00:00", true) }, page);
  assert.equal(
    t,
    `Hata bildirimi: THYAO\nRakam: Fiyat, sayfada 333,50 ₺\nKaynak: Yahoo Finance\nVeri tarihi: 23 Aralık 2026 00:09\n${url}\n@eshamcomtr`,
  );
});

test("rakam seçilmezse yer tutucu ve sayfa düzeyi kaynak/tarih yazılır", () => {
  const t = reportText("THYAO", url, null, page);
  assert.match(t, /^Hata bildirimi: THYAO\nRakam: \[hangi rakam\?\]\n/);
  assert.ok(t.includes(page.source) && t.includes(page.date));
});

test("tarih yoksa uydurulmaz", () => {
  assert.equal(reportDate(null), null);
  assert.equal(reportDate("bozuk"), null);
  assert.equal(reportDate("2026-09-30"), "30 Eylül 2026");
  assert.match(reportText("ABC", url, null, { source: "TEFAS", date: null }), /Veri tarihi: tarih bilinmiyor/);
});

test("X bağlantısı yalnız metni taşır ve gönderi sınırına sığar", () => {
  const t = reportText("THYAO", url, null, page);
  const x = new URL(reportXUrl(t));
  assert.equal(x.origin + x.pathname, "https://x.com/intent/post");
  assert.deepEqual([...x.searchParams.keys()], ["text"]);
  assert.equal(x.searchParams.get("text"), t);
  // X her adresi 23 karakter sayar
  assert.ok(t.replace(url, "x".repeat(23)).length <= 280, String(t.length));
});

test("metinler nötr; hisse ve fon sayfasında bileşen var", () => {
  assert.deepEqual(findBanned(readFileSync(new URL("../components/ReportError.tsx", import.meta.url), "utf8")), []);
  for (const p of ["../app/hisse/[ticker]/page.tsx", "../app/fon/[kod]/page.tsx"]) {
    assert.match(readFileSync(new URL(p, import.meta.url), "utf8"), /<ReportError\b/, p);
  }
});
