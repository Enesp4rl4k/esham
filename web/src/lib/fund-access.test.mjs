import test from "node:test";
import assert from "node:assert/strict";
import { fundAccess, accessExplain, accessCounts, ACCESS_EXPLAIN_NITELIKLI } from "./fund-access.ts";

const f = (name, category = "Değişken") => ({ name, category });

test("Serbest kategori nitelikli sayılır", () => {
  assert.equal(fundAccess(f("ABC FON", "Serbest")), "nitelikli");
});
test("adında SERBEST geçen fon: büyük/küçük harf ve Türkçe", () => {
  assert.equal(fundAccess(f("GARANTİ PORTFÖY OTUZUNCU SERBEST (DÖVİZ) FON")), "nitelikli");
  assert.equal(fundAccess(f("Xyz Serbest Fon")), "nitelikli");
  assert.equal(fundAccess(f("xyz serbest (döviz) fon")), "nitelikli");
});
test("ÖZEL FON nitelikli sayılır", () => {
  assert.equal(fundAccess(f("ABC PORTFÖY ÖZEL FON")), "nitelikli");
  assert.equal(fundAccess(f("abc özel fon")), "nitelikli");
});
test("tam kelime değilse eşleşmez", () => {
  assert.equal(fundAccess(f("SERBESTLER PORTFÖY HİSSE FON")), "genel");
  assert.equal(fundAccess(f("ABC ÖZELFONLAR FON")), "genel");
});
test("boş/null ad", () => {
  assert.equal(fundAccess({ name: null, category: null }), "genel");
  assert.equal(fundAccess({ name: "", category: "" }), "genel");
  assert.equal(fundAccess({}), "genel");
});
test("açıklama ve sayımlar", () => {
  assert.equal(accessExplain(f("A", "Serbest")), ACCESS_EXPLAIN_NITELIKLI);
  assert.match(accessExplain(f("A")), /türetilmiştir/);
  const c = accessCounts([f("A", "Serbest"), f("B"), f("C SERBEST FON")]);
  assert.deepEqual(c, { all: 3, nitelikli: 2, genel: 1 });
});
