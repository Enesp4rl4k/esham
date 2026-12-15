import { notFound } from "next/navigation";
import type { Metadata } from "next";
import { SITE_URL } from "@/lib/config";
import { getReportsByCategory, CATEGORIES, type CategorySlug } from "@/lib/content";
import { CategoryView } from "@/components/CategoryView";
import { REPORTS_PAGE_SIZE, pageCount } from "@/lib/paginate";

type Params = { category: string };

function isCategory(value: string): value is CategorySlug {
  return value in CATEGORIES;
}

export async function generateStaticParams(): Promise<Params[]> {
  return (Object.keys(CATEGORIES) as CategorySlug[]).map((category) => ({
    category,
  }));
}

export async function generateMetadata({
  params,
}: {
  params: Promise<Params>;
}): Promise<Metadata> {
  const { category } = await params;
  if (!isCategory(category)) return { title: "Kategori bulunamadı", robots: { index: false } };
  const meta = CATEGORIES[category];
  const pages = pageCount(getReportsByCategory(category).length, REPORTS_PAGE_SIZE);
  return {
    title: meta.label,
    description: `${meta.description}${pages > 1 ? ` Rapor listesi ${pages} sayfadır.` : ""}`,
    alternates: { canonical: `${SITE_URL}/kategori/${category}` },
  };
}

export default async function CategoryPage({
  params,
}: {
  params: Promise<Params>;
}) {
  const { category } = await params;
  if (!isCategory(category)) notFound();
  return <CategoryView category={category} page={1} />;
}
