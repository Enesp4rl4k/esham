import type { UniverseStock } from "@/lib/stocks";
import { UNUSUAL_NOTE, annualLabel, isUnusual } from "@/lib/programmatic";

/** Liste hücresi: oran son 12 aya değil yıllık tabloya dayanıyorsa değerin altında "Yıllık · 2025"; paydası çok küçükse "olağan dışı". */
export function AnnualNote({ s, k }: Readonly<{ s: UniverseStock; k: string }>) {
  const label = annualLabel(s, k);
  return (
    <>
      {label && <span className="block font-sans text-xs text-zinc-400" data-annual-ratio>{label}</span>}
      {isUnusual(s, k) && <span className="block font-sans text-xs text-zinc-400" title={UNUSUAL_NOTE} data-unusual-ratio>olağan dışı</span>}
    </>
  );
}

/** Tablo altı açıklaması; tabloda gösterilen oranlardan (`keys`) işaretli olan yoksa çizilmez. */
export function UnusualLegend({ rows, keys }: Readonly<{ rows: UniverseStock[]; keys: readonly string[] }>) {
  return rows.some((s) => keys.some((k) => isUnusual(s, k))) ? <p className="mt-2 text-xs text-zinc-400" data-unusual-legend>{UNUSUAL_NOTE}</p> : null;
}
