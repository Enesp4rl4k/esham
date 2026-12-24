import { SITE_URL } from "@/lib/config";
import { DEFAULT_OG_IMAGE } from "@/lib/seo";
import Link from "next/link";
import { notFound } from "next/navigation";
import type { Metadata } from "next";
import { promises as fs } from "fs";
import path from "path";
import {
  ArrowLeft,
  Building2,
  FileText,
  Activity,
  Layers,
  ArrowUpRight,
  ShieldAlert,
} from "lucide-react";
import {
  getAllReports,
  getReportsByTicker,
  getAllTickers,
  formatDate,
  type Report,
} from "@/lib/content";
import { ReportCard } from "@/components/ReportCard";
import { FundamentalMetricsCard } from "@/components/FundamentalMetricsCard";
import { FinancialHealthCard } from "@/components/FinancialHealthCard";
import { WatchlistDrawer } from "@/components/WatchlistDrawer";
import { PriceChart } from "@/components/PriceChart";
import { DcfCalculator } from "@/components/DcfCalculator";
import { NavCalculator } from "@/components/NavCalculator";
import { SectorComparison } from "@/components/SectorComparison";
import { FinancialStatements } from "@/components/FinancialStatements";
import { slugify } from "@/lib/programmatic";
import { priceStampLabel } from "@/lib/price-stamp";
import { ReportError } from "@/components/ReportError";
import { reportDate, type ReportFigure } from "@/lib/report-error";
import { Newsletter } from "@/components/Newsletter";
import { StockTabs, type TabDef } from "@/components/StockTabs";
import { StockCorporateActionsCard } from "@/components/StockCorporateActionsCard";
import { loadBuybacks, loadDividends } from "@/lib/kap-events";
import { StockPeerComparisonCard } from "@/components/StockPeerComparisonCard";
import { RatiosCard, type StockRatiosData } from "@/components/RatiosCard";
import { getStockName, loadUniverse } from "@/lib/stocks";
import { SectorPeersCard } from "@/components/SectorPeersCard";
import { RatioTrendCharts } from "@/components/RatioTrendCharts";
import { StockGrid } from "@/components/stock/StockSections";
import { Sparkline } from "@/components/stock/Sparkline";
import { Empty, Stat } from "@/components/stock/ui";
import { currencyLabel, money, monYear, normalizePrices, normalizeStock, qlabel, sparkline } from "@/lib/stock-page";

type Params = { ticker: string };

export async function generateStaticParams(): Promise<Params[]> {
  const tickers = getAllTickers();
  return tickers.map((ticker) => ({ ticker: ticker.toUpperCase() }));
}

export async function generateMetadata({
  params,
}: {
  params: Promise<Params>;
}): Promise<Metadata> {
  const { ticker } = await params;
  const clean = ticker.toUpperCase();
  const companyName = COMPANY_NAMES[clean] || getStockName(clean) || `${clean} Pay Piyasası`;

  return {
    title: `$${clean} Hisse: Finansallar, Oranlar & KAP Bildirimleri`,
    description: `Borsa İstanbul $${clean} (${companyName}) hissesine ait finansal tablolar, bilanço çarpanları, temettü bilgisi ve KAP bildirim özetleri.`,
    keywords: [
      `$${clean}`,
      `${clean} hisse`,
      `${clean} finansallar`,
      `${clean} analiz`,
      `${clean} kap`,
      `${clean} bilanço`,
      `${clean} temettü`,
      companyName,
      "BIST 100",
      "Borsa İstanbul",
    ],
    alternates: {
      canonical: `${SITE_URL}/hisse/${clean}`,
    },
    openGraph: {
      title: `$${clean} Hisse: Finansallar & KAP Bildirimleri | Esham`,
      description: `$${clean} (${companyName}) finansal tablolar, oranlar, KAP geçmişi ve temettü takvimi.`,
      url: `${SITE_URL}/hisse/${clean}`,
      siteName: "Esham",
      locale: "tr_TR",
      type: "website",
      images: [DEFAULT_OG_IMAGE],
    },
    twitter: {
      card: "summary_large_image",
      title: `$${clean} Hisse: Finansallar & KAP Bildirimleri | Esham`,
      description: `${companyName} hissesi için finansal tablolar, oranlar ve güncel KAP bildirim özetleri.`,
      creator: "@eshamcomtr",
      images: [DEFAULT_OG_IMAGE.url],
    },
  };
}

async function loadMarketTickerData() {
  try {
    const filePath = path.join(process.cwd(), "public", "data", "market-ticker.json");
    const raw = await fs.readFile(filePath, "utf-8");
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

async function loadQuantValuationData() {
  try {
    const filePath = path.join(process.cwd(), "public", "data", "bist-quant-valuation.json");
    const raw = await fs.readFile(filePath, "utf-8");
    const parsed = JSON.parse(raw);
    // Tarihsiz (updated_at yok) hesaplanmış seviye/oran dosyası yayınlanmaz: kaynak ve tarih zorunlu.
    return parsed && typeof parsed.updated_at === "string" ? parsed : null;
  } catch {
    return null;
  }
}

async function loadNav(ticker: string): Promise<{ source: string; fetched_at: string; stakes: { title: string; pct: number; relation: string; ticker: string | null }[] } | null> {
  try {
    const raw = await fs.readFile(path.join(process.cwd(), "public", "data", "nav", `${ticker}.json`), "utf-8");
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

async function loadPrices(ticker: string): Promise<[string, number][] | null> {
  try {
    const raw = await fs.readFile(path.join(process.cwd(), "public", "data", "prices", `${ticker}.json`), "utf-8");
    const d = JSON.parse(raw);
    return Array.isArray(d) && d.length > 4 ? d : null;
  } catch {
    return null;
  }
}

async function loadStockRatios(ticker: string): Promise<StockRatiosData | null> {
  try {
    const filePath = path.join(process.cwd(), "public", "data", "stocks", `${ticker}.json`);
    return JSON.parse(await fs.readFile(filePath, "utf-8"));
  } catch {
    return null;
  }
}

// BIST Popüler Şirket Adları Sözlüğü
const COMPANY_NAMES: Record<string, string> = {
  THYAO: "Türk Hava Yolları A.O.",
  ASELS: "Aselsan Elektronik Sanayi",
  GARAN: "T. Garanti Bankası A.Ş.",
  EREGL: "Ereğli Demir ve Çelik Fabrikaları",
  KCHOL: "Koç Holding A.Ş.",
  TUPRS: "Tüpraş Türkiye Petrol Rafinerileri",
  BIMAS: "BİM Birleşik Mağazalar A.Ş.",
  AKBNK: "Akbank T.A.Ş.",
  ISCTR: "Türkiye İş Bankası C Grubu",
  SISE:  "Türkiye Şişe ve Cam Fabrikaları",
  SAHOL: "Hacı Ömer Sabancı Holding",
  YKBNK: "Yapı ve Kredi Bankası A.Ş.",
  PGSUS: "Pegasus Hava Taşımacılığı",
  FROTO: "Ford Otomotiv Sanayi A.Ş.",
  TOASO: "Tofaş Türk Otomobil Fabrikası",
  ENKAI: "Enka İnşaat ve Sanayi A.Ş.",
  PETKM: "Petkim Petrokimya Holding",
  KOZAL: "Koza Altın İşletmeleri A.Ş.",
  GUBRF: "Gübre Fabrikaları T.A.Ş.",
  TCELL: "Turkcell İletişim Hizmetleri",
  TTKOM: "Türk Telekomünikasyon A.Ş.",
  EKGYO: "Emlak Konut Gayrimenkul Yatırım",
  HEKTS: "Hektaş Ticaret T.A.Ş.",
  SASA:  "Sasa Polyester Sanayi A.Ş.",
  ULUUN: "Ulusoy Un Sanayi ve Ticaret",
  BANVT: "Banvit Bandırma Vitaminli Yem",
  TATGD: "Tat Gıda Sanayi A.Ş.",
};


/** Başlık imzası: fiyatın 52 haftalık kapanış aralığındaki yeri (metin karşılığı ekran okuyucuya verilir). */
function RangeBar({ lo, hi, cur }: { lo: number; hi: number; cur: number }) {
  const pos = hi > lo ? Math.max(0, Math.min(1, (cur - lo) / (hi - lo))) : 0.5;
  const pct = Math.round(pos * 100);
  return (
    <div className="mt-2">
      <div className="relative h-1.5 rounded-full bg-zinc-800" aria-hidden="true">
        <div className="absolute inset-y-0 left-0 rounded-full bg-zinc-600" style={{ width: `${pct}%` }} />
        <span
          className="absolute top-1/2 h-3.5 w-1 -translate-y-1/2 -translate-x-1/2 rounded-full"
          style={{ left: `${pct}%`, background: "var(--accent)" }}
        />
      </div>
      <p className="sr-only">Güncel fiyat 52 haftalık aralığın %{pct} noktasında.</p>
      <p className="mt-1 text-xs text-zinc-400" aria-hidden="true">Aralığın %{pct} noktasında</p>
    </div>
  );
}

export default async function TickerPage({
  params,
}: {
  params: Promise<Params>;
}) {
  const { ticker } = await params;
  const cleanTicker = ticker.toUpperCase();

  const reports = getReportsByTicker(cleanTicker);
  const universe = loadUniverse();
  const [tickerData, quantData, stockRatios] = await Promise.all([
    loadMarketTickerData(),
    loadQuantValuationData(),
    loadStockRatios(cleanTicker),
  ]);
  const dividendsDoc = loadDividends();
  const buybacksDoc = loadBuybacks();
  const companyQuant = quantData ? quantData[cleanTicker] : null;
  const fundamentalData = companyQuant?.fundamental;
  const financialHealthData = companyQuant?.financial_health;

  const liveQuote = tickerData?.tickers?.find(
    (t: any) => t.label.toUpperCase() === cleanTicker
  );

  const companyName = COMPANY_NAMES[cleanTicker] || getStockName(cleanTicker) || `${cleanTicker} Pay Piyasası`;

  // Canlı bant metni "₺395.50" gibi gelir (işaret + nokta ondalık): sayıya çevir, Türkçe biçimle tek "₺" bas
  const livePrice: number | null = (() => {
    const raw = liveQuote?.value;
    if (!raw) return null;
    const t = String(raw).replace(/[₺\s]/g, "");
    const n = t.includes(",") ? parseFloat(t.replace(/\./g, "").replace(",", ".")) : parseFloat(t);
    return Number.isFinite(n) ? n : null;
  })();
  const prices = await loadPrices(cleanTicker);
  const navData = await loadNav(cleanTicker);
  const normPrices = normalizePrices(prices ?? []);
  const last52 = normPrices.slice(-52).map((p) => p[1]);
  const headerPrice: number | null = stockRatios?.price ?? (normPrices.length ? normPrices[normPrices.length - 1][1] : null);
  // Fiyat canlı çekilmez: bot dosyaları (market-ticker.json / stocks/<kod>.json) derleme sırasında okunur.
  // Etiket verinin kendi zaman damgasını yazar; "anlık" denmez.
  const priceStamp = priceStampLabel(livePrice !== null ? tickerData?.updatedAt : stockRatios?.updated_at);
  const range52 = last52.length && headerPrice !== null ? { lo: Math.min(...last52), hi: Math.max(...last52), cur: headerPrice } : null;
  // Tasarım kartları için güvenli (null'a düşen) veri modeli; dosya yoksa kartlar hiç çizilmez.
  const sd = stockRatios ? normalizeStock(stockRatios) : null;
  const spark = sparkline(normPrices);

  const stockRow = universe?.stocks.find((s) => s.ticker === cleanTicker) ?? null;
  const peersNode =
    stockRatios && universe ? (
      <SectorPeersCard ticker={cleanTicker} sector={stockRatios.sector} stocks={universe.stocks} median={universe.sector_median[stockRatios.sector]} />
    ) : companyQuant?.fundamental?.sektor && quantData ? (
      <StockPeerComparisonCard currentTicker={cleanTicker} currentSector={companyQuant.fundamental.sektor} quantData={quantData} />
    ) : null;

  const navStakes =
    navData && universe
      ? navData.stakes.map((st) => ({
          title: st.title,
          pct: st.pct,
          relation: st.relation,
          ticker: st.ticker,
          mcap: (st.ticker && universe.stocks.find((u) => u.ticker === st.ticker)?.market_cap) || null,
        }))
      : [];
  const navHoldingMcap = stockRow?.market_cap ?? null;

  // "Bu rakamda hata mı var?": yalnız sayfada gösterilen değerler, kendi kaynağı ve tarihiyle.
  const tl = (v: number) => `${v.toLocaleString("tr-TR", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ₺`;
  const shownPrice = livePrice ?? headerPrice;
  const priceDate = reportDate(livePrice !== null ? tickerData?.updatedAt : stockRatios?.updated_at, true);
  const tableSource = !stockRatios?.data_source ? null : stockRatios.data_source === "KAP" ? "KAP" : "Yahoo Finance";
  const period = reportDate(stockRatios?.as_of);
  const tableDate = period && `mali tablo dönemi ${period}`;
  const bothSources = tableSource ? `fiyat: Yahoo Finance; finansal tablolar: ${tableSource}` : "Yahoo Finance";
  const tableFigure = (label: string): ReportFigure[] => (tableSource ? [{ label, source: tableSource, date: tableDate }] : []);
  const reportFigures: ReportFigure[] = [
    ...(shownPrice !== null ? [{ label: "Fiyat", value: tl(shownPrice), source: "Yahoo Finance", date: priceDate }] : []),
    ...(sd && sd.ratios.market_cap != null ? [{ label: "Piyasa değeri", value: `${money(sd.ratios.market_cap)} TL`, source: bothSources, date: reportDate(stockRatios?.updated_at) }] : []),
    ...(range52 ? [{ label: "52 hafta aralığı", value: `${range52.lo.toLocaleString("tr-TR", { maximumFractionDigits: 2 })} – ${range52.hi.toLocaleString("tr-TR", { maximumFractionDigits: 2 })} ₺`, source: "Yahoo Finance", date: reportDate(normPrices[normPrices.length - 1]?.[0]) }] : []),
    ...(tableSource ? [{ label: "Oran (F/K, PD/DD vb.)", source: bothSources, date: tableDate }] : []),
    ...tableFigure("Finansal tablo kalemi"),
    { label: "Başka bir rakam", source: bothSources, date: reportDate(stockRatios?.updated_at) },
  ];
  const reportPage = {
    source: bothSources,
    date: [priceDate && `fiyat ${priceDate}`, tableDate].filter(Boolean).join(", ") || null,
  };

  const tabs: TabDef[] = [
    {
      id: "ozet",
      label: "Özet",
      content: (
        <>
          <PriceChart ticker={cleanTicker} />
          {sd ? (
            <div className="sp">
              <div className="sp-grid">
                <StockGrid d={sd} prices={normPrices} sectorMedian={universe?.sector_median[sd.sector]} sectorRows={universe?.stocks.filter((x) => x.sector === sd.sector) as unknown as Record<string, unknown>[] | undefined} dividendsDoc={dividendsDoc} buybacksDoc={buybacksDoc} />
              </div>
            </div>
          ) : (
            <div className="sp">
              <Empty reason="bu hisse için finansal veri dosyası henüz yok; kartlar çizilmedi" />
            </div>
          )}
        </>
      ),
    },
    ...(stockRatios && stockRatios.annual?.length
      ? [
          {
            id: "finansallar",
            label: "Finansallar",
            content: (
              <FinancialStatements source={stockRatios.data_source} annual={stockRatios.annual} quarterly={stockRatios.quarterly ?? []} currency={stockRatios.currency} asOf={stockRatios.as_of} />
            ),
          },
        ]
      : []),
    ...(stockRatios || fundamentalData
      ? [
          {
            id: "oranlar",
            label: "Oranlar",
            content: (
              <>
                {stockRatios ? <RatiosCard data={stockRatios} /> : fundamentalData && <FundamentalMetricsCard data={fundamentalData} />}
                {stockRatios?.quarterly_history && <RatioTrendCharts data={stockRatios.quarterly_history} sector={stockRatios.sector} />}
              </>
            ),
          },
        ]
      : []),
    ...(peersNode || stockRow
      ? [
          {
            id: "sektor",
            label: "Sektör",
            content: (
              <>
                {stockRow && universe && <SectorComparison stock={stockRow} universe={universe.stocks} />}
                {peersNode}
              </>
            ),
          },
        ]
      : []),
    ...(stockRatios || financialHealthData
      ? [
          {
            id: "degerleme",
            label: "Değerleme",
            content: (
              <>
                {stockRatios && !stockRatios.financial ? (
                  <DcfCalculator
                    ticker={cleanTicker}
                    currency={stockRatios.currency}
                    fxToTry={stockRatios.fx_to_try ?? null}
                    price={stockRatios.price ?? null}
                    shares={stockRatios.ttm.shares ?? null}
                    netDebt={stockRatios.ratios.net_debt ?? null}
                    fcf={
                      stockRatios.ttm.cfo !== null && stockRatios.ttm.cfo !== undefined && stockRatios.ttm.capex !== null && stockRatios.ttm.capex !== undefined
                        ? stockRatios.ttm.cfo - Math.abs(stockRatios.ttm.capex)
                        : null
                    }
                    netIncome={stockRatios.ttm.net_income ?? null}
                  />
                ) : stockRatios?.financial ? (
                  <div className="rounded-2xl border border-zinc-800 bg-zinc-950/80 p-6">
                    <h3 className="text-base font-bold text-white mb-2">DCF Değerleme</h3>
                    <p className="text-sm text-zinc-300">
                      Bankalar ve sigorta şirketlerinde borç operasyonun ham maddesidir; serbest nakit akışı ve firma değeri anlamlı değildir. Bu şirketler için
                      PD/DD, F/K ve ROE birlikte değerlendirilir (Oranlar sekmesi).
                    </p>
                  </div>
                ) : null}
                {navStakes.length > 0 && navHoldingMcap && headerPrice !== null && navData && (
                  <NavCalculator
                    ticker={cleanTicker}
                    price={headerPrice}
                    holdingMcap={navHoldingMcap}
                    stakes={navStakes}
                    source={navData.source}
                    fetchedAt={navData.fetched_at}
                  />
                )}
                {financialHealthData && <FinancialHealthCard health={financialHealthData} />}
              </>
            ),
          },
        ]
      : []),
    // Teknik seviyeler (pivot/destek/direnç, KeyLevelsCard) ve hazır DCF "değerleme notu" (DcfTerminalCard)
    // yatırım tavsiyesi gibi okunduğu için gösterilmez; bkz. bot/esham/neutral.py.
    {
      id: "haberler",
      label: `KAP & Haberler (${reports.length})`,
      content: (
        <div>
          <div className="mb-8">
            <StockCorporateActionsCard ticker={cleanTicker} dividends={dividendsDoc} buybacks={buybacksDoc} />
          </div>
          <div className="flex items-center gap-2 mb-6">
            <Activity className="w-4 h-4 text-cyan-400" />
            <h2 className="text-lg font-display font-bold text-white">{cleanTicker} İstihbarat & Analiz Arşivi</h2>
          </div>
          {reports.length > 0 ? (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
              {reports.map((report) => (
                <ReportCard key={report.slug} report={report} />
              ))}
            </div>
          ) : (
            <div className="rounded-2xl border border-zinc-800 bg-zinc-900/40 p-12 text-center">
              <Building2 className="w-10 h-10 text-zinc-400 mx-auto mb-3" />
              <h3 className="text-sm font-semibold text-zinc-300">Bu hisse için henüz arşiv kaydı bulunmuyor</h3>
              <p className="text-xs text-zinc-400 mt-1 max-w-md mx-auto">
                ${cleanTicker} için yeni bir KAP bildirimi geldiğinde analiz edilerek burada listelenecektir.
              </p>
              <Link href="/kategori/bist" className="inline-flex items-center gap-1.5 text-xs text-cyan-400 hover:underline mt-6">
                Tüm BIST analizlerini incele <ArrowUpRight className="w-3.5 h-3.5" />
              </Link>
            </div>
          )}
        </div>
      ),
    },
  ];

  const financialProductJsonLd = {
    "@context": "https://schema.org",
    "@type": "FinancialProduct",
    name: `${cleanTicker} - ${companyName}`,
    tickerSymbol: cleanTicker,
    exchange: "BIST",
    currency: "TRY",
    description: `Borsa İstanbul $${cleanTicker} (${companyName}) hisse senedi finansal tabloları, finansal çarpanları ve KAP bildirim özetleri.`,
    url: `${SITE_URL}/hisse/${cleanTicker}`,
  };

  const breadcrumbJsonLd = {
    "@context": "https://schema.org",
    "@type": "BreadcrumbList",
    itemListElement: [
      {
        "@type": "ListItem",
        position: 1,
        name: "Ana Sayfa",
        item: `${SITE_URL}`,
      },
      {
        "@type": "ListItem",
        position: 2,
        name: "BIST Piyasaları",
        item: `${SITE_URL}/kategori/bist`,
      },
      {
        "@type": "ListItem",
        position: 3,
        name: `$${cleanTicker} Analizi`,
        item: `${SITE_URL}/hisse/${cleanTicker}`,
      },
    ],
  };

  return (
    <div className="container mx-auto px-6 py-12 max-w-6xl">
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: JSON.stringify(financialProductJsonLd) }}
      />
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: JSON.stringify(breadcrumbJsonLd) }}
      />
      {/* Breadcrumb Navigation */}
      <div className="flex items-center gap-3 mb-8 text-xs text-zinc-400">
        <Link
          href="/"
          className="inline-flex items-center gap-1.5 hover:text-white transition-colors"
        >
          <ArrowLeft className="w-3.5 h-3.5" /> Ana Sayfa
        </Link>
        <span>/</span>
        <Link href="/kategori/bist" className="hover:text-white transition-colors">
          BIST Piyasaları
        </Link>
        <span>/</span>
        <span className="text-zinc-300 font-mono font-semibold">${cleanTicker}</span>
      </div>

      {/* Şirket başlığı: yalnızca veriden gelen bilgiler (sektör, fiyat, piyasa değeri, 5 yıllık kapanış çizgisi) */}
      <div className="sp mb-8">
        <header className="card hero">
          <div>
            <div className="flex flex-wrap items-center gap-3">
              <span className="text-2xl md:text-3xl font-mono font-bold tracking-tight text-white">${cleanTicker}</span>
              {stockRatios && (
                <Link
                  href={`/hisseler/sektor/${slugify(stockRatios.sector)}`}
                  className="text-xs font-semibold tracking-wider uppercase px-2.5 py-1 rounded bg-sky-500/10 text-sky-400 border border-sky-500/20 hover:border-sky-400/50"
                >
                  {stockRatios.sector}
                </Link>
              )}
              <WatchlistDrawer currentTicker={cleanTicker} />
            </div>
            <h1>{companyName}</h1>
            {sd?.financial && <p className="meta">finansal şirket</p>}
            <div className="stats">
              <div className="stat">
                <span data-price-stamp>{priceStamp}</span>
                <b>
                  {livePrice !== null
                    ? `${livePrice.toLocaleString("tr-TR", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ₺`
                    : headerPrice !== null
                      ? `${headerPrice.toLocaleString("tr-TR", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ₺`
                      : "—"}
                </b>
                {liveQuote?.change && (
                  <span className={liveQuote.up ? "text-emerald-400" : "text-rose-400"}>
                    {liveQuote.up ? "▲ " : "▼ "}
                    {liveQuote.change}
                  </span>
                )}
              </div>
              {sd && sd.ratios.market_cap != null && <Stat label="Piyasa değeri" value={`${money(sd.ratios.market_cap)} TL`} tip={`${Math.round(sd.ratios.market_cap).toLocaleString("tr-TR")} TL`} />}
              {range52 && (
                <div className="stat" style={{ minWidth: 150 }}>
                  <span>52 hafta (kapanış)</span>
                  <b>
                    {range52.lo.toLocaleString("tr-TR", { maximumFractionDigits: 2 })} – {range52.hi.toLocaleString("tr-TR", { maximumFractionDigits: 2 })} ₺
                  </b>
                  <RangeBar {...range52} />
                </div>
              )}
            </div>
            {sd && (
              <p className="src">
                Veri: KAP · dönem {monYear(sd.asOf)} ({qlabel(sd.asOf)}) · TTM (son 12 ay){currencyLabel(sd) !== "TL" ? ` · tablo tutarları ${currencyLabel(sd)}` : ""}
              </p>
            )}
          </div>
          <div>
            {spark && normPrices.length > 1 ? (
              <>
                <div className="cap">
                  Haftalık kapanış, {monYear(normPrices[0][0])} – {monYear(normPrices[normPrices.length - 1][0])} · en düşük ve en yüksek işaretli
                </div>
                <Sparkline spark={spark} />
              </>
            ) : (
              <Empty reason="haftalık fiyat geçmişi yok" />
            )}
          </div>
        </header>
      </div>

      <StockTabs tabs={tabs} />

      <div className="mt-10">
        <Newsletter />
      </div>

      <ReportError code={cleanTicker} url={`${SITE_URL}/hisse/${cleanTicker}`} figures={reportFigures} page={reportPage} />
    </div>
  );
}
