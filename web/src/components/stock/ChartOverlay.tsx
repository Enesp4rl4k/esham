"use client";

import { useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { bandTipRows } from "@/lib/stock-page";

/**
 * Grafiklerin etkileşim katmanı. Grafik SVG'si sunucuda çizilir (JS kapalıyken de tam okunur); bu katman yalnızca
 * önceden hesaplanmış nokta metinlerini alır ve üstüne saydam, odaklanabilir isabet alanları + ipucu çizer.
 * Hover (fare), dokunma, Tab / ok tuşları; Esc veya dışarı dokunma kapatır. İpucu aria-hidden: aynı metin aria-label'da.
 */
export type Hl = ["r", number, number, number, number] | ["c", number, number, number] | ["l", number, number, number];
export interface OvPoint {
  /** vurgu / ipucu çapa x ve y (viewBox) */
  x: number;
  ay: number;
  /** isabet alanı [x, y, w, h] (viewBox) */
  hit: [number, number, number, number];
  title: string;
  rows: string[];
  note?: string;
  aria: string;
  hl: Hl[];
}
/** Bant grafiği: en yakın noktaya yapışan tek alan; yalnızca sayılar (x, y, tarih, değer) ve medyan gelir. */
export interface ScanData {
  plot: [number, number, number, number];
  name: string;
  median: number;
  xs: number[];
  ys: number[];
  dates: string[];
  vals: number[];
  guide: [number, number];
}

const noopSub = () => () => {};
const useMounted = () => useSyncExternalStore(noopSub, () => true, () => false);

interface Info { x: number; ay: number; title: string; rows: string[]; note?: string; hl: Hl[]; aria: string }

export function ChartOverlay({ W, H, caption, points, scan }: { W: number; H: number; caption: string; points?: OvPoint[]; scan?: ScanData }) {
  const mounted = useMounted();
  const rootRef = useRef<HTMLDivElement>(null);
  const tipRef = useRef<HTMLDivElement>(null);
  const pinned = useRef(false);
  const [active, setActive] = useState<number | null>(null);
  const [rove, setRove] = useState(0);
  const count = scan ? scan.xs.length : points?.length ?? 0;

  const infoAt = useMemo(() => {
    return (i: number): Info | null => {
      if (scan) {
        if (i < 0 || i >= scan.xs.length) return null;
        const t = bandTipRows(scan.name, scan.dates[i], scan.vals[i], scan.median);
        return {
          x: scan.xs[i], ay: scan.ys[i], title: t.title, rows: t.rows, note: t.note,
          hl: [["l", scan.xs[i], scan.guide[0], scan.guide[1]], ["c", scan.xs[i], scan.ys[i], 7]],
          aria: `${t.title}: ${t.rows.join("; ")}`,
        };
      }
      const p = points?.[i];
      return p ? { x: p.x, ay: p.ay, title: p.title, rows: p.rows, note: p.note, hl: p.hl, aria: p.aria } : null;
    };
  }, [points, scan]);
  const info = active !== null ? infoAt(active) : null;

  const close = () => { pinned.current = false; setActive(null); };

  // Dışarı dokunma/tıklama ve Esc kapatır.
  useEffect(() => {
    if (active === null) return;
    const down = (e: PointerEvent) => {
      const host = rootRef.current?.parentElement;
      if (host && e.target instanceof Node && !host.contains(e.target)) { pinned.current = false; setActive(null); }
    };
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") { pinned.current = false; setActive(null); } };
    document.addEventListener("pointerdown", down);
    document.addEventListener("keydown", key);
    return () => { document.removeEventListener("pointerdown", down); document.removeEventListener("keydown", key); };
  }, [active]);

  // İpucu konumu: önce noktanın üstü, sığmazsa altı; yatayda grafik kutusunun içine sıkıştırılır (dar ekranda kenara yaslanır).
  useLayoutEffect(() => {
    const tip = tipRef.current, root = rootRef.current;
    if (!tip || !root || !info) return;
    const ww = root.clientWidth, wh = root.clientHeight, k = ww / W;
    const tr = tip.getBoundingClientRect(), tw = tr.width, th = tr.height;
    const ax = info.x * k, ay = info.ay * k;
    const left = Math.min(Math.max(ax - tw / 2, 0), Math.max(ww - tw - 0.5, 0));
    let top = ay - th - 10;
    if (top < 0) {
      top = ay + 14;
      if (top + th > wh) top = Math.max(0, Math.min(top, wh - th));
    }
    tip.style.left = `${left.toFixed(1)}px`;
    tip.style.top = `${top.toFixed(1)}px`;
  }, [info, W]);

  if (!mounted || !count) return <div ref={rootRef} className="ovr" />;

  const group = (e: React.SyntheticEvent<Element>) => e.currentTarget.parentElement as Element;
  const hits = (e: React.SyntheticEvent<Element>) => Array.from(group(e).querySelectorAll<SVGElement>(".hit"));

  const keyNav = (e: React.KeyboardEvent<SVGRectElement>, i: number) => {
    if (e.key === "Escape") { close(); return; }
    if (scan) {
      const cur = active ?? count - 1;
      const step = e.key === "ArrowLeft" || e.key === "ArrowDown" ? -1 : e.key === "ArrowRight" || e.key === "ArrowUp" ? 1 : e.key === "PageDown" ? -13 : e.key === "PageUp" ? 13 : 0;
      let nx: number | null = step ? Math.min(count - 1, Math.max(0, cur + step)) : null;
      if (e.key === "Home") nx = 0;
      if (e.key === "End") nx = count - 1;
      if (nx !== null) { e.preventDefault(); pinned.current = true; setActive(nx); }
      return;
    }
    const list = hits(e);
    let to = -1;
    if (e.key === "ArrowRight" || e.key === "ArrowDown") to = Math.min(list.length - 1, i + 1);
    else if (e.key === "ArrowLeft" || e.key === "ArrowUp") to = Math.max(0, i - 1);
    else if (e.key === "Home") to = 0;
    else if (e.key === "End") to = list.length - 1;
    else if (e.key === " " || e.key === "Enter") { e.preventDefault(); pinned.current = true; setActive(i); return; }
    if (to >= 0) { e.preventDefault(); list[to]?.focus(); }
  };
  const blur = (e: React.FocusEvent<SVGRectElement>) => {
    const next = e.relatedTarget as Node | null;
    if (!next || !e.currentTarget.parentElement?.contains(next)) close();
  };
  const nearest = (e: React.PointerEvent<SVGRectElement>) => {
    if (!scan) return 0;
    const svg = e.currentTarget.ownerSVGElement as SVGSVGElement;
    const r = svg.getBoundingClientRect();
    const vx = ((e.clientX - r.left) / r.width) * W;
    let lo = 0, hi = scan.xs.length - 1;
    while (hi - lo > 1) { const mid = (lo + hi) >> 1; if (scan.xs[mid] < vx) lo = mid; else hi = mid; }
    return Math.abs(scan.xs[lo] - vx) <= Math.abs(scan.xs[hi] - vx) ? lo : hi;
  };

  const lastIdx = count - 1;
  return (
    <div ref={rootRef} className="ovr">
      <svg viewBox={`0 0 ${W} ${H}`} className="ov" role="group" aria-label={`${caption} — etkileşimli; ${scan ? "sol/sağ ok tuşlarıyla tarih seçin" : "ok tuşlarıyla dönem seçin"}, Esc kapatır`}
        onPointerLeave={(e) => { if (e.pointerType === "mouse" && !pinned.current) setActive(null); }}>
        {info?.hl.map((h, k) =>
          h[0] === "r" ? <rect key={k} x={h[1]} y={h[2]} width={h[3]} height={h[4]} rx={4} className="hlr" />
            : h[0] === "c" ? <circle key={k} cx={h[1]} cy={h[2]} r={h[3]} className="hlc" />
              : <line key={k} x1={h[1]} x2={h[1]} y1={h[2]} y2={h[3]} className="hll" />)}
        {scan ? (
          <rect className="hit" x={scan.plot[0]} y={scan.plot[1]} width={scan.plot[2]} height={scan.plot[3]} role="slider" tabIndex={0}
            aria-label={caption} aria-orientation="horizontal" aria-valuemin={0} aria-valuemax={lastIdx} aria-valuenow={active ?? lastIdx}
            aria-valuetext={infoAt(active ?? lastIdx)?.aria}
            onPointerMove={(e) => { if (e.pointerType === "mouse") setActive(nearest(e)); else if (pinned.current) setActive(nearest(e)); }}
            onPointerDown={(e) => { if (e.pointerType !== "mouse") { pinned.current = true; setActive(nearest(e)); } }}
            onClick={(e) => { pinned.current = true; setActive(nearest(e as unknown as React.PointerEvent<SVGRectElement>)); }}
            onFocus={() => { pinned.current = true; setActive((a) => a ?? lastIdx); }}
            onBlur={() => close()}
            onKeyDown={(e) => keyNav(e, 0)} />
        ) : (
          points?.map((p, i) => (
            <rect key={i} className="hit" x={p.hit[0]} y={p.hit[1]} width={p.hit[2]} height={p.hit[3]} role="button" tabIndex={i === rove ? 0 : -1} aria-label={p.aria}
              onPointerEnter={(e) => { if (e.pointerType === "mouse") setActive(i); }}
              onClick={() => { pinned.current = true; setRove(i); setActive(i); }}
              onFocus={() => { pinned.current = true; setRove(i); setActive(i); }}
              onBlur={blur}
              onKeyDown={(e) => keyNav(e, i)} />
          ))
        )}
      </svg>
      {info && (
        <div ref={tipRef} className="tt" aria-hidden="true">
          <b>{info.title}</b>
          {info.rows.map((r, i) => <div key={i} className={r.startsWith(" ") ? "ind" : undefined}>{r.trim()}</div>)}
          {info.note && <i>{info.note}</i>}
        </div>
      )}
    </div>
  );
}
