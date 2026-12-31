// Görünen metin taraması (visible-copy.test.mjs): yasaklı ifadeler ve "bu eşleşme bizim metnimiz mi, kaynak verisi mi" ayrımı.
//
// Denetlenen: sitenin KENDİ arayüz metni (src/ altında yazdığımız ve derlemede kurduğumuz cümleler).
// Denetlenmeyen: kaynak verisi, yani web/content ve web/public/data içinden sayfaya AYNEN taşınan metin (KAP başlığı,
// haber başlığı, rapor gövdesi). Gerçek bir bildirimin başlığı "Yapay Zekâ Destekli … Sözleşme İmzalanması" olabilir;
// bu bizim iddiamız değildir. Üretilmiş yorumun dili ayrı bir süzgeçle denetlenir (lib/neutral.ts, bot/esham/neutral.py).
//
// Ayrım, eşleşmenin ÇEVRESİNE bakar: derlenmiş sayfadaki eşleşme ancak bitişiğindeki metin de aynı veri dizgisinde
// aynen geçiyorsa veriye sayılır (en az MIN_SHARED_CONTEXT karakter). Tek başına duran bir etiket ("Hedef Fiyat") ya da
// çevresi veride geçmeyen bir cümle, aynı sözcükler veride bir yerde geçse bile, bizim metnimiz sayılır ve yakalanır.

// Kalıplar ifadenin kendisini arar; URL slug'ları ve iç anahtarlar ("ucuz" gibi id değerleri, "dusuk-fk") yakalanmaz.
export const FORBIDDEN = [
  /(düşük|yüksek)\s*=\s*(ucuz|pahalı|verimli|kârlı|fazla ödeme|az borçlu)/i,
  /yapay zeka (destekli|ile analiz|tarafından otomatik)/i,
  /yapay zekâ (destekli|ile analiz)/i,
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

/** Eşleşmenin iki yanında, veriyle ortak olması gereken en az karakter (normalize edilmiş, iki yanın toplamı). */
export const MIN_SHARED_CONTEXT = 16;
const CONTEXT_CHARS = 60; // normalize edilmiş bağlamın her yandaki uzunluğu
const RAW_WINDOW = 600; // ham metinde her yanda bakılan pencere (etiketler ve kaçışlar yer tutar)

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

function allMatches(text) {
  const out = [];
  for (const rx of FORBIDDEN) {
    const g = new RegExp(rx.source, rx.flags.includes("g") ? rx.flags : rx.flags + "g");
    for (const m of text.matchAll(g)) out.push({ index: m.index, text: m[0] });
  }
  return out;
}

/** Bir dosyanın yasaklı ifade içeren her yeri (veri/arayüz ayrımı yapmadan). */
export const forbiddenIn = (text) => allMatches(text).map((m) => m.text);

/**
 * Kaynak verisi derlemi: verilen ham dosya metinlerinden yasaklı ifade içerenler, karşılaştırma biçiminde.
 * (İfade içermeyen veri hiçbir eşleşmeyi açıklayamaz; saklanmaz.)
 */
export function dataCorpus(rawTexts) {
  const out = [];
  for (const t of rawTexts) if (FORBIDDEN.some((rx) => rx.test(t))) out.push(normalizeText(t));
  return out;
}

const commonSuffix = (a, b) => { let n = 0; while (n < a.length && n < b.length && a[a.length - 1 - n] === b[b.length - 1 - n]) n++; return n; };
const commonPrefix = (a, b) => { let n = 0; while (n < a.length && n < b.length && a[n] === b[n]) n++; return n; };

/** Pencerenin kenarında yarım kalan etiketi atar (sol kenarda `…ass="x">`, sağ kenarda `<meta na…`). */
function trimPartialTags(left, right) {
  const gt = left.indexOf(">"), lt = left.indexOf("<");
  if (gt !== -1 && (lt === -1 || gt < lt)) left = left.slice(gt + 1);
  const rlt = right.lastIndexOf("<"), rgt = right.lastIndexOf(">");
  if (rlt !== -1 && rlt > rgt) right = right.slice(0, rlt);
  return [left, right];
}

function fromData(text, m, corpus) {
  if (!corpus.length) return false;
  const end = m.index + m.text.length;
  const [rawL, rawR] = trimPartialTags(text.slice(Math.max(0, m.index - RAW_WINDOW), m.index), text.slice(end, end + RAW_WINDOW));
  const needle = normalizeText(m.text).trim();
  const left = normalizeText(rawL).slice(-CONTEXT_CHARS);
  const right = normalizeText(rawR).slice(0, CONTEXT_CHARS);
  for (const doc of corpus) {
    for (let at = doc.indexOf(needle); at !== -1; at = doc.indexOf(needle, at + 1)) {
      const shared = commonSuffix(left, doc.slice(Math.max(0, at - CONTEXT_CHARS), at)) + commonPrefix(right, doc.slice(at + needle.length, at + needle.length + CONTEXT_CHARS));
      if (shared >= MIN_SHARED_CONTEXT) return true;
    }
  }
  return false;
}

/**
 * Derlenmiş bir dosyada BİZİM metnimize ait yasaklı ifadeler: kaynak verisinden aynen taşınan eşleşmeler düşülür.
 * `corpus`: `dataCorpus` çıktısı. Derlem boşsa hiçbir eşleşme veriye sayılmaz.
 */
export function ownForbiddenIn(text, corpus) {
  return allMatches(text).filter((m) => !fromData(text, m, corpus)).map((m) => m.text);
}
