// Statik çıktı (out/) kapıları: kanonik adresler, sitemap/robots uyumu, iç bağlantıların çözülmesi, benzersiz başlık/açıklama.
// `npm run build` sonunda (postbuild.mjs) çalışır; ihlal varsa çıkış kodu 1 olur. Birim testi: src/lib/export-check.test.mjs
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { isAbsolute, join, relative, resolve, sep } from "node:path";

/** Kanonik adres beklenmeyen (ve denetlenmeyen) sayfalar: Next'in kendi 404 çıktıları. */
export const NO_CANONICAL_PAGES = new Set(["404.html", "_not-found.html"]);

/** Sitemap'te olmaması gereken ama kanonik adresi kendisi olan sayfalar da denetlenir; burada yalnızca kanonik muafiyetleri var. */
export const stripTrailingSlashes = (u) => u.replace(/\/+$/, "");

export function siteUrl(env = process.env) {
  return stripTrailingSlashes(env.NEXT_PUBLIC_SITE_URL || "https://esham.pages.dev");
}

function walk(dir) {
  const out = [];
  for (const e of readdirSync(dir, { withFileTypes: true })) {
    const p = join(dir, e.name);
    if (e.isDirectory()) out.push(...walk(p));
    else out.push(p);
  }
  return out;
}

/** `hisse/THYAO.html` → `/hisse/THYAO`, `index.html` → `` (kök), `a/index.html` → `/a`. */
export function routeOf(rel) {
  const r = rel.split(sep).join("/").replace(/\.html$/, "");
  if (r === "index") return "";
  return "/" + r.replace(/\/index$/, "");
}

const decode = (s) => s.replace(/&amp;/g, "&").replace(/&quot;/g, '"').replace(/&#x27;/g, "'").replace(/&#39;/g, "'").replace(/&lt;/g, "<").replace(/&gt;/g, ">");
const first = (h, re) => {
  const m = h.match(re);
  return m ? decode(m[1]) : null;
};

/** Bir çıktı klasöründeki tüm .html sayfalarının meta özeti. */
export function readPages(out) {
  return walk(out)
    .filter((f) => f.endsWith(".html"))
    .map((f) => {
      const html = readFileSync(f, "utf8");
      const rel = relative(out, f).split(sep).join("/");
      return {
        rel,
        route: routeOf(rel),
        size: Buffer.byteLength(html),
        title: first(html, /<title>([^<]*)<\/title>/),
        description: first(html, /<meta name="description" content="([^"]*)"/),
        canonical: first(html, /<link rel="canonical" href="([^"]*)"/),
        noindex: /<meta name="robots" content="[^"]*noindex/.test(html),
        html,
      };
    });
}

/** Her sayfanın kanonik adresi kendi adresine eşit olmalı (404 çıktıları hariç). */
export function checkCanonicals(pages, base) {
  const errs = [];
  for (const p of pages) {
    if (NO_CANONICAL_PAGES.has(p.rel)) continue;
    const want = base + p.route;
    if (!p.canonical) errs.push(`${p.rel}: canonical yok (beklenen ${want})`);
    else if (stripTrailingSlashes(p.canonical) !== want) errs.push(`${p.rel}: canonical ${p.canonical}, beklenen ${want}`);
  }
  return errs;
}

/** Sitemap'teki her adres var olan, indekslenebilir ve kendi kanoniğine sahip bir sayfa olmalı; robots sitemap'i göstermeli ve onu engellememeli. */
export function checkSitemapRobots(pages, sitemapXml, robotsTxt, base) {
  const errs = [];
  const byRoute = new Map(pages.map((p) => [p.route, p]));
  const locs = [...sitemapXml.matchAll(/<loc>([^<]+)<\/loc>/g)].map((m) => decode(m[1]));
  const disallow = [...robotsTxt.matchAll(/^\s*Disallow:\s*(\S+)/gim)].map((m) => m[1]);
  for (const loc of locs) {
    const path = stripTrailingSlashes(loc).slice(base.length);
    if (!loc.startsWith(base)) {
      errs.push(`sitemap: ${loc} site adresiyle başlamıyor`);
      continue;
    }
    const p = byRoute.get(path);
    if (!p) errs.push(`sitemap: ${loc} için sayfa yok`);
    else {
      if (p.noindex) errs.push(`sitemap: ${loc} noindex`);
      if (p.canonical && stripTrailingSlashes(p.canonical) !== stripTrailingSlashes(loc)) errs.push(`sitemap: ${loc} kanoniği ${p.canonical}`);
    }
    if (disallow.some((d) => path.startsWith(d))) errs.push(`robots: ${path} Disallow ile engelli ama sitemap'te`);
  }
  if (!new RegExp(`^\\s*Sitemap:\\s*${base.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}/sitemap\\.xml\\s*$`, "im").test(robotsTxt)) errs.push(`robots: Sitemap: ${base}/sitemap.xml satırı yok`);
  return { errs, locs: locs.length };
}

/** Sayfalardaki `href="/..."` iç bağlantılarının hepsi bir dosyaya çözülmeli (özellikle /hisse/X ve /fon/X). */
export function checkInternalLinks(pages, out) {
  const errs = [];
  const routes = new Set(pages.map((p) => p.route));
  const seen = new Map(); // yol -> ilk gördüğü sayfa
  for (const p of pages) {
    for (const m of p.html.matchAll(/<a\b[^>]*?\shref="(\/[^"]*)"/g)) {
      const raw = decode(m[1]);
      if (raw.startsWith("//") || raw.startsWith("/_next")) continue;
      const path = stripTrailingSlashes(raw.split("#")[0].split("?")[0]);
      if (!seen.has(path)) seen.set(path, p.rel);
    }
  }
  for (const [path, from] of seen) {
    if (path === "" || routes.has(path)) continue;
    if (existsSync(join(out, path)) && statSync(join(out, path)).isFile()) continue; // feed.xml, csv, json vb.
    if (/\.[a-z0-9]{2,5}$/i.test(path) && existsSync(join(out, path))) continue;
    errs.push(`kırık iç bağlantı: ${path} (ilk görülen: ${from})`);
  }
  return errs;
}

/** Aynı sayfa türünde başlık/açıklama tekrarı: tür -> { sayfa, benzersizBaşlık, benzersizAçıklama }. */
export function duplicateReport(pages, kinds) {
  const rows = {};
  for (const [kind, re] of Object.entries(kinds)) {
    const set = pages.filter((p) => re.test(p.rel));
    const t = new Set(set.map((p) => p.title));
    const d = new Set(set.map((p) => p.description));
    rows[kind] = { pages: set.length, uniqueTitles: t.size, uniqueDescriptions: d.size };
  }
  return rows;
}

export const PAGE_KINDS = {
  hisse: /^hisse\//,
  fon: /^fon\//,
  karsilastir: /^karsilastir\//,
  kategori: /^(kategori|fonlar\/kategori)\//,
};

/** Hisse, fon, karşılaştırma ve kategori sayfalarında başlık ve açıklama benzersiz olmalı. */
export function checkUniqueMeta(pages) {
  const errs = [];
  const rep = duplicateReport(pages, PAGE_KINDS);
  for (const [kind, r] of Object.entries(rep)) {
    if (r.uniqueTitles !== r.pages) errs.push(`${kind}: ${r.pages} sayfada ${r.uniqueTitles} benzersiz başlık`);
    if (r.uniqueDescriptions !== r.pages) errs.push(`${kind}: ${r.pages} sayfada ${r.uniqueDescriptions} benzersiz açıklama`);
  }
  return errs;
}

/** Ana sayfa başlığı ≤60, açıklaması ≤155 karakter. */
export function checkHomeMeta(pages) {
  const h = pages.find((p) => p.rel === "index.html");
  const errs = [];
  if (!h) return ["index.html yok"];
  if (!h.title || h.title.length > 60) errs.push(`ana sayfa başlığı ${h.title?.length ?? 0} karakter (≤60 olmalı)`);
  if (!h.description || h.description.length > 155) errs.push(`ana sayfa açıklaması ${h.description?.length ?? 0} karakter (≤155 olmalı)`);
  return errs;
}

/** Çıktı klasörü yalnızca çalışma dizininin altında olabilir (komut satırı argümanıyla dışarı çıkılmaz). */
export function safeOutDir(out) {
  const root = resolve(String(out));
  const rel = relative(process.cwd(), root);
  if (rel.startsWith("..") || isAbsolute(rel)) throw new Error(`çıktı klasörü çalışma dizini dışında: ${out}`);
  return root;
}

export function runChecks(outArg, env = process.env) {
  const out = safeOutDir(outArg);
  const base = siteUrl(env);
  const pages = readPages(out);
  const sitemap = existsSync(join(out, "sitemap.xml")) ? readFileSync(join(out, "sitemap.xml"), "utf8") : "";
  const robots = existsSync(join(out, "robots.txt")) ? readFileSync(join(out, "robots.txt"), "utf8") : "";
  const sm = checkSitemapRobots(pages, sitemap, robots, base);
  const errors = [
    ...checkCanonicals(pages, base),
    ...sm.errs,
    ...checkInternalLinks(pages, out),
    ...checkUniqueMeta(pages),
    ...checkHomeMeta(pages),
  ];
  return { errors, pages: pages.length, sitemapUrls: sm.locs, duplicates: duplicateReport(pages, PAGE_KINDS) };
}

if (process.argv[1] && process.argv[1].endsWith("check-export.mjs")) {
  const out = process.argv[2] ?? "out";
  const r = runChecks(out);
  console.log(`Çıktı denetimi: ${r.pages} sayfa, sitemap ${r.sitemapUrls} adres; tekrar özeti: ${JSON.stringify(r.duplicates)}`);
  if (r.errors.length) {
    for (const e of r.errors.slice(0, 60)) console.error("✖ " + e);
    if (r.errors.length > 60) console.error(`… ve ${r.errors.length - 60} ihlal daha`);
    process.exit(1);
  }
  console.log("✔ canonical, sitemap/robots, iç bağlantılar ve benzersiz meta denetimi geçti");
}
