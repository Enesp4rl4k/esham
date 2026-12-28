import type { UniverseStock } from "@/lib/stocks";
import { annualLabel } from "@/lib/programmatic";

/** Liste hücresi: oran son 12 aya değil yıllık tabloya dayanıyorsa değerin altında "Yıllık · 2025". */
export function AnnualNote({ s, k }: Readonly<{ s: UniverseStock; k: string }>) {
  const label = annualLabel(s, k);
  return label ? <span className="block font-sans text-xs text-zinc-400" data-annual-ratio>{label}</span> : null;
}
