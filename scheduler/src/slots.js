/**
 * Dilim tablosu: zamanlamanın TEK kaynağı (saatler UTC; TR = UTC+3, yaz saati yok).
 *
 * `cron`, .github/workflows/esham-schedule.yml içindeki yazımla birebir aynıdır (GitHub yazımı: 1 = Pazartesi);
 * iş akışına `slot` girdisi olarak bu metin gider. `run`, iş akışının o dilimde çalıştırdığı tam komuttur ve
 * yalnızca belge/test içindir: komutu iş akışı seçer. Eşitliği test/workflow.test.js denetler.
 *
 * Aynı dakikaya düşen dilimler tablodaki sırayla tetiklenir (07:20 ve 12:50): rapor önce, haber taraması sonra.
 *
 * @type {ReadonlyArray<{cron: string, run: string}>}
 */
export const SLOTS = [
  { cron: '30 5 * * 1-5', run: 'morning-report' }, // 08:30 TR (e-posta bülteni aynı koşunun sonunda)
  { cron: '45 5 * * 1-5', run: 'global-report' }, // 08:45 TR
  { cron: '0 6 * * 1', run: 'sector' }, // Pzt 09:00 TR
  { cron: '15 6 * * 1', run: 'peer --sector $SEC' }, // Pzt 09:15 TR (sektörü iş akışı seçer)
  { cron: '30 6 * * 1-5', run: 'viop --publish' }, // 09:30 TR
  { cron: '20 7 * * 1-5', run: 'opening' }, // 10:20 TR
  { cron: '15 8 * * 1-5', run: 'publish-turib' }, // 11:15 TR
  { cron: '0 10 * * 1-5', run: 'heatmap' }, // 13:00 TR
  { cron: '45 11 * * 1-5', run: 'viop --publish' }, // 14:45 TR
  { cron: '50 12 * * 1-5', run: 'macro' }, // 15:50 TR
  { cron: '30 13 * * 1-5', run: 'publish-turib' }, // 16:30 TR
  { cron: '15 15 * * 1-5', run: 'closing' }, // 18:15 TR
  { cron: '30 15 * * 1-4', run: 'heatmap' }, // Pzt-Per 18:30 TR
  { cron: '30 15 * * 5', run: 'weekly-summary' }, // Cuma 18:30 TR
  { cron: '45 15 * * 1-5', run: 'stocks --workers 3' }, // 18:45 TR
  { cron: '30 16 * * 1-5', run: 'funds --limit 200' }, // 19:30 TR
  { cron: '50 16 * * 1-5', run: 'kap-events' }, // 19:50 TR
  { cron: '5,20,35,50 6-15 * * 1-5', run: 'news-stream --once --max-publish 5' }, // seans içi, 15 dk'da bir
];

/** İş akışının `command` seçeneği (komutun ilk sözcüğü). */
export const commandOf = (slot) => slot.run.split(' ')[0];

/** Tek cron alanı: `*`, sayı, `a-b` ve virgüllü liste. Başka yazım hatadır (sessizce yanlış eşleşmesin). */
function fieldMatches(field, value) {
  if (field === '*') return true;
  return field.split(',').some((part) => {
    const m = /^(\d+)(?:-(\d+))?$/.exec(part);
    if (!m) throw new Error(`Desteklenmeyen cron alanı: ${field}`);
    return value >= Number(m[1]) && value <= Number(m[2] ?? m[1]);
  });
}

/** GitHub yazımındaki cron bu UTC dakikaya denk geliyor mu? (gün: 0 = Pazar, 1 = Pazartesi) */
export function cronMatches(cron, date) {
  const [minute, hour, dayOfMonth, month, weekday, ...rest] = cron.split(' ');
  if (weekday === undefined || rest.length || dayOfMonth !== '*' || month !== '*') {
    throw new Error(`Desteklenmeyen cron: ${cron}`);
  }
  return (
    fieldMatches(minute, date.getUTCMinutes()) &&
    fieldMatches(hour, date.getUTCHours()) &&
    fieldMatches(weekday, date.getUTCDay())
  );
}

/** Planlanan ana (ms, UTC) denk gelen dilimler. */
export function slotsAt(scheduledMs) {
  const date = new Date(scheduledMs);
  if (Number.isNaN(date.getTime())) throw new Error('Geçersiz planlanan zaman');
  return SLOTS.filter((slot) => cronMatches(slot.cron, date));
}
