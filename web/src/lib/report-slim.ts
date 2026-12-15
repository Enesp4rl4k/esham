import type { Report } from "./content-utils";

/**
 * İstemci bileşenlerine (arama dizini, kokpit) giden rapor kaydı: gövde (markdown) ve halka arz üst verisi atılır.
 * Gövde yalnızca rapor sayfasında gerekir; tüm raporların gövdesini istemciye prop olarak geçirmek ana sayfayı ve
 * arama sayfasını ~2 MB yapıyordu.
 */
export function slimReport(r: Report): Report {
  return { ...r, body: "", ipo: undefined };
}
