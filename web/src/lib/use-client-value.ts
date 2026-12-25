"use client";

import { useState, useSyncExternalStore } from "react";

const subscribe = () => () => {};

/**
 * Yalnız tarayıcıda bilinen bir değeri (depolama, ziyaret saati) bileşen başına BİR KEZ okur.
 * Sunucu çıktısı ve ilk (hidrasyon) çizimi ``serverValue`` ile yapılır, ardından tarayıcı değeri gelir.
 */
export function useClientValue<T>(read: () => T, serverValue: T): T {
  const [snapshot] = useState(() => {
    let cache: { value: T } | null = null;
    return () => (cache ??= { value: read() }).value;
  });
  return useSyncExternalStore(subscribe, snapshot, () => serverValue);
}

/** Sunucu çıktısında ve hidrasyon çiziminde ``false``, tarayıcıda ``true``. */
export function useIsClient(): boolean {
  return useSyncExternalStore(subscribe, () => true, () => false);
}

/**
 * Adres çubuğundaki sorgu metni; sunucuda ``null``. Önbelleğe alınmaz: istemci içi gezinmede
 * adres, ilk çizimden sonra güncellenir.
 */
export function useLocationSearch(): string | null {
  return useSyncExternalStore(subscribe, () => window.location.search, () => null);
}
