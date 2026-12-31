// Veri akışı notları: "yeni kayıt yok" ile "akış çalışmadı"yı ayırır; boş/eski liste asla "her şey yolunda" gibi görünmez.
// Saf fonksiyonlar (dosya/ağ yok) — test: feed-notes.test.mjs.

export interface IpoScan {
  lastAttemptAt?: string | null;
  lastOk?: boolean;
  lastOkAt?: string | null;
  error?: string | null;
  ipoNoticesSeen?: number | null;
  lastIpoNoticeAt?: string | null;
}

export interface FeedNote {
  tone: "info" | "warn";
  text: string;
}

const DAY_MS = 86_400_000;
const TR_MONTHS = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"];

function day(iso: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  return m ? `${Number(m[3])} ${TR_MONTHS[Number(m[2]) - 1]} ${m[1]}` : "—";
}

/** KAP taraması bu kadar günden eskiyse (hafta sonu + tatil payıyla) "tarama çalışmıyor" sayılır. */
export const IPO_SCAN_MAX_AGE_DAYS = 5;

/**
 * Halka arz takvimi için bayatlık notu. `newestIso`: listedeki en yeni kaydın tarihi (yoksa null).
 * Liste güncelse (en yeni kayıt <= 30 gün) not yoktur. Liste eskiyse not, KAP taramasının çalışıp çalışmadığını açıkça söyler.
 */
export function ipoCalendarNote(scan: IpoScan | null, newestIso: string | null, nowMs: number): FeedNote | null {
  const newestMs = newestIso ? new Date(newestIso).getTime() : NaN;
  const listStale = Number.isNaN(newestMs) || nowMs - newestMs > 30 * DAY_MS;
  if (!listStale) return null;
  const last = newestIso ? `Son kayıt: ${day(newestIso)}.` : "Kayıt yok.";
  const okMs = scan?.lastOkAt ? new Date(scan.lastOkAt).getTime() : NaN;
  if (Number.isNaN(okMs)) {
    return { tone: "warn", text: `${last} KAP taramasının son başarılı zamanı bilinmiyor; bu takvim güncel olmayabilir. Yeni halka arz olmadığı anlamına gelmez.` };
  }
  const age = Math.floor((nowMs - okMs) / DAY_MS);
  if (scan?.lastOk === false || age > IPO_SCAN_MAX_AGE_DAYS) {
    const why = scan?.lastOk === false && scan.error ? ` (${scan.error})` : "";
    return { tone: "warn", text: `${last} KAP taraması ${day(scan!.lastOkAt!)} tarihinden beri başarılı olmadı${why}; takvim güncel değil.` };
  }
  return {
    tone: "info",
    text: `${last} KAP taraması ${day(scan!.lastOkAt!)} tarihinde çalıştı; bu taramada halka arz izahnamesi ya da fiyat tespit raporu olarak tanınan yeni bildirim çıkmadı. Takvim güncel; yeni halka arz bildirimi geldikçe eklenir.`,
  };
}

export interface MacroIssue {
  id: string;
  series?: string;
  reason?: string;
}

const MACRO_LABELS: Record<string, string> = { cpi_yoy: "TÜFE yıllık değişim", reer: "Reel efektif döviz kuru" };

/** Anahtar tanımlıyken alınamayan EVDS göstergeleri: sayfada neden yok olduğu yazılır (sessiz kayıp yok). */
export function macroIssueNotes(issues: MacroIssue[] | undefined, shownIds: string[]): string[] {
  return (issues ?? [])
    .filter((i) => i && typeof i.id === "string" && !shownIds.includes(i.id))
    .map((i) => `${MACRO_LABELS[i.id] ?? i.id}${i.series ? ` (${i.series})` : ""}: alınamadı${i.reason ? ` — ${i.reason}` : ""}. Bu gösterge şu an sayfada yok.`);
}
