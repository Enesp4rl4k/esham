import type { Metadata } from "next";
import { SITE_URL } from "@/lib/config";
import { categoryGroups } from "@/lib/funds";
import { loadFundUniverse } from "@/lib/funds-data";
import { FundCategoryView } from "@/components/FundCategoryView";
import { FUNDS_PAGE_SIZE, extraPages, pageCount, parsePage } from "@/lib/paginate";

type Params = { slug: string; n: string };

export const dynamicParams = false;

const groups = () => {
  const u = loadFundUniverse();
  return u ? categoryGroups(u.funds) : [];
};

export async function generateStaticParams(): Promise<Params[]> {
  const out = groups().flatMap((c) => extraPages(c.funds.length, FUNDS_PAGE_SIZE).map((n) => ({ slug: c.slug, n: String(n) })));
  // output: export sıfır rotada kırılır; sentinel (yalnızca fon verisi yoksa ya da hiçbir kategori 100'ü aşmıyorsa)
  return out.length ? out : [{ slug: "serbest", n: "2" }];
}

export async function generateMetadata({ params }: { params: Promise<Params> }): Promise<Metadata> {
  const { slug, n } = await params;
  const c = groups().find((g) => g.slug === slug);
  const page = c ? parsePage(n, c.funds.length, FUNDS_PAGE_SIZE) : null;
  if (!c || !page) return { title: "Sayfa bulunamadı", robots: { index: false } };
  return {
    title: `${c.name} fonları — sayfa ${page}`,
    description: `${c.name} fonlarının getiri sıralaması, sayfa ${page} / ${pageCount(c.funds.length, FUNDS_PAGE_SIZE)}.`,
    alternates: { canonical: `${SITE_URL}/fonlar/kategori/${c.slug}/sayfa/${page}` },
    // Liste devamı: bağlantılar izlenir (fon sayfalarına giden yol), kendisi dizine girmez; sitemap'te değildir.
    robots: { index: false, follow: true },
  };
}

export default async function FundCategoryPageN({ params }: { params: Promise<Params> }) {
  const { slug, n } = await params;
  const c = groups().find((g) => g.slug === slug);
  const page = c ? (parsePage(n, c.funds.length, FUNDS_PAGE_SIZE) ?? 1) : 1;
  return <FundCategoryView slug={slug} page={page} />;
}
