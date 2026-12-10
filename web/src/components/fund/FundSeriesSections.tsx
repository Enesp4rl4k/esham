import type { ReactNode } from "react";
import { BarChart } from "@/components/stock/BarChart";
import { LineChart } from "@/components/stock/LineChart";
import { Figure, Note, StockCard } from "@/components/stock/ui";
import type { BarItem } from "@/lib/stock-page";
import {
  aumView, fmtAmount, fmtExactTl, fmtPctSigned, flowItems, investorView, longDate, unitFor, MIN_INVESTOR_POINTS, type FundSeries,
} from "@/lib/fund-series";
import { fmtInt } from "@/lib/funds";

const W = 560;

/** Dar ekranda grafik okunur kalsın diye yatay kayar; geniş ekranda en çok 760 px. */
const Scroll = ({ children }: { children: ReactNode }) => (
  <div className="overflow-x-auto" tabIndex={0} role="group" aria-label="Grafik (yatay kaydırılabilir)">
    <div className="min-w-[640px] max-w-[760px]">{children}</div>
  </div>
);

const tone = (p: number | null) => (p === null ? "text-zinc-400" : p >= 0 ? "text-emerald-400" : "text-red-400");

export function FundAumSection({ series }: Readonly<{ series: FundSeries | null }>) {
  const v = series ? aumView(series) : null;
  if (!v || !v.current) return null;
  const u = v.unit;
  const scaled = v.vals.map((x) => (x === null ? null : x / u.div));
  const f = (x: number) => `${new Intl.NumberFormat("tr-TR", { maximumFractionDigits: 1 }).format(x)} ${u.label}`;
  const exact = (x: number) => fmtExactTl(x * u.div);
  return (
    <div className="sp mb-8">
      <StockCard id="fon-buyuklugu" title="Fon büyüklüğü" sub="Son 12 ay, ay sonu değerleri ve son veri günü">
        <div className="flex flex-wrap items-baseline gap-x-6 gap-y-2 mb-3">
          <div>
            <p className="text-xs text-zinc-400">Güncel ({longDate(v.current.date)})</p>
            <p className="font-mono text-2xl font-semibold text-white tabular-nums">{fmtAmount(v.current.value, u)}</p>
          </div>
          {v.moves.map((m) => (
            <div key={m.label}>
              <p className="text-xs text-zinc-400">{m.label}{m.basis ? ` · ${m.basis}` : ""}</p>
              <p className={`font-mono text-lg font-semibold tabular-nums ${tone(m.pct)}`}>{m.pct === null ? "—" : fmtPctSigned(m.pct)}</p>
              {m.pct === null && m.why && <p className="text-[11px] text-zinc-500">{m.why}</p>}
            </div>
          ))}
        </div>
        <Figure caption={`Portföy büyüklüğü (${u.label})`}>
          <Scroll>
            <LineChart
              series={[{ name: "Portföy büyüklüğü", vals: scaled, cls: "c1", shape: 0 }]}
              labels={v.labels}
              caption="Aylık portföy büyüklüğü"
              W={W}
              fmt={f}
              exactFmt={exact}
              rowsAt={(i) => {
                const p = v.step[i];
                return [p === null ? "Önceki noktaya göre: — (önceki değer yok)" : `Önceki noktaya göre: ${fmtPctSigned(p)}`];
              }}
            />
          </Scroll>
        </Figure>
        <Note>Kaynak: TEFAS portföy büyüklüğü; ay sonu (ya da önceki son iş günü) değerleri, son nokta en yeni veri günüdür. Değişimler seride saklı en yakın tarihle hesaplanır, karşılaştırma tarihi yukarıda yazar.</Note>
      </StockCard>
    </div>
  );
}

export function FundFlowSection({ series }: Readonly<{ series: FundSeries | null }>) {
  const items = series ? flowItems(series) : [];
  if (!items.length) return null;
  const u = unitFor(items.map((i) => i.v));
  const bars: BarItem[] = items.map((i) => ({
    label: i.label,
    v: i.v,
    tip: i.v === null ? `${i.label}: veri yok (fiyat bilinmiyor)` : `${i.label}: ${fmtExactTl(i.v, true)}`,
    valueText: i.v === null ? undefined : fmtExactTl(i.v, true),
    formula: "Pay sayısındaki değişim × ay sonu fiyat (tahmin)",
    lines: [
      ...(i.sharesFrom !== null && i.sharesTo !== null ? [`Pay adedi: ${fmtInt(i.sharesFrom)} → ${fmtInt(i.sharesTo)}`] : ["Pay adedi: veri yok"]),
      ...(i.partial ? [`Ay içi: ${longDate(i.date)} tarihine kadar`] : []),
    ],
  }));
  return (
    <div className="sp mb-8">
      <StockCard id="para-akisi" title="Tahmini net para girişi / çıkışı" sub="Aylık; yeşil ▲ giriş, kırmızı ▼ çıkış">
        <Figure caption={`Aylık tahmini net akış (${u.label})`} tag="hesaplanan">
          <Scroll>
            <BarChart items={bars} caption="Tahmini aylık net para girişi / çıkışı" W={640} H={230} signed fmt={(x) => fmtAmount(x, u, true).replace(" ₺", "")} />
          </Scroll>
        </Figure>
        <Note>Pay sayısındaki değişim × ay sonu fiyat; TEFAS verisinden hesaplanan tahmindir. Fiyatı bilinmeyen ay &quot;veri yok&quot; görünür, tamamlanmamış son ay (varsa) tarihiyle etiketlenir. Fon içi işlemleri ve fiyat farklarını yansıtmaz; kesin tutar değildir.</Note>
      </StockCard>
    </div>
  );
}

export function FundInvestorsSection({ series, current }: Readonly<{ series: FundSeries | null; current: number | null }>) {
  const v = investorView(series, current);
  if (!v.current) return null;
  const f = (x: number) => fmtInt(x);
  return (
    <div className="sp mb-8">
      <StockCard id="yatirimci" title="Yatırımcı sayısı">
        <div className="mb-3">
          <p className="text-xs text-zinc-400">Güncel{v.current.date ? ` (${longDate(v.current.date)})` : ""}</p>
          <p className="font-mono text-2xl font-semibold text-white tabular-nums">{fmtInt(v.current.n)}</p>
        </div>
        {v.chart ? (
          <Figure caption="Yatırımcı sayısı geçmişi">
            <Scroll>
              <LineChart
                series={[{ name: "Yatırımcı sayısı", vals: v.chart.vals, cls: "c2", shape: 1 }]}
                labels={v.chart.labels}
                caption="Yatırımcı sayısı geçmişi"
                W={W}
                fmt={f}
                exactFmt={f}
              />
            </Scroll>
          </Figure>
        ) : (
          <p className="empty"><b>Geçmiş veri birikiyor</b> — grafik, en az {MIN_INVESTOR_POINTS} ölçüm toplandığında görünür ({v.points} ölçüm var).</p>
        )}
        <Note>Kaynak: TEFAS fon bilgisi. Geçmiş yalnızca Esham&apos;ın kaydettiği günlerden oluşur; geriye dönük veri yoktur.</Note>
      </StockCard>
    </div>
  );
}
