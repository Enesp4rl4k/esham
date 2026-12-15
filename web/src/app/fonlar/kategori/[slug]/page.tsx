import { SITE_URL } from "@/lib/config";
import { seoDescription, seoTitle } from "@/lib/seo";
import { notFound } from "next/navigation";
import type { Metadata } from "next";
import { MIN_CATEGORY_FUNDS, categoryGroups } from "@/lib/funds";
import { loadFundUniverse } from "@/lib/funds-data";
import { FundCategoryView } from "@/components/FundCategoryView";

type Params = { slug: string };

export const dynamicParams = false;

const groups = () => {
  const u = loadFundUniverse();
  return u ? categoryGroups(u.funds) : [];
};

export async function generateStaticParams(): Promise<Params[]> {
  return groups().map((c) => ({ slug: c.slug }));
}

export async function generateMetadata({ params }: { params: Promise<Params> }): Promise<Metadata> {
  const { slug } = await params;
  const c = groups().find((g) => g.slug === slug);
  if (!c) return { title: "Fon Kategorisi", robots: { index: false } };
  const title = seoTitle(`${c.name} Fonları: Getiri ve Risk Sıralaması`);
  return {
    title,
    description: seoDescription(`TEFAS'ta işlem gören ${c.funds.length} ${c.name.toLocaleLowerCase("tr")} fonunu 1 yıllık getiri, reel getiri, oynaklık ve büyüklüğe göre karşılaştırın.`),
    alternates: { canonical: `${SITE_URL}/fonlar/kategori/${c.slug}` },
    // Kalite kapısı: az fonlu kategori ince içeriktir → dizine alınmaz
    robots: c.funds.length < MIN_CATEGORY_FUNDS ? { index: false, follow: true } : undefined,
  };
}

export default async function CategoryPage({ params }: { params: Promise<Params> }) {
  const { slug } = await params;
  if (!groups().some((g) => g.slug === slug)) notFound();
  return <FundCategoryView slug={slug} page={1} />;
}
