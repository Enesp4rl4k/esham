import test from "node:test";
import assert from "node:assert/strict";
import { bulletinSummaryView, dataDateNote, regionalNoDiffNote } from "./turib-summary.ts";

const good = { totalVolumeTon: 10, totalVolumeTonStr: "10,0 Ton", totalValueTl: 100, totalValueTlStr: "100 ₺", asOf: "2026-01-05" };

test("sıfır ya da boş özet sıfır diye değil 'Veri yok' diye gösterilir", () => {
  const zero = { totalVolumeTon: 0, totalVolumeTonStr: "0,0 Ton", totalValueTl: 0, totalValueTlStr: "0 ₺", asOf: null };
  for (const s of [zero, {}, undefined]) {
    assert.deepEqual(bulletinSummaryView(s), { volume: "Veri yok", value: "Veri yok", dateNote: null });
  }
});

test("özet kendi veri tarihiyle gösterilir; taşınan değer 'güncel değil' der", () => {
  assert.deepEqual(bulletinSummaryView(good), { volume: "10,0 Ton", value: "100 ₺", dateNote: "Veri tarihi: 2026-01-05" });
  assert.equal(bulletinSummaryView({ ...good, stale: true }).dateNote, "Veri tarihi: 2026-01-05 · güncel değil (son geçerli değer)");
});

test("eksik ürünlü toplam kapsamıyla yazılır, tam toplamda ek not yoktur", () => {
  const s = { totalVolumeTon: 10, totalVolumeTonStr: "10,0 Ton", totalValueTl: 100, totalValueTlStr: "100 ₺", asOf: "2026-01-05", expectedProductCount: 4 };
  assert.equal(bulletinSummaryView({ ...s, productCount: 2 }).dateNote, "Kapsam: 2/4 ürün · Veri tarihi: 2026-01-05");
  assert.equal(bulletinSummaryView({ ...s, productCount: 4 }).dateNote, "Veri tarihi: 2026-01-05");
});


test("endeks tarih satırı verinin tarihini yazar, koşu tarihini değil", () => {
  assert.equal(dataDateNote([{ asOf: "2026-01-05" }, { asOf: "2026-01-05" }]), "Veri tarihi: 2026-01-05");
  assert.equal(
    dataDateNote([{ asOf: "2026-01-05", stale: true }, { asOf: "2026-01-02", stale: true }]),
    "Veri tarihi: 2026-01-02 – 2026-01-05 · güncel değil (son geçerli değer)",
  );
  assert.equal(dataDateNote([{}]), null);
});

test("depo karşılaştırılıp fark çıkmadıysa söylenir; karşılaştırma yoksa not yok", () => {
  assert.equal(
    regionalNoDiffNote({ date: "2026-01-05", scannedDepots: 7, opportunities: [] }),
    "Bölgesel arbitraj taraması: fark bulunmadı (7 depo tarandı, veri tarihi 2026-01-05).",
  );
  assert.equal(regionalNoDiffNote({ opportunities: [] }), null);
  assert.equal(regionalNoDiffNote({ date: "2026-01-05", opportunities: [] }), null);
});
