import type { Metadata } from "next";
import { SITE_URL } from "@/lib/config";
import { getAllReports } from "@/lib/content";
import { ArchiveView } from "@/components/ArchiveView";
import { REPORTS_PAGE_SIZE, extraPages, pageCount, parsePage } from "@/lib/paginate";

type Params = { n: string };

export const dynamicParams = false;

export async function generateStaticParams(): Promise<Params[]> {
  const pages = extraPages(getAllReports().length, REPORTS_PAGE_SIZE);
  // output: export: sıfır rota dönerse derleme başarısız olur; sentinel 404 verir.
  return (pages.length ? pages : [2]).map((n) => ({ n: String(n) }));
}

export async function generateMetadata({ params }: { params: Promise<Params> }): Promise<Metadata> {
  const { n } = await params;
  const all = getAllReports().length;
  const page = parsePage(n, all, REPORTS_PAGE_SIZE);
  if (!page) return { title: "Sayfa bulunamadı", robots: { index: false } };
  return {
    title: `Arşiv — sayfa ${page}`,
    description: `Esham rapor arşivi, sayfa ${page} / ${pageCount(all, REPORTS_PAGE_SIZE)}.`,
    alternates: { canonical: `${SITE_URL}/arsiv/sayfa/${page}` },
    robots: { index: false, follow: true },
  };
}

export default async function ArsivPageN({ params }: { params: Promise<Params> }) {
  const { n } = await params;
  const reports = getAllReports();
  const page = parsePage(n, reports.length, REPORTS_PAGE_SIZE);
  // dynamicParams=false: listelenmeyen n zaten 404; yalnızca boş-içerik sentinel'i buraya düşer (derleme kırılmasın).
  return <ArchiveView reports={reports} page={page ?? 1} />;
}
