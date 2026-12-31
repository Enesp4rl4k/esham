// Dilim tablosu iş akışıyla birebir mi? İş akışı dosyası okunur, değiştirilmez.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { SLOTS, commandOf } from '../src/slots.js';

const path = process.env.WORKFLOW_FILE ?? new URL('../../.github/workflows/esham-schedule.yml', import.meta.url);
const yml = readFileSync(path, 'utf8').replaceAll('\r\n', '\n');
const sorted = (list) => [...list].sort();

/** `case ... esac` içindeki "cron") CMD="..." eşlemesi (tek ya da çok satırlı kol). */
function workflowCases() {
  const block = /case "[^"]*(?:schedule|SLOT)[^"]*" in\n([\s\S]*?)\n\s*\??\*\)/.exec(yml)?.[1];
  assert.ok(block, 'komut seçen case bloğu bulunamadı');
  const arms = block.split(';;').filter((arm) => arm.trim());
  return new Map(
    arms.map((arm) => {
      const cron = /^\s*"([^"]+)"\)/.exec(arm)?.[1];
      const run = /CMD="([^"]+)"/.exec(arm)?.[1];
      assert.ok(cron && run, `okunamayan case kolu: ${arm}`);
      return [cron, run];
    }),
  );
}

test('her dilimin komutu iş akışındaki case kolu ile aynı; eksik/fazla yok', () => {
  assert.equal(new Set(SLOTS.map((s) => s.cron)).size, SLOTS.length);
  const table = SLOTS.map((s) => `${s.cron} → ${s.run}`);
  const cases = [...workflowCases()].map(([cron, run]) => `${cron} → ${run}`);
  assert.deepEqual(sorted(table), sorted(cases));
});

test('schedule: bloğu durduğu sürece cron listesi tabloyla aynı', () => {
  const crons = [...yml.matchAll(/^\s*- cron: "([^"]+)"/gm)].map((m) => m[1]);
  if (!/^\s*schedule:/m.test(yml)) {
    assert.deepEqual(crons, []); // geçişten sonra: zamanlama yalnız Worker'da
    return;
  }
  assert.deepEqual(sorted(crons), sorted(SLOTS.map((s) => s.cron)));
});

test('her komut workflow_dispatch seçeneklerinde var', () => {
  const options = /options:\n((?:\s+- \S+\n)+)/.exec(yml)?.[1].match(/[\w-]+$/gm);
  assert.ok(options?.length);
  for (const slot of SLOTS) assert.ok(options.includes(commandOf(slot)), `seçenek yok: ${commandOf(slot)}`);
});
