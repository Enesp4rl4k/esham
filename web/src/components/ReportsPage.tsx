import { ReportCard } from "@/components/ReportCard";
import { Pagination } from "@/components/Pagination";
import type { Report } from "@/lib/content-utils";
import { REPORTS_PAGE_SIZE, pageCount, slicePage } from "@/lib/paginate";

/** Rapor kartları ızgarası + sayfa bağlantıları. Yalnızca görünen sayfanın kartları HTML'e girer. */
export function ReportsPage({ reports, base, page, label }: { reports: Report[]; base: string; page: number; label: string }) {
  const pages = pageCount(reports.length, REPORTS_PAGE_SIZE);
  const shown = slicePage(reports, page, REPORTS_PAGE_SIZE);
  if (reports.length === 0) {
    return (
      <div className="rounded-2xl border border-zinc-800 bg-zinc-900/40 p-12 text-center">
        <p className="text-zinc-400">Bu kategoride henüz rapor yok.</p>
      </div>
    );
  }
  return (
    <div>
      <p className="text-sm text-zinc-400 mb-8">
        {reports.length} rapor · sayfa {page} / {pages}
      </p>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-x-6 gap-y-12">
        {shown.map((report) => (
          <ReportCard key={report.slug} report={report} />
        ))}
      </div>
      <Pagination base={base} page={page} pages={pages} label={label} />
    </div>
  );
}
