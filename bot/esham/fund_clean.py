"""Fon listesi temizliği (bot tarafı): web'in liste, kategori ve fon sayfasında uyguladığı kuralın Python karşılığı.

Neden burada da var: TEFAS'ın toplu getiri tablosundaki bazı getiriler gerçek değildir. Birim fiyat serisi tek adımda
kat kat sıçrayan fonlarda (ör. para piyasası fonunda 0,616952 → 0,004635) tablo -%99 yazar. Web bu getirileri göstermez
(``web/src/lib/funds.ts``: ``cleanFundRows``); bot ise kategori medyanını ham tablodan hesaplıyordu, yani sitede
gösterilmeyen sayılar medyana giriyordu. Kategori medyanı artık bu modülden geçen satırlardan hesaplanır
(``jobs/publish_funds.clean_category_medians``).

Kural (web ile AYNI; biri değişirse diğeri ve ortak vektörler birlikte değişir):
  1. Ayrıntıya uydurma: ayrıntı dosyası olan fonda liste satırı ile ayrıntı dosyasının getirisi 1 yıla kadarki bir
     dönemde ``ROW_DETAIL_MAX_GAP`` yüzde puanından fazla ayrışıyorsa satıra ayrıntıdaki getiriler yazılır.
  2. Kırık seri: ardışık iki birim fiyatın oranı [``PRICE_BREAK_LOW``, ``PRICE_BREAK_HIGH``] dışındaysa adım kırılmadır.
     Ayrıntı dosyası olan fonda günlük fiyat serisine, olmayanda aylık seriden türeyen birim fiyata (büyüklük ÷ pay)
     bakılır. Son kırılmayı içine alan dönemlerin getirisi boşaltılır; veri günü bilinmiyorsa tüm dönemler.

Eşitlik denetimi: ``web/src/lib/fund-clean-vectors.json`` ortak vektörleri iki tarafta da koşar
(``bot/tests/test_fund_clean.py``, ``web/src/lib/funds.test.mjs``). Saf modüldür: ağ ve dosya erişimi yoktur.
"""
from __future__ import annotations

import calendar
import math
import re
from typing import Any, Callable, Iterable

#: Ardışık iki birim fiyatın oranı bu aralığın dışındaysa adım "kırılma" sayılır (funds.ts ile aynı değerler).
PRICE_BREAK_LOW = 0.5
PRICE_BREAK_HIGH = 2
#: 1 yıla kadarki bir dönemde satır ile ayrıntı getirisi arasındaki mutlak fark (yüzde puanı) bunu aşarsa satır ayrıntıya uydurulur.
ROW_DETAIL_MAX_GAP = 25

_PERIOD_MONTHS = {"1m": 1, "3m": 3, "6m": 6, "1y": 12, "3y": 36, "5y": 60}
#: (satır alanı, ayrıntı dosyasındaki dönem anahtarı)
_ROW_PERIODS = (("r1m", "1m"), ("r3m", "3m"), ("r6m", "6m"), ("ytd", "ytd"), ("r1y", "1y"), ("r3y", "3y"), ("r5y", "5y"))
#: Ayrışma ölçülen dönemler: 3 ve 5 yıllık getiriler yüzlerce puan olduğundan mutlak fark orada ölçüt değildir.
_GAP_PERIODS = _ROW_PERIODS[:5]
_ISO_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


def _num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _is_break(prev: float, nxt: float) -> bool:
    return prev > 0 and nxt > 0 and (nxt / prev < PRICE_BREAK_LOW or nxt / prev > PRICE_BREAK_HIGH)


def last_price_break(prices: Iterable[Any] | None) -> str | None:
    """Serideki SON kırılmanın tarihi (kırılmadan sonraki ilk noktanın günü); yoksa ``None``. Geçersiz nokta atlanır."""
    prev: float | None = None
    at: str | None = None
    for p in prices if isinstance(prices, (list, tuple)) else ():
        if not isinstance(p, (list, tuple)) or len(p) < 2 or not isinstance(p[0], str) or not _num(p[1]):
            continue
        if not math.isfinite(p[1]) or p[1] <= 0:
            continue
        if prev is not None and _is_break(prev, p[1]):
            at = p[0]
        prev = p[1]
    return at


def last_implied_price_break(dates: list[str], aum: list[Any] | None, shares: list[Any] | None) -> str | None:
    """Günlük serisi olmayan fon için aynı ölçüt, aylık seriden: birim fiyat = büyüklük ÷ pay. Eksik ay atlanır."""
    pts: list[tuple[str, float]] = []
    for i, d in enumerate(dates):
        a = aum[i] if isinstance(aum, list) and i < len(aum) else None
        s = shares[i] if isinstance(shares, list) and i < len(shares) else None
        if _num(a) and _num(s) and a > 0 and s > 0:
            pts.append((d, a / s))
    return last_price_break(pts)


def _period_start(as_of: str, key: str) -> str:
    """Dönemin başlangıç günü: ``as_of``'tan geriye; yılbaşından beri için önceki yılın son günü."""
    y, m, d = int(as_of[:4]), int(as_of[5:7]), int(as_of[8:10])
    if key == "ytd":
        return f"{y - 1}-12-31"
    ty, tm0 = divmod(y * 12 + (m - 1) - _PERIOD_MONTHS[key], 12)
    last = calendar.monthrange(ty, tm0 + 1)[1]
    return f"{ty:04d}-{tm0 + 1:02d}-{min(d, last):02d}"


def period_broken(as_of: str | None, key: str, break_date: str | None) -> bool:
    """Kırılma bu dönemin içinde mi (dönem başından sonra)? Veri günü bilinmiyorsa dönem güvenilmez sayılır."""
    if not break_date:
        return False
    if not as_of or not _ISO_DAY.match(as_of):
        return True
    return break_date > _period_start(as_of[:10], key)


def blank_broken_row(row: dict[str, Any], break_date: str | None) -> dict[str, Any]:
    """Kırılmayı içeren dönemlerin getirisi ve (1 yıl kırıksa) reel getiri, risk ölçüleri ve kategori sırası boşaltılır."""
    if not break_date:
        return row
    out = dict(row)
    as_of = row.get("as_of")
    for rk, pk in _ROW_PERIODS:
        if period_broken(as_of, pk, break_date):
            out[rk] = None
    if period_broken(as_of, "1y", break_date):
        out.update(real_1y=None, vol=None, mdd=None, sharpe=None, rank=None, rank_of=None)
    if as_of and break_date >= as_of[:10]:
        out["daily"] = None  # son adımın kendisi kırılma
    return out


def row_detail_fix(row: dict[str, Any], detail: dict[str, Any]) -> dict[str, Any] | None:
    """Satır ayrıntıdan büyük ayrışıyorsa satıra yazılacak alanlar (ayrıntı dosyasındaki değerler); ayrışmıyorsa ``None``."""
    returns = detail.get("returns") or {}
    apart = any(
        _num(row.get(rk)) and _num(returns.get(dk)) and abs(row[rk] - returns[dk]) > ROW_DETAIL_MAX_GAP
        for rk, dk in _GAP_PERIODS
    )
    if not apart:
        return None
    # Kategori sırası uydurulmaz: evren satırındaki sıra zaten temiz getirilerden hesaplanır (publish_funds.clean_view);
    # ayrıntı dosyasındaki sıra o dosyanın yazıldığı günün kopyasıdır.
    fix: dict[str, Any] = {"real_1y": detail.get("real_1y")}
    for rk, dk in _ROW_PERIODS:
        fix[rk] = returns.get(dk)
    return fix


def build_cleanup(
    rows: Iterable[dict[str, Any]],
    detail_of: Callable[[str], dict[str, Any] | None],
    series: dict[str, Any] | None,
) -> dict[str, dict[str, Any]]:
    """Temizliğin girdisi: ``{"breaks": {kod: son kırılma günü}, "fixes": {kod: ayrıntıdan alınan getiri alanları}}``.

    ``detail_of(kod)``: fonun ayrıntı dosyası (yalnız ``detail: true`` satırlar için sorulur; okunamıyorsa ``None``).
    ``series``: aylık seri belgesi (``funds-series.json``); ayrıntı dosyası olmayan fonlar için."""
    series = series if isinstance(series, dict) else {}
    s_funds = series.get("funds") if isinstance(series.get("funds"), dict) else {}
    s_dates = series.get("dates")
    out: dict[str, dict[str, Any]] = {"breaks": {}, "fixes": {}}
    for f in rows:
        code = f["code"]
        detail = detail_of(code) if f.get("detail") is True else None
        if not isinstance(detail, dict):
            detail = None
        s = s_funds.get(code)
        at: str | None = None
        if detail is not None:
            at = last_price_break(detail.get("prices"))
        elif s and isinstance(s_dates, list):
            at = last_implied_price_break(s_dates, s.get("aum"), s.get("shares"))
        if at:
            out["breaks"][code] = at
        fix = row_detail_fix(f, detail) if detail is not None else None
        if fix:
            out["fixes"][code] = fix
    return out


def clean_fund_rows(rows: Iterable[dict[str, Any]], cleanup: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Önce ayrıntıya uydurma (``fixes``), sonra kırık seri boşaltması (``breaks``). Girdi satırları değiştirilmez."""
    breaks, fixes = cleanup["breaks"], cleanup["fixes"]
    return [blank_broken_row({**f, **fixes[f["code"]]} if f["code"] in fixes else f, breaks.get(f["code"])) for f in rows]
