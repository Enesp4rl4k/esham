/** Sunucu tarafı sayfalama yardımcıları (statik export: her sayfa kendi URL'sinde, tarayıcılar için bağlantı olarak vardır). */
export const REPORTS_PAGE_SIZE = 24;
export const FUNDS_PAGE_SIZE = 100;

export function pageCount(total: number, size: number): number {
  return Math.max(1, Math.ceil(total / size));
}

export function slicePage<T>(items: readonly T[], page: number, size: number): T[] {
  const p = Math.max(1, Math.floor(page));
  return items.slice((p - 1) * size, p * size);
}

/** 1. sayfa kök adresin kendisidir (mevcut URL değişmez); 2+ `<taban>/sayfa/<n>`. */
export function pagePath(base: string, page: number): string {
  return page <= 1 ? base : `${base}/sayfa/${page}`;
}

/** 2..N sayfa numaraları (generateStaticParams için). */
export function extraPages(total: number, size: number): number[] {
  const n = pageCount(total, size);
  return Array.from({ length: Math.max(0, n - 1) }, (_, i) => i + 2);
}

/** Dizgeden sayfa numarası; geçersizse null. */
export function parsePage(raw: string, total: number, size: number): number | null {
  if (!/^[1-9]\d*$/.test(raw)) return null;
  const n = Number(raw);
  return n >= 2 && n <= pageCount(total, size) ? n : null;
}
