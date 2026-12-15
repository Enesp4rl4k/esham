import Link from "next/link";
import { getAllTickers } from "@/lib/content";

let pages: Set<string> | null = null;
/** Hisse sayfası üretilen kodlar (generateStaticParams ile aynı kaynak: getAllTickers). */
export function hasStockPage(ticker: string): boolean {
  pages ??= new Set(getAllTickers().map((t) => t.toUpperCase()));
  return pages.has(ticker.toUpperCase());
}

/**
 * Hisse kodu bağlantısı. Sayfası üretilmemiş kod (evren dışı / Yahoo verisi olmayan) için ölü bağlantı yerine
 * kod + "sayfası yok" notu çizilir; derleme sonrası denetim (scripts/check-export.mjs) ölü iç bağlantıyı yakalar.
 */
export function StockLink({ ticker, className }: { ticker: string; className?: string }) {
  if (hasStockPage(ticker)) {
    return (
      <Link href={`/hisse/${ticker}`} className={className}>
        {ticker}
      </Link>
    );
  }
  return (
    <>
      <span className={className?.replace(/hover:\S+/g, "")}>{ticker}</span>{" "}
      <span className="text-xs font-normal text-zinc-400" data-no-stock-page>(sayfası yok)</span>
    </>
  );
}
