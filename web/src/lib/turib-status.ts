/**
 * /tarim-emtia bölüm tablosunun durumu /yontem ile AYNI kaynaktan gelir: data-status.json
 * (bot/esham/freshness.py). turib-market.json'daki damga yayın anında kalır; yaş sınırı sonradan aşılabilir.
 */
import type { SectionMeta } from "../app/tarim-emtia/client";

export interface TuribStatusRow {
  id: string;
  status: SectionMeta["status"];
  as_of: string | null;
}

export function withDataStatus(
  sections: Record<string, SectionMeta> | undefined,
  rows: TuribStatusRow[] | undefined,
): Record<string, SectionMeta> | undefined {
  if (!sections || !Array.isArray(rows)) return sections;
  return Object.fromEntries(
    Object.entries(sections).map(([key, meta]) => {
      const row = rows.find((r) => r.id === `turib:${key}`);
      return [key, row ? { ...meta, status: row.status, asOf: row.as_of } : meta];
    }),
  );
}
