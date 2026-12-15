import Link from "next/link";
import { pagePath } from "@/lib/paginate";

/**
 * Sayfa numarası bağlantıları (düz <a>): tarayıcılar ve sayfa okuyucular her sayfaya ulaşır.
 * 1. sayfa kök adrestir; önceki/sonraki bağlantıları rel="prev"/"next" taşır.
 */
export function Pagination({ base, page, pages, label }: { base: string; page: number; pages: number; label: string }) {
  if (pages <= 1) return null;
  const nums = new Set<number>([1, pages, page - 1, page, page + 1, page - 2, page + 2].filter((n) => n >= 1 && n <= pages));
  const sorted = [...nums].sort((a, b) => a - b);
  const cls = "inline-flex items-center justify-center min-h-11 min-w-11 px-3 rounded-lg border border-zinc-800 bg-zinc-900 text-sm text-zinc-300 hover:text-white hover:border-zinc-600";
  return (
    <nav aria-label={label} className="mt-10 flex flex-wrap items-center justify-center gap-2" data-pagination>
      {page > 1 && (
        <Link href={pagePath(base, page - 1)} rel="prev" className={cls}>
          ← Önceki
        </Link>
      )}
      {sorted.map((n, i) => (
        <span key={n} className="inline-flex items-center gap-2">
          {i > 0 && n - sorted[i - 1] > 1 && <span aria-hidden="true" className="text-zinc-500">…</span>}
          {n === page ? (
            <span aria-current="page" className={`${cls} border-amber-500/60 text-white`}>{n}</span>
          ) : (
            <Link href={pagePath(base, n)} className={cls}>{n}</Link>
          )}
        </span>
      ))}
      {page < pages && (
        <Link href={pagePath(base, page + 1)} rel="next" className={cls}>
          Sonraki →
        </Link>
      )}
    </nav>
  );
}
