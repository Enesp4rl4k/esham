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

// Tek kaynak: aynı sayfadaki bütün bileşenler ve diğer sekmeler aynı listeyi görür.
const CHANGE_EVENT = "esham:watchlist";
const EMPTY: string[] = [];
let cachedRaw: string | null = null;
let cachedList: string[] = EMPTY;
/** Depolama yazılamadıysa listenin bellekteki hali. */
let unsaved: string[] | null = null;

/** Değişmedikçe aynı dizi referansını döndürür (useSyncExternalStore şartı). */
export function getWatchlist(): string[] {
  if (unsaved) return unsaved;
  let raw: string | null = null;
  try {
    raw = localStorage.getItem(WATCHLIST_STORAGE_KEY);
  } catch {
    // Depolama kapalıysa liste boş
  }
  if (raw !== cachedRaw) {
    cachedRaw = raw;
    cachedList = parseWatchlist(raw);
  }
  return cachedList;
}

/** Sunucu çıktısı ve hidrasyon çizimi: boş liste. */
export function getServerWatchlist(): string[] {
  return EMPTY;
}

export function toggleStoredWatch(ticker: string): void {
  const updated = toggleWatch(getWatchlist(), ticker);
  try {
    localStorage.setItem(WATCHLIST_STORAGE_KEY, JSON.stringify(updated));
    unsaved = null;
  } catch {
    unsaved = updated;
  }
  window.dispatchEvent(new Event(CHANGE_EVENT));
}

/** ``storage`` olayı yalnız diğer sekmelerde tetiklenir; aynı sekme için kendi olayımız var. */
export function subscribeWatchlist(onChange: () => void): () => void {
  const onStorage = (e: StorageEvent) => {
    if (e.key !== null && e.key !== WATCHLIST_STORAGE_KEY) return;
    unsaved = null;
    onChange();
  };
  window.addEventListener("storage", onStorage);
  window.addEventListener(CHANGE_EVENT, onChange);
  return () => {
    window.removeEventListener("storage", onStorage);
    window.removeEventListener(CHANGE_EVENT, onChange);
  };
}
