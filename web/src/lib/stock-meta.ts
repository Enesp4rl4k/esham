/**
 * Hisse sayfasının arama/paylaşım metinleri. KAP bildirim özeti yalnız o hissede gerçekten KAP kaydı
 * varsa vaat edilir.
 */
export function stockMeta(ticker: string, companyName: string, hasKap: boolean) {
  const code = `$${ticker}`;
  const tables = `Borsa İstanbul ${code} (${companyName}) hissesine ait finansal tablolar, bilanço çarpanları`;
  const jsonLd = `Borsa İstanbul ${code} (${companyName}) hisse senedi finansal tabloları`;
  return {
    title: hasKap ? `${code} Hisse: Finansallar, Oranlar & KAP Bildirimleri` : `${code} Hisse: Finansallar & Oranlar`,
    socialTitle: hasKap
      ? `${code} Hisse: Finansallar & KAP Bildirimleri | Esham`
      : `${code} Hisse: Finansallar & Oranlar | Esham`,
    description: hasKap ? `${tables}, temettü bilgisi ve KAP bildirim özetleri.` : `${tables} ve temettü bilgisi.`,
    ogDescription: hasKap
      ? `${code} (${companyName}) finansal tablolar, oranlar, KAP geçmişi ve temettü takvimi.`
      : `${code} (${companyName}) finansal tablolar, oranlar ve temettü takvimi.`,
    twitterDescription: hasKap
      ? `${companyName} hissesi için finansal tablolar, oranlar ve güncel KAP bildirim özetleri.`
      : `${companyName} hissesi için finansal tablolar ve oranlar.`,
    jsonLdDescription: hasKap
      ? `${jsonLd}, finansal çarpanları ve KAP bildirim özetleri.`
      : `${jsonLd} ve finansal çarpanları.`,
    kapKeywords: hasKap ? [`${ticker} kap`] : [],
  };
}
