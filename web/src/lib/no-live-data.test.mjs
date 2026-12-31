import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";

// Neden: public/data canlı veridir ve bot her gün yeniler (hisse sayısı da değişir). Yayın kapısı bu testleri HER raporda
// çalıştırır; canlı dosyadan kesin değer bekleyen test ilk hisse yenilemesinde tüm site yayınını kırar (bir kez yaşandı).
// Değer doğrulayan testler `__fixtures__` altındaki dondurulmuş dosyaları okur; canlı veriyi yalnızca değerden bağımsız
// süpürme/yasaklı-ifade testleri okuyabilir ve aşağıdaki listeye gerekçesiyle eklenir.
const here = new URL("./", import.meta.url);
const ALLOWED_LIVE_READERS = {
  "no-live-data.test.mjs": "bu koruma testi",
  "turib-neutral.test.mjs": "yasaklı ifade taraması (değer beklemez)",
  "visible-copy.test.mjs": "yasaklı ifade taraması: veri yalnızca 'bu eşleşme kaynak metninden mi' ayrımı için okunur (değer beklemez); derlenmiş çıktı yoksa atlanır",
  "veri.test.mjs": "veri seti şema/yapı denetimi (değer beklemez)",
  "stock-page.test.mjs": "yalnızca live* süpürmeleri: hata/NaN yok, madde sayısı tutarlılığı",
};

test("canlı public/data okuyan test dosyaları yalnızca izinli listede", () => {
  for (const f of readdirSync(here).filter((x) => x.endsWith(".test.mjs"))) {
    const src = readFileSync(new URL(f, here), "utf-8");
    if (/public[\/"', ]+data/.test(src) && !(f in ALLOWED_LIVE_READERS)) {
      assert.fail(`${f} canlı public/data okuyor: dondurulmuş fikstür kullanın (bkz. bu dosyanın başındaki açıklama)`);
    }
  }
});

test("stock-page.test.mjs: değer doğrulayan yardımcılar fikstüre bakar; canlı yol tek yerde ve yalnızca live* adlarıyla", () => {
  const src = readFileSync(new URL("stock-page.test.mjs", here), "utf-8");
  assert.match(src, /const FIX = new URL\("\.\/__fixtures__\/stock-page\/"/);
  assert.equal((src.match(/public\/data/g) ?? []).length, 1, "canlı yol yalnızca LIVE tanımında geçebilir");
  const liveUses = src.split("\n").filter((l) => /readLive\(/.test(l) && !/^const readLive/.test(l));
  for (const l of liveUses) assert.match(l, /^const (live[A-Za-z]*|LIVE_[A-Z]+) = /, l);
  for (const name of ["stock", "prices", "universe", "DIV", "BUY"]) {
    const decl = src.split("\n").find((l) => new RegExp(`^const ${name} = `).test(l));
    assert.ok(decl && !/readLive/.test(decl), `${name} fikstüre bağlı olmalı`);
  }
});

test("fikstürler mevcut", () => {
  for (const p of ["universe.json", "kap-dividends.json", "kap-buybacks.json", "stocks/OYAKC.json", "prices/OYAKC.json"]) {
    assert.ok(readFileSync(new URL(`__fixtures__/stock-page/${p}`, here)).length > 10, p);
  }
});
