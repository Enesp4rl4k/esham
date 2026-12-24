"use client";

import { useSyncExternalStore } from "react";
import { dataDateLabel, isOldData } from "@/lib/data-date";

const subscribe = () => () => {};
// Saat başına yuvarlanır: anlık görüntü çizimler arasında sabit kalmalı.
const visitHour = () => Math.floor(Date.now() / 3_600_000) * 3_600_000;

/**
 * Veri tarihi + eskilik uyarısı. Statik sayfa günlerce aynı kalabilir: ilk çizim derleme anına (``builtAt``),
 * tarayıcıda ise ziyaret anına göre hesaplanır.
 */
export function DataDate({ asOf, builtAt, carried = false }: Readonly<{ asOf: string | null | undefined; builtAt: number; carried?: boolean }>) {
  const now = useSyncExternalStore(subscribe, visitHour, () => builtAt);
  const old = carried || isOldData(asOf, now);
  return <span className={old ? "text-amber-400" : undefined} data-data-date>{dataDateLabel(asOf, now, carried)}</span>;
}
