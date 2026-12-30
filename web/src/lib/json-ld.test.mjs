import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import { jsonLdScript } from "./json-ld.ts";

const SRC = join(dirname(fileURLToPath(import.meta.url)), "..");
const HELPER = join(SRC, "lib", "json-ld.ts"); // yardımcının kendi açıklaması etiketi anar; betik basmaz

function* walk(dir) {
  for (const name of readdirSync(dir)) {
    const full = join(dir, name);
    if (statSync(full).isDirectory()) yield* walk(full);
    else if (/\.(tsx?|jsx?|mjs)$/.test(name) && !/\.test\.mjs$/.test(name)) yield full;
  }
}

test("jsonLdScript: '<' kaçırılır, ayrıştırılan değer değişmez", () => {
  const data = { name: "a</script><script>alert(1)</script>", n: 1, list: ["<b>", "ç ş ğ"] };
  const out = jsonLdScript(data);
  assert.ok(!out.includes("<"), out);
  assert.deepEqual(JSON.parse(out), data);
  assert.equal(jsonLdScript({ a: "düz" }), JSON.stringify({ a: "düz" }));
});

test("kaynak: JSON-LD basan her <script> jsonLdScript kullanır", () => {
  const bad = [];
  let count = 0;
  for (const file of walk(SRC)) {
    if (file === HELPER) continue;
    const text = readFileSync(file, "utf8");
    const re = /application\/ld\+json/g;
    for (let m; (m = re.exec(text)); ) {
      count++;
      // Etiketin kendi gövdesi: bir sonraki "/>" ya da "</script>" e kadar.
      const rest = text.slice(m.index);
      const end = rest.search(/\/>|<\/script>/);
      const tag = end === -1 ? rest : rest.slice(0, end);
      const line = text.slice(0, m.index).split("\n").length;
      if (!/__html:\s*jsonLdScript\(/.test(tag) || /JSON\.stringify/.test(tag)) bad.push(`${relative(SRC, file)}:${line}`);
    }
  }
  assert.ok(count >= 9, `JSON-LD betiği bulunamadı (${count}); tarama deseni bozulmuş olabilir`);
  assert.deepEqual(bad, [], "jsonLdScript kullanmayan JSON-LD betiği");
});
