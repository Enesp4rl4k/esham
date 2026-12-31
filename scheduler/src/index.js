import { runTick } from './dispatch.js';

// Yalnız `scheduled` işleyicisi var; `fetch` işleyicisi BİLEREK yok: Worker dışarıdan tetiklenemez.
export default {
  async scheduled(controller, env) {
    await runTick(controller.scheduledTime, env, {
      fetch: (url, init) => fetch(url, init),
      sleep: (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
      now: () => Date.now(),
      log: console,
    });
  },
};
