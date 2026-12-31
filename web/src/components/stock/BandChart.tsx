import { dmy, num, ratio, splitSegments, weekOf, type BandSeries } from "@/lib/stock-page";
import { ChartOverlay, type ScanData } from "./ChartOverlay";
import { SrTable } from "./ui";

const W = 360, H = 190, L = 40, R = 92, T = 14, B = 26;
/**
 * Çarpanın kendi geçmişi: haftalık çizgi + en düşük / medyan / en yüksek yatay çizgileri + son haftanın noktası.
 * Etiketler çizginin sağında; ekran okuyucu için özet tablo eklenir.
 */
export function BandChart({ s }: { s: BandSeries }) {
  const pts = s.points;
  const { min, median, max } = s.stats;
  const pad = (max - min) * 0.08 || 0.1;
  const lo = Math.max(0, min - pad), hi = max + pad;
  const t0 = Date.parse(pts[0].date), t1 = Date.parse(pts[pts.length - 1].date);
  const X = (d: string) => L + ((W - L - R) * (t1 === t0 ? 0.5 : (Date.parse(d) - t0) / (t1 - t0)));
  const Y = (v: number) => T + ((hi - v) / (hi - lo)) * (H - T - B);
  const segs = splitSegments(pts);
  const last = pts[pts.length - 1];
  const years: string[] = [];
  for (let y = Number(pts[0].date.slice(0, 4)) + 1; y <= Number(last.date.slice(0, 4)); y++) years.push(String(y));
  const refs: [string, number, string][] = [["en yüksek", max, "dash"], ["medyan", median, "dash med2"], ["en düşük", min, "dash"]];
  // Etiketler üstten alta en az 12 px arayla yerleşir (çizgi konumu değişmez, yalnızca yazı kayar).
  let prevY = -Infinity;
  const labelY = refs.map(([, v]) => { const y = Math.max(Y(v) + 3.5, prevY + 12); prevY = y; return y; });
  const scan: ScanData = {
    plot: [L, 0, W - L - R, H], name: s.name, median,
    xs: pts.map((p) => Number(X(p.date).toFixed(1))), ys: pts.map((p) => Number(Y(p.value).toFixed(1))),
    dates: pts.map((p) => p.date), vals: pts.map((p) => Number(p.value.toFixed(4))), guide: [T, H - B],
  };
  return (
    <>
      <div className="cf">
      <svg viewBox={`0 0 ${W} ${H}`} className="chart" aria-hidden="true" focusable="false">
        {refs.map(([lab, v, cls], k) => (
          <g key={lab}>
            <line x1={L} x2={W - R} y1={Y(v).toFixed(1)} y2={Y(v).toFixed(1)} className={cls} />
            <text x={W - R + 4} y={labelY[k].toFixed(1)} className="tm" fontSize={10}>{`${lab} ${ratio(v)}`}</text>
          </g>
        ))}
        {segs.filter((sg) => sg.length > 1).map((sg, i) => <polyline key={i} points={sg.map((p) => `${X(p.date).toFixed(1)},${Y(p.value).toFixed(1)}`).join(" ")} className="ln c1" />)}
        <circle cx={X(last.date).toFixed(1)} cy={Y(last.value).toFixed(1)} r={4} className="m c1"><title>{`${weekOf(last.date)}: ${ratio(last.value)}`}</title></circle>
        {years.map((y) => {
          const x = X(`${y}-01-01`);
          return x > L && x < W - R ? <text key={y} x={x.toFixed(1)} y={H - 8} textAnchor="middle" className="t" fontSize={10.5}>{y}</text> : null;
        })}
        <text x={L} y={H - 8} textAnchor="start" className="tm" fontSize={10}>{dmy(pts[0].date)}</text>
      </svg>
      <ChartOverlay W={W} H={H} caption={`${s.name} geçmişi`} scan={scan} />
      </div>
      <SrTable
        caption={`${s.name} geçmişi (haftalık, hesaplanan)`}
        head={["Gösterge", "Değer", "Tarih"]}
        rows={[
          ["En düşük", ratio(min) ?? "", ""], ["Medyan", ratio(median) ?? "", ""], ["En yüksek", ratio(max) ?? "", ""],
          ["Son hafta", ratio(last.value) ?? "", weekOf(last.date)], ["Hafta sayısı", num(pts.length, 0) ?? "", `${dmy(pts[0].date)} – ${dmy(last.date)}`],
        ]}
      />
    </>
  );
}
