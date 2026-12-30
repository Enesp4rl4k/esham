import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { SLOTS, cronMatches, slotsAt } from '../src/slots.js';

// 2026-12-28 Pazartesi
const at = (day, time) => Date.parse(`2026-12-${day}T${time}:00Z`);
const runs = (day, time) => slotsAt(at(day, time)).map((s) => s.run);
const NEWS = 'news-stream --once --max-publish 5';

test('günlük dilimler doğru dakikada, yalnız o dakikada', () => {
  assert.deepEqual(runs(29, '05:30'), ['morning-report']);
  assert.deepEqual(runs(29, '15:15'), ['closing']);
  assert.deepEqual(runs(29, '16:50'), ['kap-events']);
  assert.deepEqual(runs(29, '05:35'), []);
  assert.deepEqual(runs(29, '16:05'), []);
});

test('gün kuralları: Pazartesi, Pzt-Per, Cuma, hafta sonu', () => {
  assert.deepEqual(runs(28, '06:00'), ['sector']);
  assert.deepEqual(runs(28, '06:15'), ['peer --sector $SEC']);
  assert.deepEqual(runs(29, '06:00'), []);
  assert.deepEqual(runs(31, '15:30'), ['heatmap']); // Perşembe
  assert.deepEqual(slotsAt(Date.parse('2027-01-01T15:30:00Z')).map((s) => s.run), ['weekly-summary']); // Cuma
  for (const day of ['26', '27']) {
    for (let m = 0; m < 1440; m++) assert.deepEqual(slotsAt(at(day, '00:00') + m * 60_000), []);
  }
});

test('aynı dakikada rapor önce, haber taraması sonra', () => {
  assert.deepEqual(runs(29, '07:20'), ['opening', NEWS]);
  assert.deepEqual(runs(29, '12:50'), ['macro', NEWS]);
});

test('haber taraması günde 40 kez', () => {
  let n = 0;
  for (let m = 0; m < 1440; m++) n += slotsAt(at(29, '00:00') + m * 60_000).some((s) => s.run === NEWS);
  assert.equal(n, 40);
});

test('wrangler cronu bütün dilimleri kapsar', () => {
  const config = readFileSync(new URL('../wrangler.jsonc', import.meta.url), 'utf8');
  assert.match(config, /"crons": \["\*\/5 5-16 \* \* MON-FRI"\]/);
  const covered = new Set();
  for (let m = 0; m < 7 * 1440; m++) {
    const date = new Date(at(28, '00:00') + m * 60_000);
    const fires =
      date.getUTCMinutes() % 5 === 0 && date.getUTCHours() >= 5 && date.getUTCHours() <= 16 &&
      date.getUTCDay() >= 1 && date.getUTCDay() <= 5;
    for (const slot of slotsAt(date.getTime())) {
      assert.ok(fires, `${slot.cron} → ${date.toISOString()} kapsanmıyor`);
      covered.add(slot.cron);
    }
  }
  assert.equal(covered.size, SLOTS.length);
});

test('güvenli varsayılanlar: kuru çalışma açık, dış adres kapalı, fetch işleyicisi yok', async () => {
  const config = readFileSync(new URL('../wrangler.jsonc', import.meta.url), 'utf8');
  assert.match(config, /"DRY_RUN": "[01]"/);
  assert.match(config, /"workers_dev": false/);
  assert.match(config, /"preview_urls": false/);
  const worker = (await import('../src/index.js')).default;
  assert.deepEqual(Object.keys(worker), ['scheduled']);
});

test('desteklenmeyen cron ve geçersiz zaman hata verir', () => {
  assert.throws(() => cronMatches('*/5 5 * * 1-5', new Date(at(29, '05:00'))));
  assert.throws(() => cronMatches('0 5 1 * *', new Date(at(29, '05:00'))));
  assert.throws(() => slotsAt(undefined));
});
