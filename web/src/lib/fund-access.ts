/**
 * "Kimler alabilir?" türetmesi. TEFAS verisinde nitelikli yatırımcı alanı YOK; kural SPK'nın Yatırım Fonlarına
 * İlişkin Esaslar Tebliği'ne (III-52.1) dayanır: serbest fon katılma payları yalnızca nitelikli yatırımcılara satılır.
 * Bu yüzden sonuç TEFAS'tan okunan bir bilgi değil, fon türünden/adından türetilmiş bir çıkarımdır.
 * Sade Node test koşucusu uzantısız göreli import çözemediği için katlama burada tekrarlanır.
 */

export type FundAccess = "nitelikli" | "genel";

const fold = (s: string) =>
  s.replace(/İ/g, "i").replace(/I/g, "i").toLowerCase().replace(/ı/g, "i").normalize("NFD").replace(/[̀-ͯ]/g, "");

export const ACCESS_EXPLAIN_NITELIKLI = "Serbest fon: SPK tebliği gereği yalnızca nitelikli yatırımcılara satılır (fon türünden türetilmiştir).";
export const ACCESS_EXPLAIN_GENEL = "Bu veride nitelikli yatırımcıya özel olduğuna dair bir işaret yok (fon türünden türetilmiştir).";
export const NITELIKLI_WHO =
  "Nitelikli yatırımcı: SPK'nın belirlediği tutarın üzerinde finansal varlığı olan ya da profesyonel müşteri sayılan yatırımcılar. Güncel tutar SPK'nın sitesinde yer alır.";
export const NITELIKLI_LINE = "Nitelikli yatırımcıya özel — serbest fon; SPK tebliği gereği yalnızca nitelikli yatırımcılara satılır.";

export function fundAccess(fund: { name?: string | null; category?: string | null }): FundAccess {
  if (fund.category && fold(fund.category.trim()) === "serbest") return "nitelikli";
  const n = fold(fund.name ?? "");
  if (/(^|[^a-z0-9])serbest([^a-z0-9]|$)/.test(n)) return "nitelikli";
  if (/(^|[^a-z0-9])ozel\s+fon([^a-z0-9]|$)/.test(n)) return "nitelikli";
  return "genel";
}

export const isNitelikli = (f: { name?: string | null; category?: string | null }) => fundAccess(f) === "nitelikli";

export const accessExplain = (f: { name?: string | null; category?: string | null }) =>
  isNitelikli(f) ? ACCESS_EXPLAIN_NITELIKLI : ACCESS_EXPLAIN_GENEL;

export function accessCounts(funds: { name?: string | null; category?: string | null }[]) {
  const nitelikli = funds.filter(isNitelikli).length;
  return { all: funds.length, nitelikli, genel: funds.length - nitelikli };
}
