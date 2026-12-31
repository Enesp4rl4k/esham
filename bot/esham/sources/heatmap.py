import math
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import squarify

from ..config import default_headers, get_logger, settings
from ..formatting import from_epoch
from ..http import retry_get
from ..market_text import heatmap_time_label
from .bars import traded_in_chart

matplotlib.use("Agg")  # Headless mode
log = get_logger(__name__)

# BIST30 Bileşenlerinden en popüler 20 hisse
BIST30_SYMBOLS = [
    "THYAO.IS", "TUPRS.IS", "KCHOL.IS", "AKBNK.IS", "YKBNK.IS",
    "ISCTR.IS", "GARAN.IS", "EREGL.IS", "ASELS.IS", "BIMAS.IS",
    "SAHOL.IS", "SISE.IS", "FROTO.IS", "TOASO.IS", "TCELL.IS",
    "ENKAI.IS", "PGSUS.IS", "KRDMD.IS", "PETKM.IS", "TTKOM.IS",
]

from concurrent.futures import ThreadPoolExecutor, as_completed

@dataclass(frozen=True)
class HeatmapData:
    """Haritaya giren hisselerin en eski ve en yeni işlem zamanı; biri bile bilinmiyorsa ikisi de None."""

    first: datetime | None
    last: datetime | None


def _fetch_one(symbol: str) -> dict | None:
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
    try:
        resp = retry_get(url, headers=default_headers(), timeout=settings.http_timeout)
        resp.raise_for_status()
        result = resp.json()["chart"]["result"][0]
        meta = result["meta"]
        price = meta.get("regularMarketPrice")
        prev = meta.get("chartPreviousClose") or meta.get("previousClose")
        vol = meta.get("regularMarketVolume", 0)
        if price is None or not vol:
            return None
        # Önceki kapanış yoksa ya da o gün seans yoksa (fiyat kendisiyle kıyaslanır) değişim BİLİNMİYOR: 0,00 değil.
        known = prev and traded_in_chart(result, meta.get("regularMarketTime"))
        change_pct = (price - prev) / prev * 100 if known else None
        return {
            "symbol": symbol.replace(".IS", ""),
            "price": price,
            "change_pct": change_pct,
            "volume": vol,
            "as_of": from_epoch(meta.get("regularMarketTime")),
        }
    except Exception:
        return None

def generate_heatmap(out_path: Path) -> HeatmapData | None:
    """BIST30 hacim/fiyat verisini çeker ve squarify ile Isı Haritası çizer."""
    try:
        results = []
        with ThreadPoolExecutor(max_workers=10) as pool:
            future_to_sym = {pool.submit(_fetch_one, sym): sym for sym in BIST30_SYMBOLS}
            for future in as_completed(future_to_sym):
                res = future.result()
                if res:
                    results.append(res)

        if not results:
            log.warning("Isı haritası için veri bulunamadı.")
            return None

        # Değişimi bilinmeyen hisse çizilmez: rengi de hacmi de o güne ait değildir. Çoğu bilinmiyorsa (tatil) harita yok.
        known = [q for q in results if q["change_pct"] is not None]
        if not known or len(known) * 2 < len(results):
            log.warning("Isı haritası üretilmedi: %d hissenin %d tanesinde günlük değişim yok (seans yok).",
                        len(results), len(results) - len(known))
            return None
        if len(known) < len(results):
            log.warning("Isı haritası: günlük değişimi bilinmeyen %d hisse çizilmedi.", len(results) - len(known))
        results = known

        labels = []
        sizes = []
        colors = []

        for q in results:
            symbol = q["symbol"]
            price = q["price"]
            change_pct = q["change_pct"]
            volume = q["volume"]

            sizes.append(volume * price)  # İşlem Hacmi (TL bazlı ciro tahmini)
            
            # Etiket: Hisse \n %Değişim
            label = f"{symbol}\n{change_pct:+.2f}%"
            labels.append(label)

            # Renk skalası: Koyu kırmızı (-5%), Nötr (Gri), Koyu Yeşil (+5%)
            if change_pct >= 0:
                intensity = min(1.0, change_pct / 5.0)
                # Green gradient
                r, g, b = 0.1, 0.4 + (0.4 * intensity), 0.2
            else:
                intensity = min(1.0, abs(change_pct) / 5.0)
                # Red gradient
                r, g, b = 0.5 + (0.4 * intensity), 0.1, 0.1
                
            colors.append((r, g, b, 1.0))

        if not sizes:
            return None

        times = [q["as_of"] for q in results]
        known = all(t is not None for t in times)
        data = HeatmapData(min(times), max(times)) if known else HeatmapData(None, None)

        # Çizim
        fig, ax = plt.subplots(figsize=(12, 8), dpi=150)
        ax.axis('off')
        
        # Siyah arka plan
        fig.patch.set_facecolor('#18181b')
        
        squarify.plot(
            sizes=sizes,
            label=labels,
            color=colors,
            alpha=0.9,
            ax=ax,
            text_kwargs={'fontsize': 10, 'color': 'white', 'fontweight': 'bold'},
            pad=True,
        )

        plt.title(f"BIST30 Hacim Isı Haritası · {heatmap_time_label(data.first, data.last)}", fontsize=18, color='white', pad=20, fontweight='bold')
        plt.tight_layout()
        plt.savefig(out_path, facecolor='#18181b', bbox_inches='tight', edgecolor='none')
        plt.close()
        
        return data

    except Exception as exc:
        log.warning("Isı haritası üretilemedi: %s", exc)
        return None
