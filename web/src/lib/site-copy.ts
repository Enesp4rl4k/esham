/**
 * Sitenin tek vaadi ve onu taşıyan metinler (tek kaynak).
 * Ana sayfa h1'i, <title>, meta açıklama, OG/Twitter, JSON-LD, manifest ve alt bilgi buradan beslenir;
 * sayı (hisse adedi) veriden gelir, elle yazılmaz.
 */
export const PROMISE_H1 = "Her hisseyi rakamlarla anla.";
/** Ana sayfa <title> (≤60; test: site-copy.test.mjs): marka + vaat. */
export const HOME_TITLE = "Esham — Her hisseyi rakamlarla anla";
export const FOOTER_TAGLINE = "Her hisseyi rakamlarla anla: oranlar bilançodan hesaplanır, kaynağı ve tarihi yanında yazar.";

/** "N hissenin" / "Hisselerin": ana sayfadaki h1 altı cümlenin ilk sözcükleri (N veriden gelir). */
export function stocksPhrase(count: number | null | undefined): string {
  return typeof count === "number" && count > 0 ? `${count} hissenin` : "Hisselerin";
}

/** Meta açıklama (≤155): vaat + sayı; "yorum/tavsiye yok" notu. */
export function promiseDescription(count: number | null | undefined): string {
  const n = typeof count === "number" && count > 0 ? `${count} BIST hissesinin` : "BIST hisselerinin";
  return `${n} oranları, finansalları ve değerlemesi; bilançodan hesaplanır, kaynağı ve tarihi yanında yazar. Tavsiye değildir.`;
}

export const SOCIAL_TITLE = HOME_TITLE;
