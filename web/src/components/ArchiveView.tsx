import Link from "next/link";
import type { Report, CategorySlug } from "@/lib/content-utils";
import { CATEGORIES } from "@/lib/content-utils";
import { ReportsPage } from "@/components/ReportsPage";

/** Arşiv gövdesi (1. sayfa ve /arsiv/sayfa/<n> ortak): kategori bağlantıları + sayfalanmış tüm raporlar. */
export function ArchiveView({ reports, page }: { reports: Report[]; page: number }) {
  return (
    <div className="container mx-auto px-6 py-16 max-w-5xl">
      <div className="mb-12">
        <h1 className="text-4xl font-outfit font-bold tracking-tight mb-3">
          Arşiv{page > 1 ? ` — sayfa ${page}` : ""}
        </h1>
        <p className="text-zinc-400">Tüm raporlar, en yeniden eskiye. Kategoriye göre görmek için kategori sayfalarına gidin.</p>
      </div>

      <nav aria-label="Kategoriler" className="flex flex-wrap gap-2 mb-12">
        {(Object.keys(CATEGORIES) as CategorySlug[]).map((slug) => (
          <Link
            key={slug}
            href={`/kategori/${slug}`}
            className="inline-flex items-center min-h-11 px-4 rounded-full text-sm font-medium border bg-zinc-900 border-zinc-800 text-zinc-400 hover:bg-zinc-800 hover:text-white transition-colors"
          >
            {CATEGORIES[slug].label}
          </Link>
        ))}
      </nav>

      <ReportsPage reports={reports} base="/arsiv" page={page} label="Arşiv sayfaları" />
    </div>
  );
}
