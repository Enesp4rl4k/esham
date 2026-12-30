import { SITE_URL } from "@/lib/config";
import type { MetadataRoute } from "next";
import { loadUniverse } from "@/lib/stocks";
import { MIN_INDEXABLE, SCANS, comparePairs, runScan, sectorGroups } from "@/lib/programmatic";
import { MIN_CATEGORY_FUNDS, categoryGroups, detailRows } from "@/lib/funds";
import { loadFundUniverse } from "@/lib/funds-data";
import { getAllReports, getAllTickers, isIndexableReport, CATEGORIES, type CategorySlug } from "@/lib/content";
import { veriSitemap } from "@/lib/veri";
import { loadDatasets } from "@/lib/veri-data";

export const dynamic = "force-static";

/** ISO damgası → Date; yoksa ya da okunamıyorsa undefined (o zaman lastModified yazılmaz). */
function validDate(iso: string | null | undefined): Date | undefined {
  if (!iso) return undefined;
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? undefined : d;
}

const lastMod = (d: Date | undefined): { lastModified?: Date } => (d ? { lastModified: d } : {});


export default function sitemap(): MetadataRoute.Sitemap {
  const reports = getAllReports();
  const tickers = getAllTickers();

  // lastModified yalnız gerçek bir değişiklik tarihi varsa basılır (derleme anı DEĞİL; uydurma tarih yok):
  // rapor listeleyen sayfalarda en yeni raporun yayın tarihi, hisse verisi sayfalarında bot'un veri tarihi.
  // Kaynağı olmayan sabit sayfalarda (yöntem, yasal metinler, takvimler) alan hiç yazılmaz.
  const u = loadUniverse();
  const dataDate = validDate(u?.updated_at);
  const newestReport = validDate(reports[0]?.publishedAt); // getAllReports: yeniden eskiye sıralı

  // 1. Ana & Statik Hub Sayfaları (/arama yok: sorgusuz hali içeriksiz bir araç sayfası)
  const staticRoutes: MetadataRoute.Sitemap = [
    { url: SITE_URL, ...lastMod(newestReport), changeFrequency: "hourly", priority: 1.0 },
    { url: `${SITE_URL}/hisseler`, ...lastMod(dataDate), changeFrequency: "daily", priority: 0.95 },
    { url: `${SITE_URL}/tarim-emtia`, changeFrequency: "daily", priority: 0.9 },
    { url: `${SITE_URL}/halka-arz-takvimi`, changeFrequency: "daily", priority: 0.9 },
    { url: `${SITE_URL}/piyasa/temettu-takvimi`, changeFrequency: "daily", priority: 0.7 },
    { url: `${SITE_URL}/piyasa/geri-alimlar`, changeFrequency: "daily", priority: 0.7 },
    { url: `${SITE_URL}/piyasa/makro-gostergeler`, changeFrequency: "daily", priority: 0.7 },
    { url: `${SITE_URL}/arsiv`, ...lastMod(newestReport), changeFrequency: "daily", priority: 0.8 },
    { url: `${SITE_URL}/yontem`, changeFrequency: "monthly", priority: 0.6 },
    { url: `${SITE_URL}/gizlilik`, changeFrequency: "yearly", priority: 0.2 },
    { url: `${SITE_URL}/kullanim-sartlari`, changeFrequency: "yearly", priority: 0.2 },
    { url: `${SITE_URL}/iletisim`, changeFrequency: "yearly", priority: 0.2 },
  ];

  // 2. Kategori Sayfaları: o kategorinin en yeni raporunun tarihi
  const categoryRoutes: MetadataRoute.Sitemap = (
    Object.keys(CATEGORIES) as CategorySlug[]
  ).map((slug) => ({
    url: `${SITE_URL}/kategori/${slug}`,
    ...lastMod(validDate(reports.find((r) => r.category === slug)?.publishedAt)),
    changeFrequency: "daily" as const,
    priority: 0.8,
  }));

  // 3. Tekil Hisse Analiz Sayfaları: evrendeki satırın kendi veri zamanı; evrende olmayan hissede tarih yok
  const rowDate = new Map((u?.stocks ?? []).map((s) => [s.ticker.toUpperCase(), validDate(s.updated_at)]));
  const stockRoutes: MetadataRoute.Sitemap = tickers.map((ticker) => ({
    url: `${SITE_URL}/hisse/${ticker.toUpperCase()}`,
    ...lastMod(rowDate.get(ticker.toUpperCase())),
    changeFrequency: "daily" as const,
    priority: 0.85,
  }));

  // 4. Analiz ve KAP Rapor Sayfaları
  const indexable = reports.filter(isIndexableReport);
  console.log(`[ince-icerik] ${indexable.length} rapor indeksli, ${reports.length - indexable.length} rapor noindex (sitemap/RSS dışı)`);
  const reportRoutes: MetadataRoute.Sitemap = indexable.map((report) => ({
    url: `${SITE_URL}/rapor/${report.slug}`,
    lastModified: new Date(report.publishedAt),
    changeFrequency: "weekly" as const,
    priority: 0.7,
  }));

  // 5. Programatik sayfalar: yalnızca indekslenebilir (yeterli veri) olanlar
  const sectorRoutes: MetadataRoute.Sitemap = u
    ? sectorGroups(u)
        .filter((g) => g.stocks.length >= MIN_INDEXABLE)
        .map((g) => ({ url: `${SITE_URL}/hisseler/sektor/${g.slug}`, ...lastMod(dataDate), changeFrequency: "daily" as const, priority: 0.8 }))
    : [];
  const scanRoutes: MetadataRoute.Sitemap = u
    ? SCANS.filter((sc) => runScan(u, sc).length >= MIN_INDEXABLE).map((sc) => ({
        url: `${SITE_URL}/hisseler/tarama/${sc.slug}`,
        ...lastMod(dataDate),
        changeFrequency: "daily" as const,
        priority: 0.8,
      }))
    : [];

  const compareRoutes: MetadataRoute.Sitemap = u
    ? comparePairs(u).map((p) => ({ url: `${SITE_URL}/karsilastir/${p.slug}`, ...lastMod(dataDate), changeFrequency: "weekly" as const, priority: 0.6 }))
    : [];

  // 6. Fonlar: tarayıcı + kategori sıralamaları (yeterli fonlu) + fon sayfaları
  const fu = loadFundUniverse();
  const fundDate = validDate(fu?.updated_at);
  const fundRoutes: MetadataRoute.Sitemap = fu
    ? [
        { url: `${SITE_URL}/fonlar`, ...lastMod(fundDate), changeFrequency: "daily" as const, priority: 0.9 },
        ...categoryGroups(fu.funds)
          .filter((c) => c.funds.length >= MIN_CATEGORY_FUNDS)
          .map((c) => ({ url: `${SITE_URL}/fonlar/kategori/${c.slug}`, ...lastMod(fundDate), changeFrequency: "daily" as const, priority: 0.75 })),
        ...detailRows(fu.funds).map((f) => ({ url: `${SITE_URL}/fon/${f.code}`, ...lastMod(fundDate), changeFrequency: "daily" as const, priority: 0.7 })),
      ]
    : [];

  // 7. Veri grafikleri: dizin + indekslenebilir veri sayfaları (örnek veri hariç)
  const dataRoutes: MetadataRoute.Sitemap = veriSitemap(SITE_URL, loadDatasets());

  return [...staticRoutes, ...categoryRoutes, ...stockRoutes, ...sectorRoutes, ...scanRoutes, ...compareRoutes, ...fundRoutes, ...dataRoutes, ...reportRoutes];
}
