import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { WATCHLIST_EXAMPLES, parseWatchlist, toggleWatch } from "./watchlist.ts";

test("ilk açılış: kayıt yoksa liste boş (ön tanımlı hisse yok)", () => {
  assert.deepEqual(parseWatchlist(null), []);
  assert.deepEqual(parseWatchlist(undefined), []);
  assert.deepEqual(parseWatchlist(""), []);
});

test("bozuk kayıt boş listeye düşer; geçerli kodlar normalize edilir", () => {
  assert.deepEqual(parseWatchlist("{bozuk"), []);
  assert.deepEqual(parseWatchlist('{"a":1}'), []);
  assert.deepEqual(parseWatchlist('["thyao"," ASELS ","THYAO",5,"<script>"]'), ["THYAO", "ASELS"]);
});

test("ekle/çıkar", () => {
  assert.deepEqual(toggleWatch([], "bimas"), ["BIMAS"]);
  assert.deepEqual(toggleWatch(["BIMAS", "THYAO"], "BIMAS"), ["THYAO"]);
});

test("çekmece kaynağında ön tanımlı hisse tohumlama yok; örnekler yalnızca düğme", () => {
  const src = readFileSync(new URL("../components/WatchlistDrawer.tsx", import.meta.url), "utf8");
  assert.ok(!/defaults\s*=/.test(src), "varsayılan liste yazılmamalı");
  assert.ok(!/setItem\([^)]*defaults/.test(src));
  assert.ok(WATCHLIST_EXAMPLES.length > 0);
  assert.match(src, /İzleme listenize hisse ekleyin/);
});
