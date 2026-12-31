// Saatten bağımsız: "şimdi" her testte sabit bir andır.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { FIXED_HOLIDAYS, MARKET_CLOSED_LABEL, isMarketHoliday, phaseLabel, trDateKey, trTimeValue } from "./session-phase.ts";

const at = (iso) => new Date(iso);
const ACTIVE = "Sürekli Müzayede Seansı Aktif (10:00 - 18:00)";

test("işlem gününde faz saate göre belirlenir", () => {
  assert.equal(phaseLabel(at("2026-12-30T09:00:00+03:00")), "Seans Öncesi & Açılış Müzayedesi (08:30 - 09:55)");
  assert.equal(phaseLabel(at("2026-12-30T11:00:00+03:00")), ACTIVE); // çarşamba
  assert.equal(phaseLabel(at("2026-12-30T18:05:00+03:00")), "Kapanış Müzayedesi Seansı (18:00 - 18:10)");
  assert.equal(phaseLabel(at("2026-12-30T20:00:00+03:00")), "VİOP Akşam Seansı (19:00 - 23:00)");
  assert.equal(phaseLabel(at("2026-12-30T03:00:00+03:00")), MARKET_CLOSED_LABEL);
});

test("resmî tatilde seans saatinde 'aktif' denmez (1 Ocak 2027 cuma)", () => {
  for (const hour of ["09:00", "11:00", "15:30", "18:05", "20:00"]) {
    assert.equal(phaseLabel(at(`2027-01-01T${hour}:00+03:00`)), MARKET_CLOSED_LABEL, hour);
  }
  // sabit tatillerin hepsi, 2027'de hafta içine denk gelen yıl için de
  for (const md of FIXED_HOLIDAYS) assert.equal(phaseLabel(at(`2027-${md}T11:00:00+03:00`)), MARKET_CLOSED_LABEL, md);
  assert.deepEqual([...FIXED_HOLIDAYS], ["01-01", "04-23", "05-01", "05-19", "07-15", "08-30", "10-29"]);
});

test("hafta sonu seans saatinde 'aktif' denmez", () => {
  assert.equal(phaseLabel(at("2027-01-02T11:00:00+03:00")), MARKET_CLOSED_LABEL); // cumartesi
  assert.equal(phaseLabel(at("2027-01-03T11:00:00+03:00")), MARKET_CLOSED_LABEL); // pazar
  assert.equal(phaseLabel(at("2027-01-02T20:00:00+03:00")), MARKET_CLOSED_LABEL); // VİOP akşam seansı da yok
  assert.equal(phaseLabel(at("2027-01-04T11:00:00+03:00")), ACTIVE); // pazartesi
});

test("gün Türkiye saatine göre belirlenir (UTC gün sınırı yanıltmaz)", () => {
  // UTC'de hâlâ 31 Aralık perşembe 21:30; Türkiye'de 1 Ocak 00:30
  assert.equal(trDateKey(at("2026-12-31T21:30:00Z")), "2027-01-01");
  assert.equal(isMarketHoliday(at("2026-12-31T21:30:00Z")), true);
  // UTC'de cuma 22:00; Türkiye'de cumartesi 01:00
  assert.equal(isMarketHoliday(at("2027-01-08T22:00:00Z")), true);
  // UTC'de pazar 21:30; Türkiye'de pazartesi 00:30 → tatil değil
  assert.equal(isMarketHoliday(at("2027-01-03T21:30:00Z")), false);
  assert.equal(trTimeValue(at("2026-12-30T07:30:00Z")), 10.5);
});

test("yarım günde (28 Ekim) kapanıştan sonra 'aktif' denmez", () => {
  const HALF = "Sürekli Müzayede Seansı Aktif (10:00 - 12:40)"; // yarım günde saat aralığı da yarım gün
  assert.equal(phaseLabel(at("2027-10-28T11:00:00+03:00")), HALF); // perşembe, öğleden önce seans var
  assert.equal(phaseLabel(at("2027-10-28T12:39:00+03:00")), HALF);
  assert.equal(phaseLabel(at("2027-10-27T11:00:00+03:00")), ACTIVE);
  assert.equal(phaseLabel(at("2027-10-28T12:40:00+03:00")), MARKET_CLOSED_LABEL);
  assert.equal(phaseLabel(at("2027-10-28T15:00:00+03:00")), MARKET_CLOSED_LABEL);
  assert.equal(phaseLabel(at("2027-10-28T20:00:00+03:00")), MARKET_CLOSED_LABEL);
});

test("ana sayfa etiketi bu modülden okunur (bileşende ikinci bir saat kuralı yok)", () => {
  const src = readFileSync(new URL("../components/MorningCockpit.tsx", import.meta.url), "utf8");
  assert.match(src, /from "@\/lib\/session-phase"/);
  assert.match(src, /phaseLabel\(new Date\(\)\)/);
  assert.doesNotMatch(src, /function phaseLabel/);
});
