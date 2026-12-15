import type { Metadata } from "next";
import { SITE_URL } from "@/lib/config";
import { getAllReports } from "@/lib/content";
import { ArchiveView } from "@/components/ArchiveView";

export const metadata: Metadata = {
  title: "Arşiv",
  description: "Tüm Esham raporlarının tarih sırasıyla listesi; kategoriye göre kategori sayfalarından ulaşılır.",
  alternates: { canonical: `${SITE_URL}/arsiv` },
};

export default function ArsivPage() {
  return <ArchiveView reports={getAllReports()} page={1} />;
}
