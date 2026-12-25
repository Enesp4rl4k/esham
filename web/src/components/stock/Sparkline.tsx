import { num, weekOf, type Spark } from "@/lib/stock-page";
import { SrTable } from "./ui";

const SW = 360, SH = 70;

/** Başlıktaki 5 yıllık haftalık kapanış çizgisi: en düşük ve en yüksek nokta değerle işaretlidir. */
export function Sparkline({ spark }: { spark: Spark }) {
  const { points, minIdx, maxIdx } = spark;
  const maxV = points[maxIdx][1], minV = points[minIdx][1];
  const span = maxV - minV || 1;
  const px = (i: number) => 6 + ((SW - 12) * i) / (points.length - 1);
  const py = (v: number) => 8 + ((maxV - v) / span) * (SH - 22);
  const li = points.length - 1;
  return (
    <>
      <svg viewBox={`0 0 ${SW} ${SH}`} className="chart spark" aria-hidden="true" focusable="false">
        <polyline points={points.map((p, i) => `${px(i).toFixed(1)},${py(p[1]).toFixed(1)}`).join(" ")} className="ln c0" />
        <circle cx={px(li).toFixed(1)} cy={py(points[li][1]).toFixed(1)} r={3.5} className="m c0" />
        <text x={px(maxIdx).toFixed(1)} y={(py(maxV) - 4).toFixed(1)} textAnchor="middle" className="tm" fontSize={10}>{num(maxV, 2, 2)}</text>
        <text x={px(minIdx).toFixed(1)} y={(py(minV) + 12).toFixed(1)} textAnchor="middle" className="tm" fontSize={10}>{num(minV, 2, 2)}</text>
      </svg>
      <SrTable
        caption="Haftalık kapanış özeti"
        head={["Gösterge", "Fiyat (TL)", "Hafta (başlangıç tarihi)"]}
        rows={[["En düşük", num(minV, 2, 2) ?? "", weekOf(points[minIdx][0])], ["En yüksek", num(maxV, 2, 2) ?? "", weekOf(points[maxIdx][0])], ["Son", num(points[li][1], 2, 2) ?? "", weekOf(points[li][0])]]}
      />
    </>
  );
}
