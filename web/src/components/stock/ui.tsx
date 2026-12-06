import type { ReactNode } from "react";

/** Kart çerçevesi. span: büyük ekranda kaç sütun kaplar (küçük ekranda 1 sütuna iner). */
export function StockCard({ id, title, sub, span = 1, children }: { id?: string; title: string; sub?: string; span?: 1 | 2 | 3; children: ReactNode }) {
  return (
    <section id={id} className={`card${span > 1 ? ` span${span}` : ""}`} aria-labelledby={id ? `${id}-b` : undefined}>
      <h2 id={id ? `${id}-b` : undefined}>{title}</h2>
      {sub && <p className="sub">{sub}</p>}
      {children}
    </section>
  );
}

/** "veri yok" durumu: boş grafik yerine nedenini söyleyen tek satır. */
export function Empty({ reason }: { reason: string }) {
  return (
    <p className="empty">
      <b>veri yok</b> — {reason}
    </p>
  );
}

export const Note = ({ children }: { children: ReactNode }) => <p className="note">{children}</p>;
export const Tag = ({ children }: { children: ReactNode }) => <span className="tag">{children}</span>;

export function Figure({ caption, tag, children }: { caption: string; tag?: string; children: ReactNode }) {
  return (
    <figure>
      <figcaption>
        {caption}
        {tag && <Tag>{tag}</Tag>}
      </figcaption>
      {children}
    </figure>
  );
}

export const Inner = ({ children }: { children: ReactNode }) => <div className="inner">{children}</div>;

/** Başlık/özet istatistiği: etiket + değer. */
export function Stat({ label, value, tip, inline, tag }: { label: string; value: string; tip?: string; inline?: boolean; tag?: string }) {
  return (
    <div className={`stat${inline ? " inl" : ""}`} title={tip}>
      <span>
        {label}
        {tag && <Tag>{tag}</Tag>}
      </span>
      <b>{value}</b>
    </div>
  );
}

/** Küçük değer kutusu (DuPont, nakit kalitesi oranları). */
export function Chip({ label, value, tip, na, result }: { label: string; value: string; tip?: string; na?: boolean; result?: boolean }) {
  return (
    <div className={`chip${na ? " na" : ""}${result ? " res" : ""}`} title={tip}>
      <span>{label}</span>
      <b>{value}</b>
    </div>
  );
}
export const ChipOp = ({ children }: { children: ReactNode }) => <i aria-hidden="true">{children}</i>;

export function Tile({ k, v, cap, tip }: { k: string; v: string; cap: string; tip?: string }) {
  return (
    <div className="tile" title={tip}>
      <span className="tk">{k}</span>
      <b className="tvv">{v}</b>
      <span className="tc">{cap}</span>
    </div>
  );
}

/** Ekran okuyucu için grafiğin metin karşılığı (görsel olarak gizli tablo). */
export function SrTable({ caption, head, rows }: { caption: string; head: string[]; rows: string[][] }) {
  return (
    <div className="sr-only">
    <table>
      <caption>{caption}</caption>
      <thead>
        <tr>{head.map((h, i) => <th key={i} scope="col">{h}</th>)}</tr>
      </thead>
      <tbody>
        {rows.map((r, i) => (
          <tr key={i}>
            {r.map((c, j) => (j === 0 ? <th key={j} scope="row">{c}</th> : <td key={j}>{c}</td>))}
          </tr>
        ))}
      </tbody>
    </table>
    </div>
  );
}
