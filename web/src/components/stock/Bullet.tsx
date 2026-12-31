import { num, ratio, type MultipleRow } from "@/lib/stock-page";
import { Tag } from "./ui";

const W = 360;

/** Çarpan satırı: şirket değeri çubuk, sektör medyanı dikey çizgi (▾). Medyan yoksa yalnızca şirket değeri. */
export function MultipleBullet({ row, sector }: { row: MultipleRow; sector: string }) {
  const v = row.value;
  const head = (
    <div className="mrow-h">
      <span className="mn">{row.name}{row.annual && <> <small>{row.annual}</small></>}</span>
      <span className="mv">{v !== null ? ratio(v) : "veri yok"}</span>
    </div>
  );
  if (v === null) return <div className="mrow">{head}<p className="mt-note">Bu çarpan için şirket verisi yok ({row.formula} hesaplanamadı).</p></div>;
  if (row.status === "negative") return <div className="mrow">{head}<p className="mt-note">Negatif değer; çubuk çizilmedi.{row.unusual && ` ${row.unusual}`}</p></div>;
  const xv = row.barFrac * W;
  const xm = row.medFrac !== null ? row.medFrac * W : null;
  // n, medyanın dayandığı şirket sayısıdır; şirketin kendisi medyana girmiyorsa "şirket dahil" yazılmaz
  let nText = "";
  if (row.n !== null) nText = row.selfIn ? ` (n = ${row.n}, şirket dahil)` : ` (n = ${row.n})`;
  return (
    <div className="mrow">
      {head}
      <svg viewBox={`0 0 ${W} 30`} className="chart bullet" aria-hidden="true" focusable="false">
        <rect x={0} y={6} width={W} height={18} rx={4} className="track" />
        <rect x={0} y={6} width={Math.max(xv, 2).toFixed(1)} height={18} rx={4} className="c1"><title>{`${row.name} şirket: ${ratio(v)}`}</title></rect>
        {xm !== null && (
          <>
            <line x1={xm.toFixed(1)} x2={xm.toFixed(1)} y1={1} y2={29} className="med"><title>{`Sektör medyanı (${sector}): ${ratio(row.median)}`}</title></line>
            <polygon points={`${(xm - 4).toFixed(1)},0 ${(xm + 4).toFixed(1)},0 ${xm.toFixed(1)},6`} className="medf" />
          </>
        )}
      </svg>
      {row.hasMedian ? (
        <p className="mt-note">
          <span className="key c1k" />şirket {ratio(v)} &nbsp; <span className="key mk" />sektör medyanı {ratio(row.median)}{nText}
          <br />
          <span title="hesaplanan: (şirket ÷ medyan − 1) × 100">{row.statement}</span> <Tag>hesaplanan</Tag>
        </p>
      ) : (
        <p className="mt-note"><span className="key c1k" />şirket {ratio(v)}{row.unusual !== null ? <><br />{row.unusual}</> : row.annual === null && <> · <i>sektör medyanı yok</i></>}</p>
      )}
    </div>
  );
}

/** Gün cinsinden tek çubuk (DSO/DIO/DPO). */
export function DayBar({ code, name, days, cls, formula, frac }: { code: string; name: string; days: number | null; cls: string; formula: string; frac: number }) {
  if (days === null) {
    return (
      <div className="mrow">
        <div className="mrow-h"><span className="mn">{code} <small>{name}</small></span><span className="mv">veri yok</span></div>
        <p className="mt-note">{formula} için gerekli kalem yok.</p>
      </div>
    );
  }
  return (
    <div className="mrow" title={formula}>
      <div className="mrow-h"><span className="mn">{code} <small>{name}</small></span><span className="mv">{num(days, 0)} gün</span></div>
      <svg viewBox="0 0 360 20" className="chart bullet" aria-hidden="true" focusable="false">
        <rect x={0} y={2} width={360} height={16} rx={4} className="track" />
        <rect x={0} y={2} width={Math.max(frac * 360, 2).toFixed(1)} height={16} rx={4} className={cls} />
      </svg>
    </div>
  );
}
