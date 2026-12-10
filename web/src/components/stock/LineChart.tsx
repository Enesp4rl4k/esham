import { num, type LineSeries, pct, periodRefs, ppChange } from "@/lib/stock-page";
import { ChartOverlay, type OvPoint } from "./ChartOverlay";
import { SrTable } from "./ui";

function niceStep(rng: number, target = 4): number {
  const raw = rng / target;
  const mag = 10 ** Math.floor(Math.log10(raw));
  for (const m of [1, 2, 2.5, 5, 10]) if (raw <= m * mag) return m * mag;
  return 10 * mag;
}

/** Seriye göre şekil: ● ■ ▲ — renge bağımlı okuma gerekmez. */
export function Marker({ shape, x, y, cls, r = 4 }: { shape: 0 | 1 | 2; x: number; y: number; cls: string; r?: number }) {
  if (shape === 0) return <circle cx={x.toFixed(1)} cy={y.toFixed(1)} r={r - 0.5} className={`m ${cls}`} />;
  if (shape === 1) return <rect x={(x - r + 0.5).toFixed(1)} y={(y - r + 0.5).toFixed(1)} width={2 * r - 1} height={2 * r - 1} className={`m ${cls}`} />;
  return <polygon points={`${x.toFixed(1)},${(y - r - 0.5).toFixed(1)} ${(x + r).toFixed(1)},${(y + r - 0.5).toFixed(1)} ${(x - r).toFixed(1)},${(y + r - 0.5).toFixed(1)}`} className={`m ${cls}`} />;
}

export function Legend({ series }: { series: LineSeries[] }) {
  return (
    <div className="legend">
      {series.map((s) => (
        <span key={s.name} className="lg">
          <svg viewBox="0 0 14 14" width={14} height={14} aria-hidden="true"><Marker shape={s.shape} x={7} y={7} cls={s.cls} r={5} /></svg>
          {s.name}
        </span>
      ))}
    </div>
  );
}

/** Yıllık/çeyreklik değerleri gösteren görünür özet tablo (aynı zamanda grafiğin metin karşılığı). */
export function MiniTable({ series, labels, fmt = (v: number) => num(v, 1) ?? "" }: { series: LineSeries[]; labels: string[]; fmt?: (v: number) => string }) {
  return (
    <table className="mt">
      <thead>
        <tr><th></th>{labels.map((x, i) => <th key={i}>{x}</th>)}</tr>
      </thead>
      <tbody>
        {series.map((s) => (
          <tr key={s.name}>
            <th scope="row">{s.name}</th>
            {s.vals.map((v, i) => <td key={i}>{v !== null ? fmt(v) : "—"}</td>)}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/**
 * Çok serili çizgi grafiği. Boş (null) noktada çizgi kırılır, interpolasyon yapılmaz.
 * `table`: true ise görünür özet tablo eklenir; false ise gizli (ekran okuyucu) tablo.
 */
export function LineChart({
  series, labels, caption, W = 360, H = 200, labelPoints = false, fmt = (v: number) => pct(v, 1) ?? "", table = false, legend = false, period, exactFmt, rowsAt,
}: {
  series: LineSeries[]; labels: string[]; caption: string; W?: number; H?: number; labelPoints?: boolean; fmt?: (v: number) => string; table?: boolean; legend?: boolean;
  /** Etiketler yıl ("2025") ya da çeyrek ("2025/6") ise ipucunda puan değişimi (önceki yıl / önceki çeyrek) gösterilir */
  period?: "year" | "quarter";
  /** İpucundaki tam değer biçimi (varsayılan: yüzde) */
  exactFmt?: (v: number) => string;
  /** İpucuna eklenecek satırlar (ör. önceki noktaya göre değişim); i = nokta sırası */
  rowsAt?: (i: number) => string[];
}) {
  const allv = series.flatMap((s) => s.vals).filter((v): v is number => v !== null);
  if (!allv.length) return null;
  const ymin = Math.min(...allv);
  let ymax = Math.max(...allv);
  if (ymax === ymin) ymax = ymin + 1;
  const step = niceStep(ymax - ymin);
  const t0 = Math.floor(ymin / step) * step;
  const t1 = Math.ceil(ymax / step) * step;
  const L = 40, R = 14, T = 14 + (labelPoints ? 8 : 0), B = 28;
  const cnt = labels.length;
  const X = (i: number) => L + (W - L - R) * (cnt > 1 ? i / (cnt - 1) : 0.5);
  const Y = (v: number) => T + ((t1 - v) / (t1 - t0)) * (H - T - B);
  const ticks: number[] = [];
  for (let tv = t0, k = 0; tv <= t1 + step * 1e-6 && k <= 12; tv += step, k++) ticks.push(tv);
  // Etkileşim: her etiket (dönem) bir sütun; ipucu o dönemde tüm serilerin değerini ve puan değişimini gösterir.
  const refs = period ? periodRefs(labels, period) : null;
  const colW = cnt > 1 ? (W - L - R) / (cnt - 1) : W - L - R;
  const exact = exactFmt ?? ((v: number) => pct(v, 2) ?? "");
  const points: OvPoint[] = labels.map((lab, i) => {
    const rows: string[] = [];
    const hl: OvPoint["hl"] = [["l", X(i), T, H - B]];
    let top = H - B;
    for (const s of series) {
      const v = s.vals[i];
      if (v === null) { rows.push(`${s.name}: veri yok`); continue; }
      rows.push(`${s.name}: ${exact(v)}`);
      hl.push(["c", X(i), Y(v), 7]);
      top = Math.min(top, Y(v));
      if (refs) {
        const cmp = (name: string, idx: number | null, bl: string | null) => {
          const pv = idx !== null ? s.vals[idx] : null;
          const c = ppChange(v, pv);
          rows.push(`  ${name} (${bl ?? "?"}${pv !== null ? `: ${exact(pv)}` : ""}): ${c.text ?? `— (${idx === null ? "bu seride yok" : "veri yok"})`}`);
        };
        cmp(period === "quarter" ? "Geçen yılın aynı çeyreği" : "Önceki yıl", refs[i].yoy.idx, refs[i].yoy.label);
        if (period === "quarter") cmp("Önceki çeyrek", refs[i].qoq.idx, refs[i].qoq.label);
      }
    }
    if (rowsAt) rows.push(...rowsAt(i));
    return {
      x: X(i), ay: top - 12, hit: [X(i) - colW / 2, 0, colW, H], title: lab, rows,
      note: refs ? "değişim = puan farkı (oranlar zaten %)" : undefined,
      aria: `${lab}: ${rows.map((r) => r.trim()).join("; ")}`, hl,
    };
  });
  return (
    <>
      {legend && <Legend series={series} />}
      <div className="cf">
      <svg viewBox={`0 0 ${W} ${H}`} className="chart" aria-hidden="true" focusable="false">
        {ticks.map((tv, k) => {
          const yy = Y(tv);
          const zero = Math.abs(tv) < step * 1e-6;
          return (
            <g key={k}>
              <line x1={L} x2={W - R} y1={yy.toFixed(1)} y2={yy.toFixed(1)} className={zero ? "zero" : "gl"} />
              <text x={L - 6} y={(yy + 3.5).toFixed(1)} textAnchor="end" className="tm" fontSize={10}>{num(tv, step < 1 ? 2 : 1)}</text>
            </g>
          );
        })}
        {labels.map((lab, i) => <text key={i} x={X(i).toFixed(1)} y={H - 8} textAnchor="middle" className="t" fontSize={10.5}>{lab}</text>)}
        {series.map((s) => {
          const segs: [number, number][][] = [];
          let seg: [number, number][] = [];
          s.vals.forEach((v, i) => {
            if (v === null) { if (seg.length) segs.push(seg); seg = []; } else seg.push([X(i), Y(v)]);
          });
          if (seg.length) segs.push(seg);
          return (
            <g key={s.name}>
              {segs.filter((sg) => sg.length > 1).map((sg, i) => <polyline key={i} points={sg.map(([a, b]) => `${a.toFixed(1)},${b.toFixed(1)}`).join(" ")} className={`ln ${s.cls}`} />)}
              {s.vals.map((v, i) => v === null ? null : (
                <g key={i}>
                  <title>{`${s.name} · ${labels[i]}: ${fmt(v)}`}</title>
                  <Marker shape={s.shape} x={X(i)} y={Y(v)} cls={s.cls} />
                  {labelPoints && <text x={X(i).toFixed(1)} y={(Y(v) - 9).toFixed(1)} textAnchor="middle" className="tv" fontSize={10.5}>{fmt(v)}</text>}
                </g>
              ))}
            </g>
          );
        })}
      </svg>
      <ChartOverlay W={W} H={H} caption={caption} points={points} />
      </div>
      {table ? <MiniTable series={series} labels={labels} fmt={(v) => num(v, 1) ?? ""} /> : (
        <SrTable caption={caption} head={["Seri", ...labels]} rows={series.map((s) => [s.name, ...s.vals.map((v) => (v === null ? "veri yok" : fmt(v)))])} />
      )}
    </>
  );
}
