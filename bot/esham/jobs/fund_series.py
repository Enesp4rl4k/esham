"""Fon sayfası için aylık seriler: portföy büyüklüğü, pay adedi, tahmini net para girişi, yatırımcı sayısı geçmişi.

Çıktı: web/public/data/funds-series.json (tek dosya, TÜM YAT fonları)
  {"updated_at", "source", "dates": [ay sonları… + son nokta], "funds": {KOD: {"aum": [...], "shares": [...],
   "flow": [...], "investors_hist": [[tarih, n], ...]}}}
  * ``dates`` tüm fonlar için ortak eksendir; fonda o tarih yoksa değer ``null`` (uydurulmaz, enterpolasyon yok).
  * Her ay sonu için TEK toplu TEFAS çağrısı (``fonBuyuklukBazliBilgiGetir``, tüm fonlar). Saklı ay sonları bir daha
    çekilmez; son nokta (bugün) koşunun zaten çektiği toplu büyüklük çağrısından gelir (ek istek yok).
  * ``flow[i]`` = (pay[i] − pay[i−1]) × fiyat[i]; fiyat yalnızca fon ayrıntı dosyasında (fiyat serisi) varsa ve tarihe
    ``PRICE_MAX_GAP_DAYS`` günden yakınsa bilinir; aksi halde ``null``. Bu TEFAS verisinden hesaplanan bir TAHMİNdir
    (fon içi dağıtım/ödeme ve fiyat farkları gözardı edilir).
  * ``investors_hist``: fon başına [tarih, yatırımcı sayısı]; tarih = ayrıntının kendi veri günü; en çok ``MAX_HIST`` nokta.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from ..config import get_logger
from ..sources import tefas as T

log = get_logger(__name__)

SERIES_FILE = "funds-series.json"
MONTHS = 12
PRICE_MAX_GAP_DAYS = 5
MAX_HIST = 400
SOURCE = "TEFAS (Takasbank)"


def month_ends(today: date, n: int = MONTHS) -> list[str]:
    """``today``'den ÖNCEKİ son ``n`` ay sonu (eskiden yeniye, ISO tarih)."""
    out: list[str] = []
    cur = today.replace(day=1)
    for _ in range(n):
        last = cur - timedelta(days=1)  # önceki ayın son günü
        out.append(last.isoformat())
        cur = last.replace(day=1)
    return out[::-1]


def price_at(prices: list[tuple[str, float]], day: str, max_gap: int = PRICE_MAX_GAP_DAYS) -> float | None:
    """``day`` tarihinde ya da en çok ``max_gap`` gün öncesindeki son fiyat; yoksa ``None`` (uydurma yok)."""
    d = date.fromisoformat(day)
    best: tuple[str, float] | None = None
    for pd, pv in prices:
        if pd <= day and (best is None or pd > best[0]):
            best = (pd, pv)
    if best is None or (d - date.fromisoformat(best[0])).days > max_gap:
        return None
    return best[1]


def compute_flow(dates: list[str], shares: list[float | None], prices: list[tuple[str, float]]) -> list[float | None]:
    """Tahmini net para girişi (TL): (pay[i] − pay[i−1]) × fiyat[i]. İlk nokta ve eksik pay/fiyat → ``None``."""
    out: list[float | None] = [None] * len(dates)
    if not prices:
        return out
    for i in range(1, len(dates)):
        a, b = shares[i - 1], shares[i]
        if a is None or b is None:
            continue
        p = price_at(prices, dates[i])
        if p is None:
            continue
        out[i] = round((b - a) * p)
    return out


def _round(v: float | None) -> float | int | None:
    return None if v is None else round(v)


def update_series(
    prev: dict[str, Any] | None,
    fetch: Callable[[date], dict[str, dict[str, float | None]]],
    today: date,
    today_sizes: dict[str, dict[str, float | None]] | None = None,
) -> tuple[dict[str, Any], int]:
    """Önceki dosyayı yeni noktalarla birleştirir. ``fetch(ay_sonu)`` toplu büyüklük çağrısıdır (saklı olmayan her ay
    sonu için bir kez). ``today_sizes`` verilirse bugünkü nokta için ek istek yapılmaz; verilmez ve ``fetch`` de
    başarısız olursa önceki son nokta korunur. Engelde (``TefasBlocked``) HEMEN durur, eldekini korur.
    Dönüş: (yeni belge, yapılan fetch sayısı)."""
    prev = prev if isinstance(prev, dict) else {}
    prev_dates: list[str] = [d for d in prev.get("dates", []) if isinstance(d, str)]
    prev_funds: dict[str, Any] = prev.get("funds") if isinstance(prev.get("funds"), dict) else {}
    targets = month_ends(today)
    today_s = today.isoformat()
    fetched: dict[str, dict[str, dict[str, float | None]]] = {}
    calls = 0
    try:
        for d in targets:
            if d in prev_dates:
                continue  # saklı ay sonu bir daha çekilmez
            calls += 1
            rows = fetch(date.fromisoformat(d))
            if rows:  # boş yanıt = veri yok; saklanmaz (sonraki koşu yeniden dener)
                fetched[d] = rows
        if today_sizes is None:
            calls += 1
            today_sizes = fetch(today)
    except T.TefasBlocked as exc:
        log.error("TEFAS engeli (fon serisi), eldeki seri korunuyor: %s", exc)
        today_sizes = today_sizes or None
    if today_sizes:
        fetched[today_s] = today_sizes

    keep_dates = {d for d in targets if d in prev_dates or d in fetched}
    if today_s in fetched:
        keep_dates.add(today_s)
    else:  # bugünün noktası alınamadı: önceki en yeni ay-sonu-dışı nokta (varsa) korunur
        extra = [d for d in prev_dates if d not in targets and d > max(keep_dates, default="")]
        if extra:
            keep_dates.add(max(extra))
    dates = sorted(keep_dates)

    funds: dict[str, Any] = {}
    codes = set(prev_funds) | {c for rows in fetched.values() for c in rows}
    for code in sorted(codes):
        pf = prev_funds.get(code) if isinstance(prev_funds.get(code), dict) else {}
        p_idx = {d: i for i, d in enumerate(prev_dates)}

        def col(key: str, src_key: str) -> list[float | None]:
            vals: list[float | None] = []
            for d in dates:
                v: float | None = None
                if d in fetched:
                    v = (fetched[d].get(code) or {}).get(src_key)
                if v is None and d in p_idx and d not in fetched:
                    arr = pf.get(key) or []
                    v = arr[p_idx[d]] if p_idx[d] < len(arr) else None
                vals.append(_round(v))
            return vals

        aum, shares = col("aum", "aum"), col("shares", "units")
        if all(v is None for v in aum + shares) and not pf.get("investors_hist"):
            continue
        funds[code] = {"aum": aum, "shares": shares, "investors_hist": list(pf.get("investors_hist") or [])}
    doc = {"updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "source": SOURCE, "dates": dates, "funds": funds}
    return doc, calls


def apply_flows(doc: dict[str, Any], prices_of: Callable[[str], list[tuple[str, float]]]) -> int:
    """Her fonun ``flow`` dizisini (yeniden) hesaplar; fiyat serisi olmayan fonda dizi ``None``'lardan oluşur → alan atılır.
    Dönüş: en az bir akış değeri olan fon sayısı."""
    n = 0
    for code, f in doc["funds"].items():
        flow = compute_flow(doc["dates"], f["shares"], prices_of(code))
        if any(v is not None for v in flow):
            f["flow"] = flow
            n += 1
        else:
            f.pop("flow", None)
    return n


def append_investors(doc: dict[str, Any], rows: list[dict[str, Any]]) -> int:
    """Ayrıntısı olan fonların yatırımcı sayısını [ayrıntı günü, n] olarak ekler (aynı gün tekrarı değiştirir; en çok ``MAX_HIST``)."""
    n = 0
    for r in rows:
        code, inv, at = r.get("code"), r.get("investors"), r.get("detail_at")
        if not code or not isinstance(inv, int) or isinstance(inv, bool) or inv < 0 or not isinstance(at, str) or len(at) < 10:
            continue
        f = doc["funds"].setdefault(code, {"aum": [None] * len(doc["dates"]), "shares": [None] * len(doc["dates"]), "investors_hist": []})
        day = at[:10]
        hist = [h for h in f["investors_hist"] if h[0] != day] + [[day, inv]]
        hist.sort(key=lambda h: h[0])
        f["investors_hist"] = hist[-MAX_HIST:]
        n += 1
    return n


def load_prices(data_dir: Path) -> Callable[[str], list[tuple[str, float]]]:
    def prices_of(code: str) -> list[tuple[str, float]]:
        try:
            d = json.loads((data_dir / "funds" / f"{code}.json").read_text(encoding="utf-8"))
            return [(str(p[0]), float(p[1])) for p in d.get("prices", []) if p[1]]
        except (OSError, ValueError, TypeError, IndexError):
            return []

    return prices_of


def refresh_series(
    client: T.TefasClient,
    data_dir: Path,
    rows: list[dict[str, Any]],
    today: date,
    today_sizes: dict[str, dict[str, float | None]] | None,
    write: Callable[[Path, Any], None],
) -> dict[str, int]:
    """Seriyi yeniler ve dosyaya yazar. Dönüş: sayaçlar (istek, fon, akışlı fon)."""
    path = data_dir / SERIES_FILE
    try:
        prev = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        prev = None
    doc, calls = update_series(prev, lambda d: T.fetch_sizes(client, "YAT", 7, d), today, today_sizes)
    with_flow = apply_flows(doc, load_prices(data_dir))
    append_investors(doc, rows)
    if doc["dates"]:
        write(path, doc)
    return {"requests": calls, "funds": len(doc["funds"]), "with_flow": with_flow}
