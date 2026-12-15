/**
 * Ana sayfadaki otomatik özet bloğunun seçimi ve rapor türüne göre uyarı.
 *
 * Vaat: BIST şirket bildirimlerinin özetleri ve fon/oran verisi notları; kaynak + tarih her satırda.
 * Seçim kuralları içerik üst verisinden türetilir (kategori + etiket + kaynak); sabit kod listesi yoktur.
 * Dosyalar silinmez ya da değiştirilmez: yalnızca ana sayfada ne gösterileceği daralır; her rapor kendi sayfasında durur.
 */
import type { Report } from "./content-utils";

/** Ana sayfa bloğuna girebilen kategoriler (vaat: BIST + halka arz/KAP). Küresel, gündem, kripto, teknoloji girmez. */
export const HOME_FEED_CATEGORIES: ReadonlySet<string> = new Set(["bist", "ipo"]);

const has = (xs: readonly string[] | undefined, re: RegExp) => (xs ?? []).some((x) => re.test(x));

/** KAP bildirimi özeti mi: yapılandırılmış `kap` alanı, "KAP" etiketi ya da KAP + izahname kaynağı. */
export function isKapSummary(r: Pick<Report, "kap" | "tags" | "sources" | "category">): boolean {
  if (r.kap) return true;
  if (has(r.tags, /^kap$/i)) return true;
  return r.category === "ipo" && has(r.sources, /^kap$/i);
}

/** Fon veri notu mu: TEFAS/fon etiketli ya da kaynağı TEFAS olan kayıt. */
export function isFundNote(r: Pick<Report, "tags" | "sources">): boolean {
  return has(r.tags, /^(tefas|fon|fonlar)$/i) || has(r.sources, /^tefas$/i);
}

const TR_CHARS = /[ığüşöçİĞÜŞÖÇ]/;
const EN_WORDS = /\b(the|and|says|with|from|more|how|why|what|will|its|are|for)\b/i;

/** Başlık Türkçe mi: Türkçe harf varsa evet; yoksa belirgin İngilizce sözcükler içermiyorsa evet. */
export function isTurkishTitle(title: string): boolean {
  if (TR_CHARS.test(title)) return true;
  return !EN_WORDS.test(title);
}

/** Ana sayfada gösterilebilir mi: izinli kategori + (KAP özeti | fon notu) + Türkçe başlık + kaynak var. */
export function isHomeFeedItem(r: Report): boolean {
  if (!HOME_FEED_CATEGORIES.has(r.category)) return false;
  if (!(isKapSummary(r) || isFundNote(r))) return false;
  if (!isTurkishTitle(r.title)) return false;
  if (r.legacyMinimal) return false; // "eski kayıt" yalın görünümleri ana sayfada yer almaz (rapor sayfasında durur)
  return r.sources.length > 0 && !!r.publishedAt;
}

/** En yeniden eskiye `limit` kayıt (girdi zaten tarihe göre sıralıysa sırayı korur). */
export function selectHomeFeed(reports: Report[], limit: number): Report[] {
  return reports.filter(isHomeFeedItem).slice(0, limit);
}

/** Rapor sayfasındaki uyarı türü: KAP bildirimi özeti mi, genel otomatik rapor mu. */
export function noticeKind(r: Pick<Report, "kap" | "tags" | "sources" | "category">): "kap" | "generic" {
  return isKapSummary(r) ? "kap" : "generic";
}
