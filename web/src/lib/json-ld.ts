/**
 * JSON-LD'yi <script type="application/ld+json"> içine güvenle basmak için tek yer.
 * JSON.stringify "<" karakterini kaçırmaz; veriden gelen bir "</script>" betik etiketini erken kapatır.
 * "<" → "\u003c" (Next.js JSON-LD kılavuzundaki yöntem); JSON olarak ayrıştırılınca değer aynıdır.
 * JSON-LD basan her yer bunu kullanır (json-ld.test.mjs denetler).
 */
export function jsonLdScript(data: unknown): string {
  return JSON.stringify(data).replace(/</g, "\\u003c");
}
