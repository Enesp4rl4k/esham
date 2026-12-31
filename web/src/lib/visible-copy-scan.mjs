// Görünen metin taraması (visible-copy.test.mjs): yasaklı ifadeler ve tek, dar istisna.
//
// Kural: aşağıdaki kalıpların HEPSİ kaynak kodunda ve derlenmiş çıktıda koşulsuz yasaktır.
//
// Tek istisna, yalnız derlenmiş çıktıda ve yalnız "yapay zeka/zekâ destekli" ailesinde (DATA_EXEMPT): eşleşme alıntılanan
// bir BAŞLIĞIN içindeyse bizim iddiamız değildir. Gerçek bir KAP bildirimi başlığı "… Yapay Zekâ Destekli Yazılım ve
// Donanım Ürünleri Sözleşme İmzalanması hk." olabilir. Başlık sayılan yalnız iki yerdir (titleCorpus):
//   1. rapor dosyasının `title` alanı,
//   2. rapor gövdesindeki alıntı başlık satırı: `- **ŞİRKET: bildirim başlığı** — bildirim türü`.
// Rapor gövdesinin geri kalanı (botun ürettiği yorum) istisna DEĞİLDİR. Eşleşmenin iki yanında AYRI AYRI en az
// MIN_SIDE_CONTEXT harf/rakam aynı başlıkta aynen bulunmalıdır; boşluk, etiket ve noktalama sayılmaz. Tek yanı başlığa
// benzeyen ya da başlığın başında/sonunda duran eşleşme istisnaya girmez (yakalanır).

// Kalıplar ifadenin kendisini arar; URL slug'ları ve iç anahtarlar ("ucuz" gibi id değerleri, "dusuk-fk") yakalanmaz.
const AI_ASCII = /yapay zeka (destekli|ile analiz|tarafından otomatik)/i;
const AI_CIRCUMFLEX = /yapay zekâ (destekli|ile analiz)/i;
export const FORBIDDEN = [
  /(düşük|yüksek)\s*=\s*(ucuz|pahalı|verimli|kârlı|fazla ödeme|az borçlu)/i,
  AI_ASCII,
  AI_CIRCUMFLEX,
  /medyandan (iyi|zayıf)/i,
  /daha avantajlı/i,
  /(düşük|yüksek) iyi\)/i,
  /ucuzluğa işaret|ucuzluk işareti/i,
  /Yüksek Prim Potansiyeli|Piyasada Pahalı/,
  /\bUcuz hisse(ler)?\b/i,
  /Hedef Fiyat|Hedef Değer/, // DCF çıktısı "hedef" değil, varsayıma bağlı hesaplanan değerdir
  /Anlık fiyat/, // fiyat canlı değil: etiket verinin zaman damgasını yazar (lib/data-date.ts)
  /Kamuya Açık Bildirim ve Veri Özetleri|İstihbarat Platformu/, // sitenin tek vaadi: lib/site-copy.ts
];

/** Başlık istisnasının uygulandığı kalıplar. Diğer bütün kalıplar derlenmiş çıktıda koşulsuz yasaktır. */
export const DATA_EXEMPT = [AI_ASCII, AI_CIRCUMFLEX];
/** Eşleşmenin HER İKİ yanında, aynı başlıkta aynen bulunması gereken en az harf/rakam sayısı (boşluk sayılmaz). */
export const MIN_SIDE_CONTEXT = 8;
const CONTEXT_CHARS = 80; // normalize edilmiş bağlamın her yandaki uzunluğu
const RAW_WINDOW = 800; // ham metinde her yanda bakılan pencere (etiketler ve kaçışlar yer tutar)

const ENTITIES = { amp: "&", quot: '"', apos: "'", lt: "<", gt: ">", nbsp: " " };

/**
 * Karşılaştırma biçimi: HTML etiketi/varlığı, JSON kaçışı ve noktalama tek boşluğa iner; harf ve rakam kalır, küçük
 * harfe çevrilir. Baştaki/sondaki boşluk korunur (sözcük sınırı bilgisi).
 */
export function normalizeText(s) {
  return s
    .replace(/<[^<>]*>/g, " ")
    .replace(/\\+u([0-9a-fA-F]{4})/g, (_, h) => String.fromCharCode(parseInt(h, 16)))
    .replace(/\\+[nrt]/g, " ")
    .replace(/&#x([0-9a-fA-F]+);/g, (_, h) => String.fromCodePoint(parseInt(h, 16)))
    .replace(/&#(\d+);/g, (_, d) => String.fromCodePoint(+d))
    .replace(/&([a-z]+);/g, (m, n) => ENTITIES[n] ?? m)
    .toLocaleLowerCase("tr")
    .replace(/[^\p{L}\p{N}]+/gu, " ");
}

function matchesOf(rx, text) {
  const g = new RegExp(rx.source, rx.flags.includes("g") ? rx.flags : rx.flags + "g");
  return Array.from(text.matchAll(g), (m) => ({ index: m.index, text: m[0] }));
}

/** Bir metindeki bütün yasaklı ifadeler (istisnasız): kaynak kodu taraması bunu kullanır. */
export const forbiddenIn = (text) => FORBIDDEN.flatMap((rx) => matchesOf(rx, text)).map((m) => m.text);

const QUOTED_TITLE_LINE = /^\s*[-*]\s+\*\*(.+?)\*\*/; // günlük raporlardaki alıntı: "- **ŞİRKET: başlık** — tür"

/**
 * Başlık derlemi: rapor dosyalarının (ham JSON metni) `title` alanı ve gövdedeki alıntı başlık satırları; yalnız
 * DATA_EXEMPT ailesinden bir ifade içerenler, karşılaştırma biçiminde. Okunamayan dosya atlanır (istisna doğmaz).
 */
export function titleCorpus(rawReports) {
  const out = [];
  for (const raw of rawReports) {
    if (!DATA_EXEMPT.some((rx) => rx.test(raw))) continue;
    let doc;
    try { doc = JSON.parse(raw); } catch { continue; }
    if (!doc || typeof doc !== "object") continue;
    const titles = typeof doc.title === "string" ? [doc.title] : [];
    for (const line of typeof doc.body === "string" ? doc.body.split(/\r?\n/) : []) {
      const m = QUOTED_TITLE_LINE.exec(line);
      if (m) titles.push(m[1]);
    }
    for (const t of titles) if (DATA_EXEMPT.some((rx) => rx.test(t))) out.push(normalizeText(t).trim());
  }
  return out;
}

const letters = (s) => s.replace(/ /g, "").length;
function sharedSuffixLetters(a, b) { let n = 0; while (n < a.length && n < b.length && a[a.length - 1 - n] === b[b.length - 1 - n]) n++; return letters(a.slice(a.length - n)); }
function sharedPrefixLetters(a, b) { let n = 0; while (n < a.length && n < b.length && a[n] === b[n]) n++; return letters(a.slice(0, n)); }

/** Pencerenin kenarında yarım kalan etiketi atar (sol kenarda `…ass="x">`, sağ kenarda `<meta na…`). */
function trimPartialTags(left, right) {
  const gt = left.indexOf(">"), lt = left.indexOf("<");
  if (gt !== -1 && (lt === -1 || gt < lt)) left = left.slice(gt + 1);
  const rlt = right.lastIndexOf("<"), rgt = right.lastIndexOf(">");
  if (rlt !== -1 && rlt > rgt) right = right.slice(0, rlt);
  return [left, right];
}

function insideQuotedTitle(text, m, corpus) {
  if (!corpus.length) return false;
  const end = m.index + m.text.length;
  const [rawL, rawR] = trimPartialTags(text.slice(Math.max(0, m.index - RAW_WINDOW), m.index), text.slice(end, end + RAW_WINDOW));
  const needle = normalizeText(m.text).trim();
  const left = normalizeText(rawL).slice(-CONTEXT_CHARS);
  const right = normalizeText(rawR).slice(0, CONTEXT_CHARS);
  for (const title of corpus) {
    for (let at = title.indexOf(needle); at !== -1; at = title.indexOf(needle, at + 1)) {
      if (sharedSuffixLetters(left, title.slice(0, at)) >= MIN_SIDE_CONTEXT && sharedPrefixLetters(right, title.slice(at + needle.length)) >= MIN_SIDE_CONTEXT) return true;
    }
  }
  return false;
}

/**
 * Derlenmiş bir dosyadaki yasaklı ifadeler; yalnız DATA_EXEMPT ailesinden olup alıntılanan bir başlığın içinde duran
 * eşleşmeler düşülür. `corpus`: `titleCorpus` çıktısı.
 */
export function ownForbiddenIn(text, corpus) {
  return FORBIDDEN.flatMap((rx) => {
    const ms = matchesOf(rx, text);
    return DATA_EXEMPT.includes(rx) ? ms.filter((m) => !insideQuotedTitle(text, m, corpus)) : ms;
  }).map((m) => m.text);
}
