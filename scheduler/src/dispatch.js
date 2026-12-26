import { commandOf, slotsAt } from './slots.js';

export const DISPATCH_URL =
  'https://api.github.com/repos/Enesp4rl4k/esham/actions/workflows/esham-schedule.yml/dispatches';

/** İlk denemeden sonraki beklemeler (üstel): en çok 4 deneme. */
export const RETRY_DELAYS_MS = [5_000, 20_000, 80_000];
const REQUEST_TIMEOUT_MS = 15_000;
/** GitHub: başlık vermeden hız sınırına takılınca en az 1 dakika beklenmeli. */
const RATE_LIMIT_MIN_WAIT_MS = 60_000;
/** Daha uzun `retry-after` beklenmez; dilim başarısız sayılır (Worker'ın süre sınırı 15 dk). */
const MAX_RETRY_AFTER_MS = 120_000;

/** Anahtarı metinden siler; metin loga kısaltılarak girer. */
const safeText = (text, token) => String(text).split(token).join('***').slice(0, 200);

/**
 * Yeniden denemeden önce beklenecek süre; null = yeniden deneme.
 * 4xx kalıcıdır (yanlış anahtar, eksik girdi); istisna: hız sınırı (429 ya da `retry-after` taşıyan 403).
 */
function retryWait(res, backoffMs) {
  if (res.status >= 500) return backoffMs;
  const retryAfter = res.headers.get('retry-after');
  if (res.status !== 429 && !(res.status === 403 && retryAfter)) return null;
  const requested = Number(retryAfter) * 1000 || RATE_LIMIT_MIN_WAIT_MS;
  return requested > MAX_RETRY_AFTER_MS ? null : Math.max(requested, backoffMs);
}

/** Bir dilimi GitHub'a iletir. Dönen: { runId } ya da hata fırlatır (mesajda anahtar bulunmaz). */
async function dispatchSlot(slot, scheduledAt, token, { fetch, sleep, log }) {
  const body = JSON.stringify({
    ref: 'master',
    inputs: { command: commandOf(slot), slot: slot.cron, scheduled_at: scheduledAt },
  });

  for (let attempt = 0; ; attempt++) {
    const backoffMs = RETRY_DELAYS_MS[attempt];
    let waitMs;
    let reason;
    try {
      const res = await fetch(DISPATCH_URL, {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${token}`,
          Accept: 'application/vnd.github+json',
          'Content-Type': 'application/json',
          'X-GitHub-Api-Version': '2026-03-10',
          'User-Agent': 'cloudflare-worker-scheduler',
        },
        body,
        redirect: 'manual', // anahtar başka bir adrese taşınmasın
        signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
      });
      const text = await res.text().catch(() => '');
      if (res.ok) return { runId: /"workflow_run_id"\s*:\s*(\d+)/.exec(text)?.[1] ?? null };
      reason = `HTTP ${res.status} ${safeText(text, token)}`;
      waitMs = retryWait(res, backoffMs);
    } catch (err) {
      reason = `ağ hatası: ${safeText(err?.message ?? err, token)}`;
      waitMs = backoffMs;
    }
    if (attempt >= RETRY_DELAYS_MS.length || waitMs === null) throw new Error(reason);
    log.warn({ event: 'retry', slot: slot.cron, attempt: attempt + 1, waitMs, reason });
    await sleep(waitMs);
  }
}

/**
 * Bir cron tetiği: planlanan ana denk gelen dilimleri sırayla iletir.
 * Bir dilimin hatası ötekini durdurmaz; sonda hata fırlatılır ki Cloudflare tetiği "başarısız" göstersin.
 *
 * @param {number} scheduledMs Cloudflare'in planladığı an (gerçek başlama anı değil)
 * @param {{DRY_RUN?: string, GITHUB_TOKEN?: string}} env
 * @param {{fetch: typeof fetch, sleep: (ms: number) => Promise<void>, now: () => number, log: {info: Function, warn: Function, error: Function}}} deps
 */
export async function runTick(scheduledMs, env, deps) {
  const { now, log } = deps;
  const slots = slotsAt(scheduledMs);
  if (slots.length === 0) return;

  const scheduledAt = new Date(scheduledMs).toISOString();
  const dryRun = env.DRY_RUN !== '0';
  const token = (env.GITHUB_TOKEN ?? '').trim();
  const failed = [];

  for (const slot of slots) {
    const entry = { slot: slot.cron, command: commandOf(slot), scheduledAt, lagMs: now() - scheduledMs };
    if (dryRun) {
      log.info({ event: 'dry-run', ...entry });
      continue;
    }
    try {
      if (!token) throw new Error('GITHUB_TOKEN tanımlı değil');
      const { runId } = await dispatchSlot(slot, scheduledAt, token, deps);
      log.info({ event: 'dispatched', ...entry, runId, acceptedMs: now() - scheduledMs });
    } catch (err) {
      failed.push(slot.cron);
      log.error({ event: 'failed', ...entry, reason: err.message });
    }
  }
  if (failed.length) throw new Error(`Tetiklenemeyen dilim: ${failed.join(' | ')}`);
}
