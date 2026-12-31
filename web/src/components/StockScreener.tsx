"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { ArrowDown, ArrowUp, Search } from "lucide-react";
import type { UniverseStock } from "@/lib/stocks";
import { SCANS, isStale, scanMatch, staleLabel, ttmOnly, type Scan } from "@/lib/programmatic";
import { AnnualNote, UnusualLegend } from "./AnnualNote";
import { fold } from "@/lib/fold";
import { useLocationSearch } from "@/lib/use-client-value";

type SortKey = "ticker" | "market_cap" | "pe" | "pb" | "ev_ebitda" | "roe" | "net_margin" | "dividend_yield" | "net_debt_ebitda";

const COLS: { key: SortKey; label: string; unit?: "x" | "%" | "mcap"; title: string }[] = [
  { key: "market_cap", label: "Piyasa Değeri", unit: "mcap", title: "TL" },
  { key: "pe", label: "F/K", unit: "x", title: "Fiyat / Kazanç (son 12 ay)" },
  { key: "pb", label: "PD/DD", unit: "x", title: "Piyasa değeri / özkaynak" },
  { key: "ev_ebitda", label: "FD/FAVÖK", unit: "x", title: "Firma değeri / FAVÖK" },
  { key: "roe", label: "ROE", unit: "%", title: "Özkaynak karlılığı" },
  { key: "net_margin", label: "Net Marj", unit: "%", title: "Net kâr / hasılat" },
  { key: "dividend_yield", label: "Temettü", unit: "%", title: "Son 12 ay brüt temettü verimi" },
  { key: "net_debt_ebitda", label: "Net Borç/FAVÖK", unit: "x", title: "Bankalarda hesaplanmaz" },
];

type Filters = { q: string; sector: string; active: string[] };

type Preset = { id: string; label: string; scan: Scan };
// Ön ayarlar hazır taramalarla (lib/programmatic SCANS) AYNI koşulu ve aynı kimliği kullanır: /hisseler/tarama/<slug>
// sayfasındaki "?f=<id>" bağlantısı burada aynı listeyi açar. Etiketi olmayan tarama, tarama sayfasındaki koşul metnini kullanır.
const PRESET_LABELS: Record<string, string> = {
  ucuz: "F/K 8'in altında",
  roe: "ROE %25'in üzerinde",
  temettu: "Temettü verimi %3'ün üzerinde",
  borc: "Net borç/FAVÖK 1'in altında",
  iskonto: "PD/DD 1'in altında",
  marj: "Net marj %20'nin üzerinde",
};
const PRESETS: Preset[] = SCANS.map((sc) => ({ id: sc.id, label: PRESET_LABELS[sc.id] ?? sc.hint, scan: sc }));

const nf = new Intl.NumberFormat("tr-TR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
function fmt(v: number | null, unit?: "x" | "%" | "mcap"): string {
  if (v === null || v === undefined) return "—";
  if (unit === "mcap") return v >= 1e9 ? `${nf.format(v / 1e9)} Mr` : `${nf.format(v / 1e6)} Mn`;
  return unit === "%" ? `%${nf.format(v)}` : `${nf.format(v)}x`;
}

export function StockScreener({ stocks, sectors }: { stocks: UniverseStock[]; sectors: string[] }) {
  // İlk çizim adresten bağımsızdır: tablo derleme anında HTML'e basılır, arama motoru hisse bağlantılarını görür.
  // (Adresi next/navigation kancasıyla okumak statik dışa aktarımda bileşeni tümüyle tarayıcıya bırakıyordu.)
  // Adresteki filtreler (?q, ?sector, ?f) hidrasyondan sonra uygulanır; kullanıcı dokununca `edit` geçerli olur.
  const search = useLocationSearch();
  const fromUrl = useMemo<Filters>(() => {
    const params = new URLSearchParams(search ?? "");
    const initialSector = params.get("sector");
    return {
      q: params.get("q") ?? "",
      sector: initialSector && sectors.includes(initialSector) ? initialSector : "",
      active: (params.get("f") ?? "").split(",").filter((id) => PRESETS.some((p) => p.id === id)),
    };
  }, [search, sectors]);
  const [edit, setEdit] = useState<Filters | null>(null);
  const { q, sector, active } = edit ?? fromUrl;
  const patch = (p: Partial<Filters>) => setEdit({ q, sector, active, ...p });
  const [sort, setSort] = useState<{ key: SortKey; dir: 1 | -1 }>({ key: "market_cap", dir: -1 });

  // Filtre durumu URL'de: paylaşılabilir/geri-ileri uyumlu (history.replaceState, yeniden render yok).
  // Kullanıcı bir şey değiştirmeden yazılmaz: adres zaten gösterilen durumu taşır.
  useEffect(() => {
    if (!edit) return;
    const u = new URL(window.location.href);
    const set = (k: string, v: string) => (v ? u.searchParams.set(k, v) : u.searchParams.delete(k));
    set("q", edit.q.trim());
    set("sector", edit.sector);
    set("f", edit.active.join(","));
    window.history.replaceState(null, "", u.pathname + u.search);
  }, [edit]);

  const rows = useMemo(() => {
    const fq = fold(q.trim());
    const scans = PRESETS.filter((p) => active.includes(p.id)).map((p) => p.scan);
    const out = stocks.filter(
      (s) =>
        (!sector || s.sector === sector) &&
        (!fq || fold(s.ticker).includes(fq) || fold(s.name).includes(fq)) &&
        // bayat, şüpheli ve izleme pazarındaki satır filtre sonuçlarına girmez (tarama sayfasıyla aynı ölçüt); filtresiz listede görünür
        scans.every((sc) => scanMatch(s, sc)),
    );
    return out.sort((a, b) => {
      if (sort.key === "ticker") return sort.dir * a.ticker.localeCompare(b.ticker);
      // yıllık esaslı ve olağan dışı işaretli oran sıralamaya karışmaz: boşlar gibi sonda, etiketiyle
      const av = ttmOnly(a)[sort.key], bv = ttmOnly(b)[sort.key];
      if (av === null) return 1; // boşlar hep sonda
      if (bv === null) return -1;
      return sort.dir * ((av as number) - (bv as number));
    });
  }, [stocks, q, sector, active, sort]);

  const toggleSort = (key: SortKey) =>
    setSort((s) => (s.key === key ? { key, dir: (s.dir * -1) as 1 | -1 } : { key, dir: key === "ticker" ? 1 : -1 }));

  return (
    <div>
      <div className="flex flex-col md:flex-row gap-3 mb-4">
        <label className="relative flex-1">
          <span className="sr-only">Hisse ara</span>
          <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-zinc-400" />
          <input
            value={q}
            onChange={(e) => patch({ q: e.target.value })}
            placeholder="Hisse kodu veya şirket adı…" type="search" name="q" spellCheck={false} autoComplete="off"
            className="w-full pl-9 pr-3 py-2.5 rounded-lg bg-zinc-900 border border-zinc-800 text-sm text-white placeholder:text-zinc-400 focus:outline-none focus:border-amber-500/60"
          />
        </label>
        <select
          value={sector}
          onChange={(e) => patch({ sector: e.target.value })}
          aria-label="Sektör"
          className="px-3 py-2.5 rounded-lg bg-zinc-900 border border-zinc-800 text-sm text-zinc-200 focus:outline-none focus:border-amber-500/60"
        >
          <option value="" className="bg-zinc-900 text-zinc-200">Tüm sektörler</option>
          {sectors.map((s) => (
            <option key={s} value={s} className="bg-zinc-900 text-zinc-200">
              {s}
            </option>
          ))}
        </select>
      </div>

      <div className="flex flex-wrap gap-2 mb-4" role="group" aria-label="Hazır filtreler">
        {PRESETS.map((p) => {
          const on = active.includes(p.id);
          return (
            <button
              key={p.id}
              type="button"
              aria-pressed={on}
              onClick={() => patch({ active: on ? active.filter((x) => x !== p.id) : [...active, p.id] })}
              className={`px-3 py-1.5 rounded-full text-xs border transition-colors ${
                on
                  ? "bg-amber-500/15 border-amber-500/50 text-amber-300"
                  : "bg-zinc-900 border-zinc-800 text-zinc-400 hover:text-white hover:border-zinc-700"
              }`}
            >
              {p.label}
            </button>
          );
        })}
        {(active.length > 0 || sector || q) && (
          <button
            type="button"
            onClick={() => patch({ active: [], sector: "", q: "" })}
            className="px-3 py-1.5 text-xs text-zinc-400 hover:text-white"
          >
            Temizle
          </button>
        )}
      </div>

      <p className="text-xs text-zinc-400 mb-2" aria-live="polite">
        {rows.length} hisse
      </p>

      <div className="overflow-x-auto rounded-xl border border-zinc-800">
        <table className="w-full text-xs min-w-[860px]">
          <thead className="bg-zinc-900/80 text-zinc-400">
            <tr>
              <th aria-sort={sort.key === "ticker" ? (sort.dir === 1 ? "ascending" : "descending") : "none"} className="text-left font-medium px-3 py-2.5 sticky left-0 bg-zinc-900 z-10">
                <button type="button" onClick={() => toggleSort("ticker")} className="inline-flex items-center gap-1 hover:text-white">
                  Hisse {sort.key === "ticker" && (sort.dir === 1 ? <ArrowUp className="w-3 h-3" /> : <ArrowDown className="w-3 h-3" />)}
                </button>
              </th>
              <th className="text-left font-medium px-3 py-2.5 hidden lg:table-cell">Sektör</th>
              <th className="text-right font-medium px-3 py-2.5">Fiyat</th>
              {COLS.map((c) => (
                <th key={c.key} aria-sort={sort.key === c.key ? (sort.dir === 1 ? "ascending" : "descending") : "none"} className="text-right font-medium px-3 py-2.5" title={c.title}>
                  <button type="button" onClick={() => toggleSort(c.key)} className="inline-flex items-center gap-1 hover:text-white">
                    {c.label}
                    {sort.key === c.key && (sort.dir === 1 ? <ArrowUp className="w-3 h-3" /> : <ArrowDown className="w-3 h-3" />)}
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-900">
            {rows.map((s) => (
              <tr key={s.ticker} className="hover:bg-zinc-900/50">
                <td className="px-3 py-2.5 sticky left-0 bg-[var(--background)] z-10">
                  <Link href={`/hisse/${s.ticker}`} className="block">
                    <span className="font-mono font-bold text-white">{s.ticker}</span>
                    <span className="block text-xs text-zinc-400 truncate max-w-[150px]">{s.name}</span>
                    {isStale(s) && <span className="block text-xs text-amber-400" data-stale-row>{staleLabel(s)}</span>}
                  </Link>
                </td>
                <td className="px-3 py-2.5 text-zinc-400 hidden lg:table-cell">{s.sector}</td>
                <td className="px-3 py-2.5 text-right font-mono tabular-nums text-zinc-200">
                  {s.price !== null ? `${nf.format(s.price)} ₺` : "—"}
                </td>
                {COLS.map((c) => (
                  <td key={c.key} className="px-3 py-2.5 text-right font-mono tabular-nums text-zinc-300">
                    {fmt(s[c.key as keyof UniverseStock] as number | null, c.unit)}
                    <AnnualNote s={s} k={c.key} />
                  </td>
                ))}
              </tr>
            ))}
            {rows.length === 0 && (
              <tr>
                <td colSpan={COLS.length + 3} className="px-3 py-10 text-center text-zinc-400">
                  Filtrelere uyan hisse yok (veri tutarsızlığı bayrağı taşıyan, izleme pazarındaki ve bayat satırlar filtre sonuçlarına girmez).
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      <UnusualLegend rows={rows} keys={COLS.map((c) => c.key)} />
    </div>
  );
}
