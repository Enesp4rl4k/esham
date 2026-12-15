import { notFound } from "next/navigation";
import type { Metadata } from "next";
import { SITE_URL } from "@/lib/config";
import { getReportsByCategory, CATEGORIES, type CategorySlug } from "@/lib/content";
import { CategoryView } from "@/components/CategoryView";
import { REPORTS_PAGE_SIZE, extraPages, pageCount, parsePage } from "@/lib/paginate";

type Params = { category: string; n: string };

export const dynamicParams = false;

const cats = () => Object.keys(CATEGORIES) as CategorySlug[];

export async function generateStaticParams(): Promise<Params[]> {
  const out = cats().flatMap((category) =>
    extraPages(getReportsByCategory(category).length, REPORTS_PAGE_SIZE).map((n) => ({ category, n: String(n) })),
  );
  // output: export: sıfır rota dönerse derleme başarısız olur; tüm kategoriler tek sayfaysa 2. sayfa sentinel'i üretilir (404 verir).
  return out.length ? out : [{ category: cats()[0], n: "2" }];
}

export async function generateMetadata({ params }: { params: Promise<Params> }): Promise<Metadata> {
  const { category, n } = await params;
  if (!(category in CATEGORIES)) return { title: "Sayfa bulunamadı", robots: { index: false } };
  const c = category as CategorySlug;
  const page = parsePage(n, getReportsByCategory(c).length, REPORTS_PAGE_SIZE);
  if (!page) return { title: "Sayfa bulunamadı", robots: { index: false } };
  const total = pageCount(getReportsByCategory(c).length, REPORTS_PAGE_SIZE);
  return {
    title: `${CATEGORIES[c].label} — sayfa ${page}`,
    description: `${CATEGORIES[c].label} rapor listesi, sayfa ${page} / ${total}.`,
    alternates: { canonical: `${SITE_URL}/kategori/${c}/sayfa/${page}` },
    // Liste sayfası: bağlantılar izlenir, dizine girmez (içeriği tekil rapor sayfalarındadır).
    robots: { index: false, follow: true },
  };
}

export default async function CategoryPageN({ params }: { params: Promise<Params> }) {
  const { category, n } = await params;
  if (!(category in CATEGORIES)) notFound();
  const c = category as CategorySlug;
  const page = parsePage(n, getReportsByCategory(c).length, REPORTS_PAGE_SIZE);
  return <CategoryView category={c} page={page ?? 1} />;
}
