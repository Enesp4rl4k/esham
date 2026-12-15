import test from "node:test";
import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { checkCanonicals, checkHomeMeta, checkInternalLinks, checkSitemapRobots, checkUniqueMeta, readPages, routeOf, runChecks } from "../../scripts/check-export.mjs";

const BASE = "https://example.test";
const page = (route, { title = "T " + route, desc = "D " + route, canonical = BASE + route, robots = "", body = "" } = {}) =>
  `<!DOCTYPE html><html><head><title>${title}</title><meta name="description" content="${desc}"/>${robots ? `<meta name="robots" content="${robots}"/>` : ""}${canonical === null ? "" : `<link rel="canonical" href="${canonical}"/>`}</head><body>${body}</body></html>`;

function fixture(files) {
  const dir = mkdtempSync(join(process.cwd(), ".tmp-export-"));
  for (const [rel, content] of Object.entries(files)) {
    const p = join(dir, rel);
    mkdirSync(join(p, ".."), { recursive: true });
    writeFileSync(p, content);
  }
  return dir;
}

test("rota: dosya yolundan adres", () => {
  assert.equal(routeOf("index.html"), "");
  assert.equal(routeOf("hisse/THYAO.html"), "/hisse/THYAO");
  assert.equal(routeOf("a/index.html"), "/a");
});

test("her sayfanın canonical'ı kendi adresi: ana sayfayı gösteren sayfa yakalanır", () => {
  const dir = fixture({
    "index.html": page("", { canonical: BASE }),
    "arsiv.html": page("/arsiv", { canonical: BASE }), // hatalı: ana sayfayı gösteriyor
    "kategori/bist.html": page("/kategori/bist"),
    "yok.html": page("/yok", { canonical: null }),
    "404.html": page("/404", { canonical: BASE }), // açık muafiyet
  });
  try {
    const errs = checkCanonicals(readPages(dir), BASE);
    assert.equal(errs.length, 2, errs.join("\n"));
    assert.ok(errs.some((e) => e.startsWith("arsiv.html")));
    assert.ok(errs.some((e) => e.startsWith("yok.html") && e.includes("canonical yok")));
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test("sitemap: var olmayan / noindex / başka canonical'lı adres ve robots uyumsuzluğu yakalanır", () => {
  const dir = fixture({
    "index.html": page(""),
    "a.html": page("/a"),
    "b.html": page("/b", { robots: "noindex, follow" }),
    "c.html": page("/c", { canonical: BASE + "/a" }),
  });
  try {
    const pages = readPages(dir);
    const sm = (...paths) => `<urlset>${paths.map((p) => `<url><loc>${BASE}${p}</loc></url>`).join("")}</urlset>`;
    const robots = `User-Agent: *\nAllow: /\nDisallow: /api/\n\nSitemap: ${BASE}/sitemap.xml`;
    assert.deepEqual(checkSitemapRobots(pages, sm("", "/a"), robots, BASE).errs, []);
    const bad = checkSitemapRobots(pages, sm("/b", "/c", "/yok", "/api/x"), robots, BASE).errs.join("\n");
    assert.match(bad, /\/b noindex/);
    assert.match(bad, /\/c kanoniği/);
    assert.match(bad, /\/yok için sayfa yok/);
    assert.match(checkSitemapRobots(pages, sm("/a"), "User-Agent: *\nAllow: /", BASE).errs.join("\n"), /Sitemap: .* satırı yok/);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test("iç bağlantı denetimi: üretilmeyen hisse sayfasına bağlantı kırık sayılır", () => {
  const dir = fixture({
    "index.html": page("", { body: '<a href="/hisse/THYAO">x</a><a href="/hisse/NETGL">y</a><a href="/feed.xml">f</a><a href="https://x.test/hisse/ZZZ">dış</a><a href="/arsiv?x=1#t">a</a>' }),
    "hisse/THYAO.html": page("/hisse/THYAO"),
    "arsiv.html": page("/arsiv"),
    "feed.xml": "<rss/>",
  });
  try {
    const errs = checkInternalLinks(readPages(dir), dir);
    assert.deepEqual(errs, ["kırık iç bağlantı: /hisse/NETGL (ilk görülen: index.html)"]);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test("benzersiz başlık/açıklama (hisse, fon, karşılaştırma, kategori) ve ana sayfa uzunluk sınırları", () => {
  const same = { title: "Aynı", desc: "Aynı açıklama" };
  const dir = fixture({
    "index.html": page("", { title: "x".repeat(61) }),
    "hisse/A.html": page("/hisse/A", same),
    "hisse/B.html": page("/hisse/B", same),
    "fon/A.html": page("/fon/A"),
    "fon/B.html": page("/fon/B"),
  });
  try {
    const pages = readPages(dir);
    const errs = checkUniqueMeta(pages).join("\n");
    assert.match(errs, /hisse: 2 sayfada 1 benzersiz başlık/);
    assert.match(errs, /hisse: 2 sayfada 1 benzersiz açıklama/);
    assert.ok(!/fon:/.test(errs));
    assert.match(checkHomeMeta(pages).join("\n"), /≤60/);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test("runChecks: temiz çıktı hatasız geçer", () => {
  const dir = fixture({
    "index.html": page("", { title: "Esham", desc: "Kısa" , canonical: BASE }),
    "arsiv.html": page("/arsiv"),
    "sitemap.xml": `<urlset><url><loc>${BASE}</loc></url><url><loc>${BASE}/arsiv</loc></url></urlset>`,
    "robots.txt": `User-Agent: *\nAllow: /\nSitemap: ${BASE}/sitemap.xml\n`,
  });
  try {
    const r = runChecks(dir, { NEXT_PUBLIC_SITE_URL: BASE });
    assert.deepEqual(r.errors, []);
    assert.equal(r.sitemapUrls, 2);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});
