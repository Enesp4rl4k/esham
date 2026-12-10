import { changeCell, changeRow, money, num, type BarItem } from "@/lib/stock-page";
import { ChartOverlay, type OvPoint } from "./ChartOverlay";
import { SrTable } from "./ui";

/**
 * Değer etiketli çubuk grafiği (+ isteğe bağlı alt satırlarda "yıllık" / "çeyreklik" değişim). El yapımı SVG, sunucuda çizilir;
 * üstüne ChartOverlay (istemci) hover / dokunma / klavye ipucunu ekler — JS kapalıyken grafik, etiketler ve tablo aynen okunur.
 * Negatif değerler sıfır çizgisinin altına iner; veri olmayan çubuk "veri yok" yazar (sıfır gibi çizilmez).
 * Renk tek sinyal değil: değişim satırında ▲/▼ ve +/− işareti var. Ekran okuyucu için gizli tablo eklenir.
 */
export function BarChart({
  items, caption, cls = "c1", fmt = (v: number) => money(v) ?? "", W = 360, H: H0 = 204, unitNote, signed = false,
}: {
  items: BarItem[]; caption: string; cls?: "c1" | "c2" | "c3"; fmt?: (v: number) => string; W?: number; H?: number; unitNote?: string;
  /** true: pozitif çubuk yeşil (up), negatif kırmızı (down); işaret ayrıca etiketteki +/− ve ipucunda da vardır */
  signed?: boolean;
}) {
  const vals = items.map((i) => i.v).filter((v): v is number => v !== null);
  if (!vals.length) return null;
  const hasChg = items.some((i) => i.chg);
  const twoRows = items.some((i) => i.chg?.qoq);
  const hasSub = hasChg || items.some((i) => i.sub);
  const H = H0 + (twoRows ? 14 : 0);
  const gutter = !hasChg ? 0 : twoRows ? 40 : 30;
  let hi = Math.max(0, ...vals);
  const lo = Math.min(0, ...vals);
  if (hi === lo) hi = 1;
  const top = 24;
  let bot = H - (twoRows ? 60 : hasSub ? 46 : 32);
  if (lo < 0) bot -= 16;
  const y = (v: number) => top + ((hi - v) / (hi - lo)) * (bot - top);
  const y0 = y(0);
  const slot = (W - 16 - gutter) / items.length;
  const bw = Math.min(slot * 0.56, 38);
  // Değişim satırı dar gelirse (~5,8 birim/karakter) önce ondalıksız, sonra okssuz yazılır; işaret (+/−) hep kalır.
  const level = ((): 0 | 1 | 2 => {
    for (const lv of [0, 1, 2] as const) {
      const w = Math.max(0, ...items.flatMap((i) => (i.chg ? [i.chg.yoy, ...(i.chg.qoq ? [i.chg.qoq] : [])] : [])).map((c) => changeRow(c, lv).length)) * 5.8;
      if (w <= slot - 4) return lv;
    }
    return 2;
  })();
  const exact = (it: BarItem) => it.valueText ?? (it.v === null ? "veri yok" : unitNote ? `${num(it.v, 2)} ${unitNote}` : fmt(it.v));
  const points: OvPoint[] = [];
  return (
    <>
      <div className="cf">
      <svg viewBox={`0 0 ${W} ${H}`} className="chart" aria-hidden="true" focusable="false">
        <line x1={0} x2={W} y1={y0.toFixed(1)} y2={y0.toFixed(1)} className="zero" />
        <text x={0} y={(y0 - 4).toFixed(1)} className="tm" fontSize={9}>0</text>
        {hasChg && <text x={0} y={twoRows ? H - 26 : H - 11} className="tm" fontSize={9}>yıllık</text>}
        {twoRows && <text x={0} y={H - 11} className="tm" fontSize={9}>çeyreklik</text>}
        {items.map((it, i) => {
          const cx = 8 + gutter + slot * i + slot / 2;
          const v = it.v;
          const els: React.ReactNode[] = [];
          let hl: [number, number, number, number] = [cx - 26, y0 - 22, 52, 18];
          let ay = y0 - 22;
          if (v === null) {
            els.push(<text key="n" x={cx.toFixed(1)} y={(y0 - 8).toFixed(1)} textAnchor="middle" className="tm" fontSize={10}>veri yok</text>);
          } else {
            let h = Math.abs(y0 - y(v));
            if (v !== 0) h = Math.max(h, 1.5);
            const up = v >= 0;
            const ry = up ? y0 - h : y0;
            els.push(<rect key="r" x={(cx - bw / 2).toFixed(1)} y={ry.toFixed(1)} width={bw.toFixed(1)} height={h.toFixed(1)} rx={3} className={signed ? (up ? "up" : "down") : cls} />);
            els.push(<text key="v" x={cx.toFixed(1)} y={(up ? ry - 5 : y0 + h + 13).toFixed(1)} textAnchor="middle" className="tv" fontSize={11}>{fmt(v)}</text>);
            hl = [cx - bw / 2 - 3, ry - 3, bw + 6, h + 6];
            ay = up ? ry - 16 : y0 - 2;
          }
          const rows = [`Değer: ${exact(it)}`, ...(it.sub && !it.chg ? [it.sub] : []), ...(it.lines ?? [])];
          points.push({
            x: cx, ay, hit: [8 + gutter + slot * i, 0, slot, H], title: it.label, rows, note: it.formula,
            aria: `${it.label}: ${rows.join("; ")}${it.formula ? `; ${it.formula}` : ""}`, hl: [["r", ...hl]],
          });
          return (
            <g key={i}>
              <title>{it.tip}</title>
              {els}
              <text x={cx.toFixed(1)} y={H - (twoRows ? 42 : hasSub ? 28 : 10)} textAnchor="middle" className="t" fontSize={11}>{it.label}</text>
              {it.sub && !it.chg && <text x={cx.toFixed(1)} y={H - 11} textAnchor="middle" className={it.subDir === 1 ? "up" : it.subDir === -1 ? "down" : "tm"} fontSize={10}>{it.sub}</text>}
              {it.chg && [it.chg.yoy, ...(twoRows ? [it.chg.qoq] : [])].map((c, k) => c && (
                <text key={k} x={cx.toFixed(1)} y={twoRows ? H - 26 + k * 15 : H - 11} textAnchor="middle" className={c.pct === null ? "tm" : c.dir >= 0 ? "up" : "down"} fontSize={9.5}>{changeRow(c, level)}</text>
              ))}
            </g>
          );
        })}
      </svg>
      <ChartOverlay W={W} H={H} caption={caption + (unitNote ? ` (${unitNote})` : "")} points={points} />
      </div>
      <SrTable
        caption={caption + (unitNote ? ` (${unitNote})` : "")}
        head={["Dönem", "Değer", ...(hasChg ? ["Yıllık değişim", ...(twoRows ? ["Çeyreklik değişim"] : [])] : hasSub ? ["Değişim"] : [])]}
        rows={items.map((it) => [it.label, it.v === null ? "veri yok" : fmt(it.v), ...(hasChg ? [changeCell(it.chg?.yoy ?? null), ...(twoRows ? [changeCell(it.chg?.qoq ?? null)] : [])] : hasSub ? [it.sub ?? "—"] : [])])}
      />
    </>
  );
}

