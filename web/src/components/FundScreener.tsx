import type { FundRow, FundRowCleanup } from "@/lib/funds";
import { sortBy, tefasCounts } from "@/lib/funds";
import { fundAccess } from "@/lib/fund-access";
import { FundScreenerClient } from "@/components/FundScreenerClient";

/**
 * Fon tarayıcı (sunucu bileşeni). Sayfa tüm listeyi (≈1.100 fon) verir ama istemci bileşenine yalnızca ilk sayfa
 * (büyüklüğe göre ilk 50 fon) ve toplam sayılar geçer: tüm veri HTML'e/RSC yüküne gömülmez.
 * `cleanup`: kırık fiyat serili fonlar ve ayrıntıya uydurulan satırlar; istemci tam listeyi ham dosyadan yükleyince aynı temizliği uygular.
 */
export function FundScreener({ funds, categories, cleanup }: Readonly<{ funds: FundRow[]; categories: string[]; cleanup: FundRowCleanup }>) {
  const initial = sortBy(funds, "aum", -1).slice(0, 50);
  const nitelikli = funds.filter((f) => fundAccess(f) === "nitelikli").length;
  const totals = {
    access: { "": funds.length, nitelikli, genel: funds.length - nitelikli },
    tefas: tefasCounts(funds),
  };
  return <FundScreenerClient initial={initial} total={funds.length} totals={totals} categories={categories} cleanup={cleanup} />;
}
