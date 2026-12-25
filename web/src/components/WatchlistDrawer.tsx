"use client";

import React, { useState, useEffect } from "react";
import Link from "next/link";
import { createPortal } from "react-dom";
import {
  Star,
  Bookmark,
  Trash2,
  TrendingUp,
  TrendingDown,
  X,
  ExternalLink,
  Plus,
} from "lucide-react";

import { useClientValue } from "@/lib/use-client-value";
import { WATCHLIST_EXAMPLES, WATCHLIST_STORAGE_KEY as STORAGE_KEY, parseWatchlist, toggleWatch } from "@/lib/watchlist";

interface TickerPrice {
  label: string;
  value: string;
  change: string;
  up: boolean;
}

interface WatchlistDrawerProps {
  currentTicker?: string;
}

const EMPTY_LIST: string[] = [];

function readStoredWatchlist(): string[] {
  try {
    // Ön tanımlı hisse eklenmez: kayıt yoksa liste boştur.
    return parseWatchlist(localStorage.getItem(STORAGE_KEY));
  } catch {
    return EMPTY_LIST; // Depolama kapalıysa liste boş kalır
  }
}

export function WatchlistDrawer({ currentTicker }: WatchlistDrawerProps) {
  // 1. Takip listesi: kayıtlı hali LocalStorage'dan bir kez okunur, sonraki değişiklikler state'te
  const storedList = useClientValue(readStoredWatchlist, EMPTY_LIST);
  const [changedList, setWatchlist] = useState<string[] | null>(null);
  const watchlist = changedList ?? storedList;
  const [isOpen, setIsOpen] = useState(false);
  const [marketPrices, setMarketPrices] = useState<Record<string, TickerPrice>>({});

  // 2. Canlı Ticker Verilerini Çek
  useEffect(() => {
    async function fetchPrices() {
      try {
        const res = await fetch("/data/market-ticker.json");
        if (!res.ok) return;
        const data = await res.json();
        const map: Record<string, TickerPrice> = {};
        for (const t of data.tickers || []) {
          map[t.label] = t;
        }
        setMarketPrices(map);
      } catch {
        // Sessiz hata
      }
    }
    fetchPrices();
  }, [isOpen]);

  // Takip Listesine Ekle / Çıkar
  const toggleTicker = (ticker: string) => {
    const updated = toggleWatch(watchlist, ticker);
    setWatchlist(updated);
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(updated));
    } catch {
      // ignore
    }
  };

  const isCurrentFollowed = currentTicker ? watchlist.includes(currentTicker.toUpperCase()) : false;

  return (
    <>
      {/* Eğer bir hisse sayfasındaysak "Takip Listeme Ekle / Çıkar" Butonu */}
      {currentTicker && (
        <button
          onClick={() => toggleTicker(currentTicker)}
          className={`flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold border transition-all ${
            isCurrentFollowed
              ? "bg-amber-500/10 border-amber-500/40 text-amber-400 hover:bg-amber-500/20"
              : "bg-zinc-900 border-zinc-800 text-zinc-400 hover:border-zinc-700 hover:text-white"
          }`}
          title={isCurrentFollowed ? "Takip Listesinden Çıkar" : "Takip Listesine Ekle"}
        >
          <Star className={`w-3.5 h-3.5 ${isCurrentFollowed ? "fill-amber-400 text-amber-400" : ""}`} />
          <span>{isCurrentFollowed ? "İzleniyor" : "Listeye Ekle"}</span>
        </button>
      )}

      {/* Sabit / Kayan Takip Listesi Butonu (Floating Widget) */}
      <button
        onClick={() => setIsOpen(true)}
        className="flex items-center gap-2 px-3 py-1.5 rounded-lg bg-zinc-900 border border-zinc-800 text-zinc-300 hover:text-white hover:border-zinc-700 transition-all text-xs"
        title="Kişisel İzleme Listesi"
      >
        <Bookmark className="w-3.5 h-3.5 text-amber-400" />
        <span className="hidden sm:inline">İzleme Listem</span>
        {watchlist.length > 0 && (
          <span className="px-1.5 py-0.2 rounded-full font-mono text-xs bg-amber-500/20 text-amber-400 font-bold border border-amber-500/30">
            {watchlist.length}
          </span>
        )}
      </button>

      {/* Slide-over Drawer Paneli */}
      {/* Portal: üst çubuktaki backdrop-filter, fixed çocuğu çubuğun kutusuna (60px) hapsediyordu */}
      {isOpen && createPortal(
        <div className="fixed inset-0 z-[110] flex justify-end bg-black/60 backdrop-blur-sm animate-in fade-in duration-200">
          <div
            className="w-full max-w-sm h-full bg-zinc-950 border-l border-zinc-800 shadow-2xl flex flex-col"
            onClick={(e) => e.stopPropagation()}
          >
            {/* Header */}
            <div className="p-4 border-b border-zinc-800 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <span className="p-1.5 rounded-lg bg-amber-500/10 text-amber-400 border border-amber-500/20">
                  <Star className="w-4 h-4 fill-amber-400" />
                </span>
                <div>
                  <h3 className="text-sm font-bold text-white tracking-tight">Kişisel İzleme Listem</h3>
                  <span className="text-xs font-mono text-zinc-400">
                    Tarayıcı Hafızası (Gizli & Güvenli)
                  </span>
                </div>
              </div>
              <button
                onClick={() => setIsOpen(false)}
                className="p-1 rounded-lg text-zinc-400 hover:text-white hover:bg-zinc-900 transition-colors"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {/* Liste Alanı */}
            <div className="flex-1 overflow-y-auto p-4 space-y-2.5">
              {watchlist.length === 0 ? (
                <div className="py-16 text-center text-xs text-zinc-400">
                  <Bookmark className="w-8 h-8 text-zinc-700 mx-auto mb-2" />
                  <p className="font-semibold text-zinc-300">İzleme listeniz boş.</p>
                  <p className="mt-1 text-xs text-zinc-400">
                    İzleme listenize hisse ekleyin: hisse sayfalarındaki &quot;Listeye Ekle&quot; düğmesini kullanın ya da aşağıdan bir örneğe dokunun.
                  </p>
                </div>
              ) : (
                watchlist.map((ticker) => {
                  const quote = marketPrices[ticker];
                  return (
                    <div
                      key={ticker}
                      className="p-3 rounded-xl border border-zinc-800/80 bg-zinc-900/50 hover:bg-zinc-900 transition-all flex items-center justify-between"
                    >
                      <Link
                        href={`/hisse/${ticker}`}
                        onClick={() => setIsOpen(false)}
                        className="flex-1 min-w-0 pr-2"
                      >
                        <div className="flex items-center gap-2">
                          <span className="font-mono font-bold text-sm text-white">
                            ${ticker}
                          </span>
                          <ExternalLink className="w-3 h-3 text-zinc-400 opacity-60" />
                        </div>
                        {quote ? (
                          <div className="flex items-center gap-2 mt-0.5 text-xs font-mono">
                            <span className="text-zinc-200 font-semibold">{quote.value}</span>
                            <span
                              className={`flex items-center gap-0.5 text-xs ${
                                quote.up ? "text-emerald-400" : "text-rose-400"
                              }`}
                            >
                              {quote.up ? (
                                <TrendingUp className="w-3 h-3" />
                              ) : (
                                <TrendingDown className="w-3 h-3" />
                              )}
                              {quote.change}
                            </span>
                          </div>
                        ) : (
                          <span className="text-xs text-zinc-400 font-mono block mt-0.5">
                            Fiyat için hisse sayfasına bakın
                          </span>
                        )}
                      </Link>

                      <button
                        onClick={() => toggleTicker(ticker)}
                        className="p-1.5 rounded-lg text-zinc-400 hover:text-rose-400 hover:bg-rose-500/10 transition-colors shrink-0"
                        title="Listeden Çıkar"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  );
                })
              )}
            </div>

            {/* Hızlı Ekleme ve Alt Bilgi */}
            <div className="p-4 border-t border-zinc-800 bg-zinc-900/40">
              <span className="text-xs uppercase font-bold tracking-wider text-zinc-400 block mb-2">
                {watchlist.length === 0 ? "Örnek hisseler (dokununca eklenir)" : "Hızlı ekle"}
              </span>
              <div className="flex flex-wrap gap-1.5">
                {WATCHLIST_EXAMPLES.map((sym) => {
                  const added = watchlist.includes(sym);
                  return (
                    <button
                      key={sym}
                      onClick={() => toggleTicker(sym)}
                      className={`text-xs font-mono px-2 py-1 rounded border transition-all ${
                        added
                          ? "bg-amber-500/10 border-amber-500/30 text-amber-400"
                          : "bg-zinc-900 border-zinc-800 text-zinc-400 hover:text-white"
                      }`}
                    >
                      {added ? `✓ ${sym}` : `+ ${sym}`}
                    </button>
                  );
                })}
              </div>
            </div>
          </div>
        </div>,
        document.body,
      )}
    </>
  );
}
