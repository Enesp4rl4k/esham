import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { ipoCalendarNote, macroIssueNotes } from "./feed-notes.ts";

const NOW = Date.parse("2026-12-18T12:00:00Z");
const hoursAgo = (h) => new Date(NOW - h * 3600_000).toISOString();

test("halka arz: liste güncelse not yok", () => {
  assert.equal(ipoCalendarNote(null, "2026-12-10", NOW), null);
});

test("halka arz: liste eski, tarama kaydı yok -> uyarı, 'yeni halka arz yok' DENMEZ", () => {
  const n = ipoCalendarNote(null, "2026-11-10", NOW);
  assert.equal(n.tone, "warn");
  assert.match(n.text, /Son kayıt: 10 Kas 2026/);
  assert.match(n.text, /bilinmiyor/);
  assert.doesNotMatch(n.text, /güncel\./);
});

test("halka arz: tarama başarısız ya da eski -> uyarı ve son iyi tarih", () => {
  const failed = ipoCalendarNote({ lastOk: false, lastOkAt: hoursAgo(30), error: "ConnectionError" }, "2026-11-10", NOW);
  assert.equal(failed.tone, "warn");
  assert.match(failed.text, /17 Ara 2026 tarihinden beri başarılı olmadı \(ConnectionError\)/);
  const old = ipoCalendarNote({ lastOk: true, lastOkAt: hoursAgo(24 * 9) }, "2026-11-10", NOW);
  assert.equal(old.tone, "warn");
});

test("halka arz: tarama sağlıklı, liste eski -> bilgi notu tarama tarihini söyler", () => {
  const n = ipoCalendarNote({ lastOk: true, lastOkAt: hoursAgo(3) }, "2026-11-10", NOW);
  assert.equal(n.tone, "info");
  assert.match(n.text, /18 Ara 2026 tarihinde çalıştı/);
  assert.match(n.text, /Son kayıt: 10 Kas 2026/);
});

test("halka arz: hiç kayıt yok ve tarama bilinmiyor -> uyarı", () => {
  assert.equal(ipoCalendarNote(null, null, NOW).tone, "warn");
});

test("makro: gösterilmeyen EVDS göstergesinin nedeni yazılır; gösterilenler yazılmaz", () => {
  const issues = [{ id: "cpi_yoy", series: "TP.TUKFIY2025.GENEL", reason: "EVDS HTTP 404" }, { id: "reer", series: "TP.RK.T1.Y", reason: "boş" }];
  const notes = macroIssueNotes(issues, ["reer", "policy_rate"]);
  assert.equal(notes.length, 1);
  assert.match(notes[0], /TÜFE yıllık değişim \(TP\.TUKFIY2025\.GENEL\): alınamadı — EVDS HTTP 404/);
  assert.deepEqual(macroIssueNotes(undefined, []), []);
});

test("sayfalar notları gerçekten kullanıyor", () => {
  const read = (p) => readFileSync(new URL(p, import.meta.url), "utf8");
  assert.match(read("../app/halka-arz-takvimi/page.tsx"), /ipoCalendarNote\(/);
  assert.match(read("../app/halka-arz-takvimi/page.tsx"), /loadIpoScan\(/);
  assert.match(read("../app/piyasa/makro-gostergeler/page.tsx"), /macroIssueNotes\(/);
});
