/** İzleme listesi (tarayıcıda, hesapsız). Ön tanımlı hisse YOK: ilk açılışta liste boştur; örnekler yalnızca dokunulunca eklenir. */
export const WATCHLIST_STORAGE_KEY = "esham_user_watchlist";

/** Boş durumda düğme olarak sunulan örnekler (kendiliğinden eklenmez). */
export const WATCHLIST_EXAMPLES = ["THYAO", "ASELS", "BIMAS", "TUPRS", "EREGL", "KCHOL"] as const;

/** Depolanan değeri okur; yoksa/bozuksa boş liste. Yalnızca hisse kodu biçimindeki dizgeleri alır. */
export function parseWatchlist(raw: string | null | undefined): string[] {
  if (!raw) return [];
  try {
    const v: unknown = JSON.parse(raw);
    if (!Array.isArray(v)) return [];
    const out: string[] = [];
    for (const x of v) {
      if (typeof x !== "string") continue;
      const t = x.trim().toUpperCase();
      if (/^[A-Z0-9]{2,8}$/.test(t) && !out.includes(t)) out.push(t);
    }
    return out;
  } catch {
    return [];
  }
}

export function toggleWatch(list: readonly string[], ticker: string): string[] {
  const t = ticker.toUpperCase();
  return list.includes(t) ? list.filter((x) => x !== t) : [...list, t];
}
