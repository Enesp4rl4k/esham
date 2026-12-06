import { money, type BarItem } from "@/lib/stock-page";
import { SrTable } from "./ui";

/**
 * Değer etiketli çubuk grafiği (+ isteğe bağlı alt satırda yıllık/çeyreklik değişim). El yapımı SVG, sunucuda çizilir.
 * Negatif değerler sıfır çizgisinin altına iner; veri olmayan çubuk "veri yok" yazar (sıfır gibi çizilmez).
 * Renk tek sinyal değil: değişim satırında ▲/▼ ve +/− işareti var. Ekran okuyucu için gizli tablo eklenir.
 */
export function BarChart({
  items, caption, cls = "c1", fmt = (v: number) => money(v) ?? "", W = 360, H = 204, unitNote,
}: {
  items: BarItem[]; caption: string; cls?: "c1" | "c2" | "c3"; fmt?: (v: number) => string; W?: number; H?: number; unitNote?: string;
}) {
  const vals = items.map((i) => i.v).filter((v): v is number => v !== null);
  if (!vals.length) return null;
  const hasSub = items.some((i) => i.sub);
  let hi = Math.max(0, ...vals);
  const lo = Math.min(0, ...vals);
  if (hi === lo) hi = 1;
  const top = 24;
  let bot = H - (hasSub ? 46 : 32);
  if (lo < 0) bot -= 16;
  const y = (v: number) => top + ((hi - v) / (hi - lo)) * (bot - top);
  const y0 = y(0);
  const slot = (W - 16) / items.length;
  const bw = Math.min(slot * 0.56, 38);
  return (
    <>
      <svg viewBox={`0 0 ${W} ${H}`} className="chart" aria-hidden="true" focusable="false">
        <line x1={0} x2={W} y1={y0.toFixed(1)} y2={y0.toFixed(1)} className="zero" />
        <text x={0} y={(y0 - 4).toFixed(1)} className="tm" fontSize={9}>0</text>
        {items.map((it, i) => {
          const cx = 8 + slot * i + slot / 2;
          const v = it.v;
          const els: React.ReactNode[] = [];
          if (v === null) {
            els.push(<text key="n" x={cx.toFixed(1)} y={(y0 - 8).toFixed(1)} textAnchor="middle" className="tm" fontSize={10}>veri yok</text>);
          } else {
            let h = Math.abs(y0 - y(v));
            if (v !== 0) h = Math.max(h, 1.5);
            const up = v >= 0;
            const ry = up ? y0 - h : y0;
            els.push(<rect key="r" x={(cx - bw / 2).toFixed(1)} y={ry.toFixed(1)} width={bw.toFixed(1)} height={h.toFixed(1)} rx={3} className={cls} />);
            els.push(<text key="v" x={cx.toFixed(1)} y={(up ? ry - 5 : y0 + h + 13).toFixed(1)} textAnchor="middle" className="tv" fontSize={11}>{fmt(v)}</text>);
          }
          return (
            <g key={i}>
              <title>{it.tip}</title>
              {els}
              <text x={cx.toFixed(1)} y={H - (hasSub ? 28 : 10)} textAnchor="middle" className="t" fontSize={11}>{it.label}</text>
              {it.sub && <text x={cx.toFixed(1)} y={H - 11} textAnchor="middle" className={it.subDir === 1 ? "up" : it.subDir === -1 ? "down" : "tm"} fontSize={10}>{it.sub}</text>}
            </g>
          );
        })}
      </svg>
      <SrTable
        caption={caption + (unitNote ? ` (${unitNote})` : "")}
        head={["Dönem", "Değer", ...(hasSub ? ["Değişim"] : [])]}
        rows={items.map((it) => [it.label, it.v === null ? "veri yok" : fmt(it.v), ...(hasSub ? [it.sub ?? "—"] : [])])}
      />
    </>
  );
}

