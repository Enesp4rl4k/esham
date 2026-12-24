"use client";

import { useState } from "react";
import { reportText, reportXUrl, type ReportFigure } from "@/lib/report-error";

interface ReportErrorProps {
  code: string;
  url: string;
  figures: ReportFigure[];
  page: { source: string; date: string | null };
}

const action = "inline-flex items-center min-h-[44px] rounded-lg border border-zinc-800 bg-zinc-900 px-4 text-zinc-200 hover:border-zinc-600";

/** Sayfa sonunda tek satır; açılınca hazır hata bildirimi metni. Düğmeye basılmadan dış istek yoktur. */
export function ReportError({ code, url, figures, page }: Readonly<ReportErrorProps>) {
  const [index, setIndex] = useState(-1);
  const [status, setStatus] = useState("");
  const text = reportText(code, url, figures[index] ?? null, page);

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setStatus("Kopyalandı.");
    } catch {
      setStatus("Kopyalanamadı; metni seçip elle kopyalayabilirsiniz.");
    }
  }

  return (
    <details className="mt-10 text-sm text-zinc-400 print:hidden" data-report-error>
      <summary className="cursor-pointer py-3 underline underline-offset-4">Bu rakamda hata mı var?</summary>
      <div className="mt-2 max-w-xl space-y-3">
        <label className="block">
          <span className="block mb-1">Hangi rakam?</span>
          <select
            value={index}
            onChange={(e) => {
              setIndex(Number(e.target.value));
              setStatus("");
            }}
            className="w-full min-h-[44px] rounded-lg border border-zinc-800 bg-zinc-950 px-3 text-base text-zinc-200"
          >
            <option value={-1}>Seçin (isteğe bağlı)</option>
            {figures.map((f, i) => (
              <option key={f.label} value={i}>
                {f.label}
              </option>
            ))}
          </select>
        </label>
        <textarea
          readOnly
          rows={8}
          value={text}
          aria-label="Hazır hata bildirimi metni"
          className="w-full rounded-lg border border-zinc-800 bg-zinc-950 p-3 text-xs leading-relaxed text-zinc-300"
        />
        <div className="flex flex-wrap gap-2">
          <button type="button" onClick={copy} className={action}>
            Kopyala
          </button>
          <a href={reportXUrl(text)} target="_blank" rel="noopener noreferrer" className={action}>
            X&apos;te yaz
          </a>
        </div>
        <p className="text-xs">X gönderisi herkese açıktır; kişisel bilgi eklemeyin.</p>
        <p role="status" className="text-xs">{status}</p>
      </div>
    </details>
  );
}
