import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { tickerPageList, EXTRA_TICKER_PAGE_CAP } from "./content-utils.ts";

test("evrendeki her hisse sayfa alır; sınır yalnız evren dışı kodlara uygulanır", () => {
  const universe = Array.from({ length: 600 }, (_, i) => `U${String(i).padStart(4, "0")}`);
  const others = [...universe.slice(0, 50), ...Array.from({ length: 300 }, (_, i) => `X${String(i).padStart(4, "0")}`)];
  const list = tickerPageList(universe, others);
  for (const t of universe) assert.ok(list.includes(t), t);
  assert.equal(list.length, 600 + EXTRA_TICKER_PAGE_CAP);
  assert.equal(new Set(list).size, list.length);
  assert.deepEqual(tickerPageList(["abc"], ["ABC", "def"], 5), ["ABC", "DEF"]);
});

test("getAllTickers evreni kesmez (eski .slice(0, 160) geri gelmesin)", () => {
  const src = readFileSync(new URL("./content.ts", import.meta.url), "utf8");
  assert.match(src, /tickerPageList\(getUniverseTickers\(\), set\)/);
  assert.doesNotMatch(src, /Array\.from\(set\)\.slice\(/);
});
