"""Yahoo chart yanıtından tarihli günlük barlar, dönem değişimi ve seans durumu (saf fonksiyonlar).

Neden: ``meta.chartPreviousClose`` isteğin ARALIĞINA bağlıdır (range=1mo ise bir ay önceki kapanış). Sektör
ve endeks değişimini "günlük" ya da "haftalık" diye yazabilmek için hangi iki kapanışın karşılaştırıldığı
ve son barın TARİHİ bilinmelidir; bu modül ikisini de açıkça döndürür.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from ..formatting import from_epoch, is_number


@dataclass(frozen=True)
class PeriodChange:
    pct: float
    base_date: date  # karşılaştırılan önceki kapanışın tarihi
    last_date: date  # son barın tarihi (veri tarihi)
    last_close: float


def daily_bars(result: dict) -> list[tuple[date, float]]:
    """chart.result[0] → [(borsa yerel tarihi, kapanış)], tarih başına SON değer, sıralı."""
    try:
        ts = result.get("timestamp") or []
        closes = result["indicators"]["quote"][0].get("close") or []
    except (KeyError, IndexError, TypeError, AttributeError):
        return []
    offset = int((result.get("meta") or {}).get("gmtoffset") or 0)
    tz = timezone(timedelta(seconds=offset))
    by_day: dict[date, float] = {}
    for t, c in zip(ts, closes):
        if t is None or not is_number(c):  # NaN/None bar atlanır
            continue
        try:
            d = datetime.fromtimestamp(int(t), tz=tz).date()
        except (TypeError, ValueError, OverflowError, OSError):
            continue
        by_day[d] = float(c)
    return sorted(by_day.items())


def period_change(bars: list[tuple[date, float]], period: str = "1d") -> PeriodChange | None:
    """``1d``: son kapanış / bir önceki işlem günü kapanışı. ``1w``: son kapanış / son barın haftasından
    ÖNCEKİ son işlem gününün kapanışı (hafta pazartesi başlar). Yeterli bar yoksa None."""
    if len(bars) < 2:
        return None
    last_d, last_c = bars[-1]
    if period == "1d":
        base_d, base_c = bars[-2]
    elif period == "1w":
        monday = last_d - timedelta(days=last_d.weekday())
        prior = [b for b in bars if b[0] < monday]
        if not prior:
            return None
        base_d, base_c = prior[-1]
    else:
        raise ValueError(f"bilinmeyen dönem: {period}")
    if not base_c:
        return None
    return PeriodChange((last_c - base_c) / base_c * 100.0, base_d, last_d, last_c)


def _price_day_rows(result: dict) -> tuple[date, list[tuple[date, object, object]]] | None:
    """(son işlemin borsa yerel günü, [(bar günü, kapanış, açılış)]); son işlem zamanı yoksa None."""
    meta = result.get("meta") if isinstance(result, dict) else None
    if not isinstance(meta, dict) or not is_number(meta.get("regularMarketTime")):
        return None
    tz = timezone(timedelta(seconds=int(meta.get("gmtoffset") or 0)))
    try:
        price_day = datetime.fromtimestamp(int(meta["regularMarketTime"]), tz=tz).date()
        quote = ((result.get("indicators") or {}).get("quote") or [{}])[0] or {}
    except (TypeError, ValueError, OverflowError, OSError, IndexError, AttributeError):
        return None
    ts = result.get("timestamp") or []
    closes, opens = quote.get("close") or [], quote.get("open") or []
    rows: list[tuple[date, object, object]] = []
    for i, t in enumerate(ts):
        try:
            day = datetime.fromtimestamp(int(t), tz=tz).date()
        except (TypeError, ValueError, OverflowError, OSError):
            continue
        rows.append((day, closes[i] if i < len(closes) else None, opens[i] if i < len(opens) else None))
    return price_day, rows


def bar_trace(result: dict, n: int = 5) -> tuple[date | None, list[tuple[date, float | None]]]:
    """Teşhis için: (son işlemin günü, son ``n`` barın [(gün, kapanış ya da None)]). Hesap yapmaz."""
    parsed = _price_day_rows(result)
    if parsed is None:
        return None, []
    price_day, rows = parsed
    return price_day, [(d, float(c) if is_number(c) else None) for d, c, _o in rows[-n:]]  # type: ignore[arg-type]


def previous_weekday(day: date) -> date:
    """Bir önceki hafta içi günü (resmî tatil bilinmez; yalnız hafta sonu atlanır)."""
    d = day - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def previous_session_close(result: dict) -> tuple[date, float] | None:
    """Son işlemin gününden ÖNCEKİ son seansın (tarihi, kapanışı); bilinmiyorsa None.

    Sıradaki konuma (``closes[-2]``) güvenilmez: bugünün barı henüz yokken son dolu bar DÜNDÜR, dünün barı boşken
    sondan ikinci dolu bar İKİ seans öncesidir. Önceki seans, son işlem gününden önceki en yeni bardır; o barın
    kapanışı boşsa taban bilinmez (daha eski bir kapanışa kayılmaz). Tatil günlerinin barı hiç yoktur, boşluk sayılmaz.
    """
    parsed = _price_day_rows(result)
    if parsed is None:
        return None
    price_day, rows = parsed
    prior: dict[date, float | None] = {}
    for day, close, _open in rows:
        if day >= price_day:
            continue
        if is_number(close):
            prior[day] = float(close)  # type: ignore[arg-type]
        else:
            prior.setdefault(day, None)
    if not prior:
        return None
    day = max(prior)
    close = prior[day]
    return (day, close) if close is not None and close > 0 else None


def session_open(result: dict) -> float | None:
    """Son işlem gününün kendi barındaki açılış; o günün barı yoksa None (önceki günün açılışı KONMAZ)."""
    parsed = _price_day_rows(result)
    if parsed is None:
        return None
    price_day, rows = parsed
    opens = [float(o) for day, _c, o in rows if day == price_day and is_number(o)]  # type: ignore[arg-type]
    return opens[0] if opens else None


def traded_in_chart(result: dict, price_ts: object) -> bool:
    """Son fiyat, yanıttaki grafik gününde mi oluştu.

    ``chartPreviousClose`` grafik gününden ÖNCEKİ kapanıştır. Tatilde o günün barı yoktur (ya da hepsi boştur) ve
    ``regularMarketPrice`` zaten o önceki kapanıştır: fark kendisiyle kıyastan 0 çıkar, günlük değişim değildir.
    """
    closes = ((result.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
    traded = [t for t, c in zip(result.get("timestamp") or [], closes) if is_number(c)]
    return bool(traded) and (not is_number(price_ts) or price_ts >= traded[0])


def session_info(meta: dict, now: datetime | None = None) -> tuple[datetime | None, bool | None]:
    """(son işlem zamanı TR, seans şu an açık mı). Alan yoksa ilgili değer None."""
    as_of = from_epoch(meta.get("regularMarketTime")) if isinstance(meta, dict) else None
    regular = ((meta or {}).get("currentTradingPeriod") or {}).get("regular") or {}
    start, end = regular.get("start"), regular.get("end")
    is_open: bool | None = None
    if isinstance(start, (int, float)) and isinstance(end, (int, float)):
        now_ts = (now or datetime.now(timezone.utc)).timestamp()
        is_open = start <= now_ts < end
    return as_of, is_open
