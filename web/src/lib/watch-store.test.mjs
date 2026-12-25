// İzleme listesinin tek kaynağı: üst çubuk sayacı ile sayfa içi düğme aynı store'u okur.
// Tarayıcı yok: window = EventTarget, localStorage = Map.
import test, { beforeEach } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as wl from "./watchlist.ts";

const KEY = wl.WATCHLIST_STORAGE_KEY;
const data = new Map();
let writable = true;
globalThis.window = new EventTarget();
globalThis.localStorage = {
  getItem: (k) => data.get(k) ?? null,
  setItem: (k, v) => {
    if (!writable) throw new Error("kota");
    data.set(k, v);
  },
};

const storageEvent = (key) => Object.assign(new Event("storage"), { key });

/** Bir bileşen gibi abone olur; her bildirimde sayacı yeniden okur. */
function counter() {
  const c = { n: wl.getWatchlist().length, calls: 0 };
  c.stop = wl.subscribeWatchlist(() => {
    c.calls++;
    c.n = wl.getWatchlist().length;
  });
  return c;
}

beforeEach(() => {
  data.clear();
  writable = true;
});

test("ekle: diğer abonenin sayacı artar; çıkar: azalır", () => {
  const header = counter();
  wl.toggleStoredWatch("thyao");
  assert.equal(header.n, 1);
  wl.toggleStoredWatch("ASELS");
  assert.equal(header.n, 2);
  wl.toggleStoredWatch("THYAO");
  assert.equal(header.n, 1);
  assert.equal(data.get(KEY), '["ASELS"]');
  header.stop();
});

test("başka sekmedeki değişiklik (storage olayı) sayacı günceller; ilgisiz anahtar bildirmez", () => {
  const header = counter();
  data.set(KEY, '["BIMAS","TUPRS"]');
  window.dispatchEvent(storageEvent(KEY));
  assert.equal(header.n, 2);
  window.dispatchEvent(storageEvent("esham-theme"));
  assert.equal(header.calls, 1);
  data.clear();
  window.dispatchEvent(storageEvent(null));
  assert.equal(header.n, 0);
  header.stop();
  window.dispatchEvent(storageEvent(KEY));
  assert.equal(header.calls, 2);
});

test("anlık görüntü değişmedikçe aynı referans; sunucuda boş liste", () => {
  data.set(KEY, '["BIMAS"]');
  assert.equal(wl.getWatchlist(), wl.getWatchlist());
  assert.deepEqual(wl.getServerWatchlist(), []);
  assert.equal(wl.getServerWatchlist(), wl.getServerWatchlist());
});

test("depolama yazılamıyorsa liste yine de ortak kalır", () => {
  writable = false;
  const header = counter();
  wl.toggleStoredWatch("THYAO");
  assert.equal(header.n, 1);
  wl.toggleStoredWatch("THYAO");
  assert.equal(header.n, 0);
  header.stop();
});

test("çekmece listeyi ortak store'dan okur, kendi kopyasını tutmaz", () => {
  const src = readFileSync(new URL("../components/WatchlistDrawer.tsx", import.meta.url), "utf8");
  assert.match(src, /useSyncExternalStore\(subscribeWatchlist, getWatchlist, getServerWatchlist\)/);
  assert.ok(!/localStorage\.(get|set)Item/.test(src));
  assert.ok(!/useState<string\[\]/.test(src));
});
