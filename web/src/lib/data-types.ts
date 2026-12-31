/**
 * `public/data/*.json` dosyalarının sayfaların okuduğu alanları (yazan taraf: bot/esham).
 * Yalnız tip; çalışma anında doğrulama yapmaz.
 */
import type { FundamentalData } from "@/components/FundamentalMetricsCard";
import type { FinancialHealthData } from "@/components/FinancialHealthCard";

/** market-ticker.json */
export interface TickerItem {
  label: string;
  value: string;
  /** Önceki kapanışa göre değişim; bilinmiyorsa boş metin (0,00 değil) */
  change: string;
  up: boolean;
  /** Fiyatın işlem günü (TSİ, YYYY-MM-DD); kaynak vermediyse null, TÜRİB endeks satırlarında ve eski dosyada yok */
  price_date?: string | null;
}

export interface MarketTicker {
  updatedAt: string;
  tickers: TickerItem[];
}

/** economic-calendar.json */
export interface CalendarEvent {
  time: string;
  country: string;
  event: string;
}

export interface EconomicCalendar {
  updated_at?: string;
  events?: CalendarEvent[];
}

/** bist-quant-valuation.json: kod → değerleme kaydı; `updated_at` gibi üst düzey alanlar metindir. */
export interface QuantEntry {
  fundamental?: FundamentalData;
  financial_health?: FinancialHealthData;
  dcf?: {
    guncel_fiyat?: number;
    hisse_basina_adil_deger_try?: number | null;
    getiri_potansiyeli_yuzde?: number | null;
  };
  key_levels?: { son_fiyat?: number };
}

export type QuantData = Record<string, QuantEntry | string | undefined>;
