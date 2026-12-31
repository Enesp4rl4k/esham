import type { BuybackItem, DividendItem } from "@/lib/kap-events";
import { footerSourceText, sourceName, stockSources } from "@/lib/source-labels";
import {
  annualSection, capitalReturns, cashQuality, checklist, currencyLabel, debt, financeNoun, isBank, dividends, dmy, hasValues, historicalBand,
  latestBuybackPrograms, margins, money, monYear, multiples, num, pct, quarterlySection, ratio, seriesHas, unusualText, withTag, workingCapital, yields,
  type BuybackDoc, type DividendDoc, type Price, type StockData,
} from "@/lib/stock-page";
import { priceDateText } from "@/lib/data-date";
import { BandChart } from "./BandChart";
import { BarChart } from "./BarChart";
import { DayBar, MultipleBullet } from "./Bullet";
import { ChecklistView } from "./Checklist";
import { LineChart } from "./LineChart";
import { Chip, ChipOp, Empty, Figure, Inner, Note, Stat, StockCard, Tag, Tile } from "./ui";

const pct2 = (v: number) => pct(v, 2) ?? "";
const times = (v: number) => `${ratio(v)}×`;

function QuarterlyCard({ d }: { d: StockData }) {
  const q = quarterlySection(d);
  const cur = currencyLabel(d);
  const revName = d.financial ? "Hasılat" : "Satışlar";
  const note =
    "mr = milyar, mn = milyon " + cur + ". Alt satırlar: yıllık = aynı çeyreğin bir önceki yıla göre değişimi (veri dosyasındaki growth_pct; yoksa serideki değerlerden hesaplanır), çeyreklik = bir önceki çeyreğe göre (serideki değerlerden hesaplanır). Karşılaştırma dönemi seride yoksa, önceki dönem ≤ 0 ise ya da kâr/zarar işaret değiştiyse yüzde gösterilmez (—; işaret değişimi imleç/dokunma ipucunda sözcükle yazılır). " +
    (d.financial ? "" : "FAVÖK = çeyreklik FAVÖK marjı × çeyreklik satışlar (hesaplanan); veride doğrudan çeyreklik FAVÖK tutarı yok.");
  return (
    <StockCard id="ceyreklik" title={"Çeyreklik " + (d.financial ? "hasılat / net kâr" : "satışlar / FAVÖK / net kâr")} sub="Son 6 çeyrek, tek çeyreklik tutarlar (kümülatif değil)" span={3}>
      <Inner>
        <Figure caption={`${revName} (${cur})`}>
          {hasValues(q.revenue) ? <BarChart items={q.revenue} caption={`Çeyreklik ${revName.toLowerCase()}`} unitNote={cur} /> : <Empty reason="çeyreklik değer yok" />}
        </Figure>
        {q.ebitda && (
          <Figure caption={`FAVÖK (${cur})`} tag={hasValues(q.ebitda) ? "hesaplanan" : undefined}>
            {hasValues(q.ebitda) ? <BarChart items={q.ebitda} cls="c3" caption="Çeyreklik FAVÖK (hesaplanan)" unitNote={cur} /> : <Empty reason="çeyreklik FAVÖK marjı yok; FAVÖK çeyreklik değer olarak veride bulunmuyor" />}
          </Figure>
        )}
        <Figure caption={`Net kâr (${cur})`}>
          {hasValues(q.netIncome) ? <BarChart items={q.netIncome} cls="c2" caption="Çeyreklik net kâr" unitNote={cur} /> : <Empty reason="çeyreklik değer yok" />}
        </Figure>
      </Inner>
      <Note>{note}</Note>
    </StockCard>
  );
}

function AnnualCard({ d }: { d: StockData }) {
  const a = annualSection(d);
  const cur = currencyLabel(d);
  const revName = d.financial ? "Hasılat" : "Satışlar";
  return (
    <StockCard id="yillik" title={"Yıllık " + (d.financial ? "hasılat" : "gelir") + " ve net kâr"} sub="Son 5 mali yıl">
      <div className="stack">
        <Figure caption={`Yıllık ${revName.toLowerCase()} (${cur})`}>
          {hasValues(a.revenue) ? <BarChart items={a.revenue} caption={`Yıllık ${revName.toLowerCase()}`} unitNote={cur} /> : <Empty reason="yok" />}
        </Figure>
        <Figure caption={`Yıllık net kâr (${cur})`}>
          {hasValues(a.netIncome) ? <BarChart items={a.netIncome} cls="c2" caption="Yıllık net kâr" unitNote={cur} /> : <Empty reason="yok" />}
        </Figure>
      </div>
      <Note>
        Alt satır (yıllık): bir önceki yıla göre değişim; önceki yıl ≤ 0 ya da kâr/zarar işaret değiştirdiyse yüzde yerine — (ipucunda sözcükle). Veri olmayan yıl boş bırakıldı, tahmin edilmedi.
        {a.cagr !== null && ` 3 yıllık hasılat bileşik büyüme (CAGR): ${pct(a.cagr)} (veride hazır).`}
        {` Kaynak (yıllık tablolar): ${sourceName(stockSources(d).annual)}.`}
      </Note>
    </StockCard>
  );
}

function ValuationCard({ d, median, sectorN, selfInMedian }: { d: StockData; median: Record<string, number> | null | undefined; sectorN?: Record<string, number> | null; selfInMedian?: boolean }) {
  const rows = multiples(d, median, sectorN, selfInMedian ?? true);
  return (
    <StockCard id="carpanlar" title="Değerleme çarpanları ve sektör medyanı">
      {rows.map((r) => <MultipleBullet key={r.key} row={r} sector={d.sector} />)}
      <Note>
        Sektör: {d.sector}. Medyan: universe.json sektör medyanları (medyana şirketin kendisi de dahildir; n = medyanın dayandığı şirket sayısı). Çubuk = şirket, dikey çizgi ▾ = sektör medyanı. Bir çarpanın medyanı kaynakta yoksa yalnızca şirket değeri gösterilir. Yüksek/düşük değer bir yargı taşımaz.
      </Note>
    </StockCard>
  );
}

function YieldCard({ d }: { d: StockData }) {
  const y = yields(d);
  return (
    <StockCard id="getiri" title="Getiri karşılaştırması">
      {hasValues(y.items) ? <BarChart items={y.items} fmt={pct2} H={204} caption="Getiri karşılaştırması" /> : <Empty reason="verim verisi yok" />}
      <Note>{y.note}</Note>
      <p className="placeholder">mevduat/tahvil karşılaştırması: kaynak bağlanınca</p>
    </StockCard>
  );
}

function BandCard({ d, prices }: { d: StockData; prices: Price[] | null }) {
  const b = historicalBand(d, prices);
  return (
    <StockCard id="bant" title="Çarpanın kendi geçmişi" sub="PD/DD ve F/K — haftalık fiyat ile o tarihte açık olan yıllık tablolar" span={2}>
      {b.status === "veri yok" ? (
        <Empty reason={b.reason} />
      ) : (
        <>
          <Inner>
            {b.series.map((s) => (
              <Figure key={s.name} caption={`${s.name} (son ${num(s.stats.years, 1, 1)} yıl, ${s.stats.weeks} hafta)`} tag="hesaplanan">
                <BandChart s={s} />
                <p className="mt-note"><span title={s.formula}>{s.sentence}</span></p>
                {s.ttmLabel && <p className="mt-note">{s.ttmLabel}</p>}
                <p className="mt-note"><i>{s.formula}</i></p>
              </Figure>
            ))}
            {b.hidden.map((h) => (
              <Figure key={h.name} caption={`${h.name} (son yıllık tabloya göre)`}>
                <Empty reason={h.reason} />
              </Figure>
            ))}
          </Inner>
          <Note>{b.note}</Note>
        </>
      )}
    </StockCard>
  );
}

function MarginCard({ d }: { d: StockData }) {
  const m = margins(d);
  const part = (title: string, series: typeof m.yearSeries, labels: string[], period: "year" | "quarter") => {
    const have = series.filter(seriesHas);
    if (!have.length) return <Figure caption={title}><Empty reason="marj verisi yok" /></Figure>;
    return (
      <figure>
        <figcaption>{title}</figcaption>
        <LineChart series={have} labels={labels} caption={title} labelPoints={have.length === 1} legend table period={period} />
      </figure>
    );
  };
  const gone = m.missing;
  const ex = d.financial ? ` ${isBank(d) ? "Banka" : "Finansal şirket"}: brüt ve FAVÖK marjı uygulanmaz; yalnızca net marj.` : gone.length ? ` Veri bulunmadığı için çizilmeyen seri: ${gone.join(", ")} (kopukluk interpolasyonla doldurulmadı).` : "";
  return (
    <StockCard id="karlilik" title="Kârlılık trendi" span={2}>
      <Inner>
        {part("Yıllık (5 yıl)", m.yearSeries, m.yearLabels, "year")}
        {part("Çeyreklik (6 çeyrek, tek çeyrek marjı)", m.quarterSeries, m.quarterLabels, "quarter")}
      </Inner>
      <Note>Marjlar yüzde (%). Çizgi/işaret şekilleri farklıdır (● ■ ▲), renge bağımlı okuma gerekmez. Boş dönemde çizgi kırılır.{ex}</Note>
    </StockCard>
  );
}

function CapitalCard({ d }: { d: StockData }) {
  const c = capitalReturns(d);
  const roe = d.ratios.roe ?? null;
  return (
    <StockCard id="sermaye" title="Sermaye getirisi" span={3}>
      <Inner>
        <Figure caption={withTag("Şimdi", c.tag)}>
          {hasValues(c.bars) ? <BarChart items={c.bars} fmt={pct2} H={190} caption={withTag("Sermaye getirisi", c.tag)} /> : <Empty reason="yok" />}
        </Figure>
        {c.roeRoaSeries.length ? (
          <figure>
            <figcaption>Yıllık ROE / ROA</figcaption>
            <LineChart series={c.roeRoaSeries} labels={c.yearLabels} caption="Yıllık ROE ve ROA" legend period="year" />
          </figure>
        ) : <Empty reason="yıllık ROE/ROA yok" />}
      </Inner>
      <div className="dupont">
        <h3>DuPont ayrıştırması {c.dupont && <Tag>hesaplanan</Tag>}</h3>
        {c.dupont ? (
          <>
            <div className="chips">
              <Chip label="Net marj" value={pct(c.dupont.netMargin, 2) as string} tip={withTag("hesaplanan: net kâr ÷ hasılat", c.dupontTag)} />
              <ChipOp>×</ChipOp>
              <Chip label="Aktif devir hızı" value={ratio(c.dupont.assetTurnover) as string} tip={withTag("hesaplanan: hasılat ÷ toplam aktif", c.dupontTag)} />
              <ChipOp>×</ChipOp>
              <Chip label="Kaldıraç" value={`${ratio(c.dupont.leverage)}×`} tip="hesaplanan: toplam aktif ÷ özkaynak" />
              <ChipOp>=</ChipOp>
              <Chip label="ROE" value={pct(c.dupont.roe, 2) as string} tip="hesaplanan: net kâr ÷ dönem sonu özkaynak" result />
            </div>
            {unusualText(d, "net_margin") && <p className="mt-note">Net marj: {unusualText(d, "net_margin")}</p>}
            <Note>Net marj × aktif devir hızı × kaldıraç = {withTag("net kâr ÷ dönem sonu özkaynak", c.dupontTag)}. Veride gösterilen ROE ({pct(roe, 2) ?? "yok"}) ile aynı formül; hasılat ve aktif {c.dupontTag ? `${c.dupontTag} / ` : ""}dönem sonu değerleridir.</Note>
          </>
        ) : <Empty reason={c.dupontReason ?? "net kâr, hasılat, aktif veya özkaynak eksik"} />}
      </div>
    </StockCard>
  );
}

function DebtCard({ d }: { d: StockData }) {
  const x = debt(d);
  if (x.bank) {
    const s = x.leverageSeries;
    return (
      <StockCard id="borc" title={`Sermaye yapısı (${financeNoun(d)})`}>
        <div className="tiles">{x.tiles.map((t) => <Tile key={t.k} {...t} />)}</div>
        <Figure caption="Çeyreklik yükümlülük / aktif (kaynakta “leverage”)">
          {s.some(seriesHas) ? <LineChart series={s} labels={x.quarterLabels} caption="Çeyreklik yükümlülük / aktif" labelPoints period="quarter" /> : <Empty reason="çeyreklik kaldıraç yok" />}
        </Figure>
        <Note>{isBank(d) ? "Banka" : "Finansal şirket"} için net borç/FAVÖK, faiz karşılama ve cari oran uygulanmaz.</Note>
      </StockCard>
    );
  }
  return (
    <StockCard id="borc" title="Borçluluk">
      <div className="tiles">{x.tiles.map((t) => <Tile key={t.k} {...t} />)}</div>
      <Figure caption="Net borç / FAVÖK">
        {hasValues(x.netDebtBars) ? <BarChart items={x.netDebtBars} cls="c3" fmt={times} H={190} caption="Net borç / FAVÖK" /> : <Empty reason="FAVÖK veya net borç verisi yok; oran hesaplanamadı" />}
        {x.netDebtUnusual && <p className="mt-note">{x.netDebtUnusual}</p>}
      </Figure>
      <Note>Negatif net borç / FAVÖK = net nakit pozisyonu (nakit, borçtan fazla).</Note>
    </StockCard>
  );
}

function CashCard({ d }: { d: StockData }) {
  const cur = currencyLabel(d);
  if (d.isHolding) {
    return (
      <StockCard id="nakit" title="Nakit kalitesi" span={2}>
        <p className="mt-note">Holdingler için gösterilmez: konsolide nakit akışı finansal iştirakleri de içerir; işletme nakit akışı ve serbest nakit akışı şirketin kendi faaliyetini yansıtmaz.</p>
      </StockCard>
    );
  }
  const c = cashQuality(d);
  return (
    <StockCard id="nakit" title="Nakit kalitesi" span={2}>
      <Inner>
        <Figure caption={`Net kâr (${cur})`}>{hasValues(c.netIncome) ? <BarChart items={c.netIncome} cls="c2" H={180} caption="Net kâr" unitNote={cur} /> : <Empty reason="yok" />}</Figure>
        <Figure caption={`İşletme nakit akışı (${cur})`}>{hasValues(c.cfo) ? <BarChart items={c.cfo} H={180} caption="İşletme nakit akışı" unitNote={cur} /> : <Empty reason="yok" />}</Figure>
        <Figure caption={`Serbest nakit akışı (${cur})`} tag="hesaplanan">{hasValues(c.fcf) ? <BarChart items={c.fcf} cls="c3" H={180} caption="Serbest nakit akışı (hesaplanan)" unitNote={cur} /> : <Empty reason="yok" />}</Figure>
      </Inner>
      <div className="dupont">
        <h3>İşletme nakit akışı / net kâr <Tag>hesaplanan</Tag></h3>
        <div className="chips">
          {c.chips.map((p) => p.value !== null
            ? <Chip key={p.label} label={p.label} value={p.value} tip="hesaplanan: işletme nakit akışı ÷ net kâr" />
            : <Chip key={p.label} label={p.label} value="veri yok" tip="net kâr ≤ 0 veya veri yok" na />)}
        </div>
      </div>
      <Note>Serbest nakit akışı (SNA) yıllık: işletme nakit akışı − |yatırım harcaması| (yatırım harcamasının işareti kaynağa göre değişir, mutlak değer alınır){c.labels.includes("TTM") && "; TTM: ratios.fcf"}. Net kâr ≤ 0 iken oran anlamsız olduğundan gösterilmez. 1,0×’ın üzeri: nakit akışı net kârdan büyük.</Note>
    </StockCard>
  );
}

function WorkingCapitalCard({ d }: { d: StockData }) {
  const w = workingCapital(d);
  return (
    <StockCard id="isletme" title="İşletme sermayesi">
      {w.rows.map((r) => <DayBar key={r.code} code={r.code} name={r.name} days={r.days} cls={r.cls} formula={r.formula} frac={r.frac} />)}
      {w.cycle !== null ? (
        <div className="mrow cc"><div className="mrow-h"><span className="mn">{w.cycleTag ? `Nakit döngüsü · ${w.cycleTag}` : "Nakit döngüsü"} <Tag>DSO + DIO − DPO</Tag></span><span className="mv">{num(w.cycle, 0)} gün</span></div></div>
      ) : (
        <div className="mrow cc"><div className="mrow-h"><span className="mn">Nakit döngüsü</span><span className="mv">veri yok</span></div><p className="mt-note">DSO, DIO ve DPO’nun üçü birden gerekli.</p></div>
      )}
      <Note>Gün cinsinden{w.tag ? `, ${w.tag}` : ""}. Kısa çubuk iyi/kötü anlamına gelmez; sektöre göre değişir.</Note>
    </StockCard>
  );
}

const installmentLabel = (i: DividendItem["installments"][number]) =>
  `Hisse başına brüt ${num(i.grossPerShare, 4)} TL · net ${num(i.netPerShare, 4)} TL · ilk işlem günü (ex) ${dmy(i.exDate)} · ödeme ${dmy(i.paymentDate)}`;

function DividendCard({ d, dividendsDoc, buybacksDoc }: { d: StockData; dividendsDoc: DividendDoc | null; buybacksDoc: BuybackDoc | null }) {
  const cur = currencyLabel(d);
  const dv = dividends(d, dividendsDoc);
  const bb = latestBuybackPrograms(buybacksDoc, d.ticker);
  return (
    <StockCard id="temettu" title="Temettü ve geri alım">
      {!dv.hasKap ? (
        <p className="empty"><b>veri yok</b> — KAP temettü bildirimi verisi bu hisse için henüz yok</p>
      ) : dv.bars ? (
        <Figure caption={`Yıllık ödenen temettü (${cur})`}><BarChart items={dv.bars} cls="c3" H={180} caption="Yıllık ödenen temettü" unitNote={cur} /></Figure>
      ) : (
        <Empty reason="yıllık temettü ödemesi verisi yok" />
      )}
      {dv.payoutRatio !== null
        ? <Stat inline label={withTag("Dağıtım oranı", dv.payoutTag)} tag="hesaplanan" value={pct(dv.payoutRatio, 1) as string} tip={withTag("hesaplanan: |temettü ödemesi| ÷ net kâr", dv.payoutTag)} />
        : <Stat inline label={withTag("Dağıtım oranı", dv.payoutTag)} value="veri yok" />}
      {dv.payoutRatio !== null && dv.payoutUnusual && <p className="mt-note">{dv.payoutUnusual}</p>}
      {dv.hasKap && (
        <div className="kap">
          <h3>KAP temettü bildirimi</h3>
          {dv.latest ? (
            <p>
              Durum: {dv.latest.status} · karar {dmy(dv.latest.decisionDate)} · genel kurul {dmy(dv.latest.agmDate)}
              {dv.latest.installments.map((i, k) => <span key={k}><br />{dv.latest!.installments.length > 1 ? `${i.label}: ` : ""}{installmentLabel(i)}</span>)}
              <br /><span className="mt-note"><a href={dv.latest.sourceUrl} target="_blank" rel="noopener noreferrer">Bildirim no {dv.latest.disclosureIndex}</a></span>
            </p>
          ) : dv.noDividend ? (
            <p>En yeni bildirimde nakit kâr payı dağıtılmayacağı belirtiliyor. <span className="mt-note"><a href={dv.noDividend.sourceUrl} target="_blank" rel="noopener noreferrer">Bildirim no {dv.noDividend.disclosureIndex}</a></span></p>
          ) : null}
        </div>
      )}
      <div className="kap">
        <h3>Geri alım (KAP)</h3>
        {bb.status === "ok" ? (
          <>
            {bb.programs.map((p) => {
              const i: BuybackItem = p.item;
              return (
                <p key={p.boardDecisionDate ?? "x"}>
                  {p.boardDecisionDate ? `Program kararı ${dmy(p.boardDecisionDate)}` : "Program kararı tarihi bildirimde yok"}
                  {i.fundTotalTry ? ` · fon üst sınırı ${money(i.fundTotalTry)} TL` : ""}
                  <br />Geri alınan (kümülatif): {num(i.totalNominal, 0)} adet (nominal) · {money(i.amountTry)} TL · ort. fiyat {num(i.avgPrice, 2, 2)} TL
                  <br />{dmy(i.firstTradeDate)} – {dmy(i.lastTradeDate)}
                  {p.usedPct !== null && <> · fonun %{num(p.usedPct, 1, 1)}’i kullanıldı <Tag>hesaplanan</Tag></>}
                  <br /><span className="mt-note">Son kümülatif bildirim: {dmy(i.lastTradeDate)} işlemleri · <a href={i.sourceUrl} target="_blank" rel="noopener noreferrer">KAP #{i.disclosureIndex}</a> (yayın {dmy(i.asOf)})</span>
                </p>
              );
            })}
            <p className="mt-note">KAP geri alım bildirimleri kümülatiftir; bildirimler toplanmaz, her program için yalnızca en son bildirim gösterilir.</p>
          </>
        ) : bb.status === "none" ? (
          <Empty reason="kap-buybacks.json içinde bu şirket için bildirim yok" />
        ) : (
          <Empty reason={bb.reason} />
        )}
      </div>
      <Note>Yıllık tutarlar nakit akış tablosundaki ödenen temettüdür (nominal {cur}).{dv.payoutTag === "TTM" && " Dağıtım oranı TTM penceresindeki ödeme ÷ TTM net kâr olduğundan yıllık beyan edilen orandan farklı olabilir."}</Note>
    </StockCard>
  );
}

function ChecklistCard({ d }: { d: StockData }) {
  const c = checklist(d);
  return (
    <StockCard id="kontrol" title="Finansal sağlamlık kontrol listesi" span={2}>
      <ChecklistView data={c} />
      <Note>
        Piotroski tipi bir sağlamlık kontrolüdür; al/sat anlamı taşımaz ve toplam puan üretilmez. “Yükseliyor/düşüyor”: {d.basis === "TTM" ? "TTM değer" : "değer"}, son tam mali yıl ({c.fyYear}) değeriyle karşılaştırılır; eşitlik “sağlanmadı” sayılır (pay sayısı hariç). Girdiler finansal tablo verisidir (kaynak sayfa altında); oranlar hesaplanmıştır.
      </Note>
    </StockCard>
  );
}

/** Mock sırası + yeni "Çarpanın kendi geçmişi" kartı. Her kart eksik veride kendi "veri yok" durumuna düşer. */
export function StockGrid({
  d, prices, sectorMedian, sectorN, selfInMedian, dividendsDoc, buybacksDoc,
}: {
  d: StockData; prices: Price[] | null; sectorMedian: Record<string, number> | null | undefined; sectorN?: Record<string, number> | null; selfInMedian?: boolean; dividendsDoc: DividendDoc | null; buybacksDoc: BuybackDoc | null;
}) {
  return (
    <>
      {d.financial && (
        <aside className="card span3 banner">
          <b>{isBank(d) ? "Banka" : "Finansal şirket"} için uygulanmayan bölümler.</b> FAVÖK, net borç / FAVÖK, FD çarpanları (FD/FAVÖK, FD/Satış), brüt marj, işletme sermayesi, serbest nakit akışı ve nakit kalitesi {isBank(d) ? "bankaların" : "finansal şirketlerin"} bilanço yapısında anlamlı değildir; bu bölümler çıkarıldı. Satış yerine “hasılat” ({isBank(d) ? "banka gelirleri" : "finansal gelirler"}) gösterilir.
        </aside>
      )}
      {d.currency !== "TRY" && (
        <aside className="card span3 banner">
          <b>Raporlama para birimi {d.currency}.</b> Finansal tablo tutarları {d.currency} cinsindendir; fiyat ve piyasa değeri TL’dir. Bu yüzden tutarlar TL’ye çevrilmeden gösterilir ve geçmiş çarpan bandı hesaplanmaz.
        </aside>
      )}
      <QuarterlyCard d={d} />
      <AnnualCard d={d} />
      <ValuationCard d={d} median={sectorMedian} sectorN={sectorN} selfInMedian={selfInMedian} />
      <YieldCard d={d} />
      <BandCard d={d} prices={prices} />
      <MarginCard d={d} />
      <CapitalCard d={d} />
      <DebtCard d={d} />
      {!d.financial && <CashCard d={d} />}
      {!d.financial && <WorkingCapitalCard d={d} />}
      <DividendCard d={d} dividendsDoc={dividendsDoc} buybacksDoc={buybacksDoc} />
      <ChecklistCard d={d} />
      <footer className="card span3 foot">
        <p>Tüm tutarlar nominal {currencyLabel(d)}’dir. Enflasyon muhasebesi (TMS 29) etkisi dönemler arası karşılaştırmayı bozabilir; özellikle yıllık/çeyreklik büyüme oranları buna duyarlıdır.</p>
        <p data-source-label>
          {footerSourceText(stockSources(d))} Finansal tablo dönemi: {monYear(d.period || (d.basis === null ? d.asOf : ""))}{d.basis === "TTM" ? " · TTM" : d.basis === "yillik" ? " · Yıllık" : ""}. Veri güncelleme: {d.updatedAt.slice(0, 10) || "—"}.
          {" "}{priceDateText(d.priceDate, d.updatedAt)}. “hesaplanan” etiketli her sayı, bu verilerden gösterilen formülle türetilmiştir.
        </p>
        <p><b>Yatırım tavsiyesi değildir.</b> Bu sayfa bilgilendirme amaçlıdır; hiçbir değer alım-satım önerisi içermez.</p>
      </footer>
    </>
  );
}

