"""Fintables tarzı finansal oran motoru — saf fonksiyonlar, ağ yok.

Girdi: normalize edilmiş dönem listesi (``Period``) + fiyat/piyasa değeri.
Çıktı: oran sözlüğü (TTM), yıllık seri ve büyüme.

Kurallar
--------
- Payda 0/None/negatif anlamsızsa oran ``None`` döner (UI "—" gösterir), asla 0 değil.
- Akım kalemleri (gelir tablosu/nakit akışı) TTM = birbirini izleyen son 4 çeyreğin toplamı. TTM kurulamayan kalem yalnızca
  en son raporlanmış olması gereken mali yıldan alınır (``annual_cutoff``); daha eskisi None. Her akım kaleminin dayandığı
  dönem ``_periods``'ta kayıtlıdır; girdileri farklı dönemlere dayanan oran, girdilerinin TAMAMI aynı mali yılın satırında
  varsa o yıldan hesaplanır (yıllık etiketli), yoksa None döner (``fiscal_year_row``).
  Stok kalemleri (bilanço) son dönem sonu değeridir.
- Finansal şirketlerde (banka/sigorta) FAVÖK, FD, stok vb. anlamsızdır;
  yalnızca ``FINANCIAL_RATIO_KEYS`` hesaplanır.
"""
from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Any

from .formatting import today_tr

Period = dict[str, Any]  # {"date": "2025-12-31", "revenue": ..., ...}; eksik kalem = anahtar yok/None

FLOW_KEYS = (
    "revenue", "gross_profit", "ebit", "ebitda", "net_income",
    "interest_expense", "cfo", "capex", "cogs", "dividends_paid",
)
STOCK_KEYS = (
    "total_assets", "current_assets", "current_liabilities", "cash", "inventory",
    "receivables", "payables", "total_debt", "equity", "total_liabilities", "shares",
)
FINANCIAL_RATIO_KEYS = (
    "pe", "pb", "roe", "roa", "net_margin", "equity_to_assets",
    "dividend_yield", "market_cap", "payout_ratio",
)


def _num(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) else f  # NaN -> None


def div(a: Any, b: Any, *, positive_denominator: bool = False) -> float | None:
    """Güvenli bölme. ``positive_denominator`` True ise b <= 0 → None."""
    x, y = _num(a), _num(b)
    if x is None or y is None or y == 0:
        return None
    if positive_denominator and y < 0:
        return None
    return x / y


def pct(a: Any, b: Any) -> float | None:
    r = div(a, b)
    return None if r is None else round(r * 100, 2)


def _r(v: float | None, nd: int = 2) -> float | None:
    return None if v is None else round(v, nd)


#: Mali yıl raporu, dönem sonundan bu kadar gün sonra açıklanmış sayılır (web: ``stock-page.ts`` REPORT_LAG_DAYS ile aynı).
REPORT_LAG_DAYS = 75


def _month_index(day: Any) -> int | None:
    try:
        d = date.fromisoformat(str(day)[:10])
    except ValueError:
        return None
    return d.year * 12 + d.month


def consecutive_quarters(last4: list[Period]) -> bool:
    """Tam 4 dönem ve her biri bir öncekinden 3 ay sonra mı?"""
    months = [_month_index(p.get("date")) for p in last4]
    return len(months) == 4 and None not in months and all(b - a == 3 for a, b in zip(months, months[1:]))  # type: ignore[operator]


def annual_cutoff(annual: list[Period], today: date) -> str | None:
    """Şirketin kendi mali yıl sonuna göre, ``today`` itibarıyla açıklanmış olması gereken en son mali yılın bitişi.

    Yıl sonu ayı en yeni yıllık satırdan okunur (FENER/TSPOR: Mayıs). ``REPORT_LAG_DAYS`` dolmadan yeni yıl beklenmez:
    1 Ocak'ta bir önceki yıl hâlâ geçerlidir. Bundan eski yıllık satır kullanılmaz."""
    if not annual or _month_index(annual[-1].get("date")) is None:
        return None
    month = int(str(annual[-1]["date"])[5:7])
    for year in range(today.year, today.year - 3, -1):
        end = (date(year + month // 12, month % 12 + 1, 1)) - timedelta(days=1)  # ayın son günü
        if end + timedelta(days=REPORT_LAG_DAYS) <= today:
            return end.isoformat()
    return None


def ttm(quarters: list[Period], key: str) -> float | None:
    """Son 4 ARDIŞIK çeyreğin toplamı; çeyreklerden biri eksikse ya da arada boşluk varsa None."""
    last4 = quarters[-4:]
    if not consecutive_quarters(last4):
        return None
    vals = [_num(q.get(key)) for q in last4]
    if any(v is None for v in vals):
        return None
    return sum(vals)  # type: ignore[arg-type]


def latest(periods: list[Period], key: str) -> float | None:
    for p in reversed(periods):
        v = _num(p.get(key))
        if v is not None:
            return v
    return None


def build_ttm_snapshot(quarters: list[Period], annual: list[Period], today: date | None = None) -> dict[str, Any]:
    """TTM akım kalemleri + son bilanço. TTM kurulamayan kalem son raporlanmış mali yıla düşer; daha eskiye düşmez.

    ``_periods``: kalem → {"basis": "TTM" | "yillik", "period": dönem sonu}; değeri olmayan kalem yoktur.
    ``_fiscal_years``: kullanılabilir (``annual_cutoff``) yıllık satırlar; karışık dönemli oranın aynı yıldan kurulması için."""
    snap: dict[str, Any] = {}
    periods: dict[str, dict[str, str]] = {}
    cutoff = annual_cutoff(annual, today or today_tr())
    recent = [] if cutoff is None else [p for p in annual if str(p.get("date"))[:7] >= cutoff[:7]]
    for k in FLOW_KEYS:
        snap[k] = ttm(quarters, k)
        if snap[k] is not None:
            periods[k] = {"basis": "TTM", "period": quarters[-1]["date"]}
            continue
        row = next((p for p in reversed(recent) if _num(p.get(k)) is not None), None)
        if row is not None:
            snap[k] = _num(row[k])
            periods[k] = {"basis": "yillik", "period": row["date"]}
    src = quarters if quarters else annual
    for k in STOCK_KEYS:
        snap[k] = latest(src, k)
        if snap[k] is None:
            snap[k] = latest(annual, k)
    if snap.get("ebitda") is None and snap.get("ebit") is not None:
        snap["ebitda"] = snap["ebit"]  # amortisman bilinmiyorsa alt sınır; UI notu için ayrı bayrak
        snap["_ebitda_approx"] = 1.0
        periods["ebitda"] = periods["ebit"]
    snap["_periods"] = periods
    snap["_fiscal_years"] = recent
    snap["_basis"], snap["_period"] = headline_basis(periods)
    return snap


def headline_basis(periods: dict[str, dict[str, str]]) -> tuple[str | None, str | None]:
    """Hisse düzeyi (esas, dönem). "TTM" yalnızca net kâr VE hasılat gerçek TTM ise; ikisi de aynı mali yıldansa "yillik".
    Farklı dönemlere dayanıyorlarsa ya da yoklarsa tek bir esas söylenemez → (None, None)."""
    ni, rev = periods.get("net_income"), periods.get("revenue")
    have = [p for p in (ni, rev) if p]
    if len(have) == 2 and all(p["basis"] == "TTM" for p in have):
        return "TTM", have[0]["period"]
    if have and any(p["basis"] == "yillik" for p in have) and len({p["period"] for p in have}) == 1:
        return "yillik", have[0]["period"]
    return None, None


#: Oran → dayandığı akım kalemleri. Hem dönem uyumu denetimi hem yıllık etiketi buradan okunur; burada olmayan oran
#: (PD/DD, cari oran, temettü verimi...) akım kalemine dayanmaz.
RATIO_FLOWS: dict[str, tuple[str, ...]] = {
    "pe": ("net_income",), "roe": ("net_income",), "roa": ("net_income",), "net_margin": ("net_income", "revenue"),
    "ev_ebitda": ("ebitda",), "net_debt_ebitda": ("ebitda",), "ev_sales": ("revenue",), "p_sales": ("revenue",),
    "gross_margin": ("gross_profit", "revenue"), "ebit_margin": ("ebit", "revenue"), "ebitda_margin": ("ebitda", "revenue"),
    "roic": ("ebit",), "interest_coverage": ("ebit", "interest_expense"), "fcf": ("cfo", "capex"), "fcf_yield": ("cfo", "capex"),
    "asset_turnover": ("revenue",), "dso_days": ("revenue",),
    "payout_ratio": ("dividends_paid", "net_income"),
}


def ratio_flows(snap: dict[str, Any]) -> dict[str, tuple[str, ...]]:
    """``RATIO_FLOWS`` + satış maliyetine dayanan süreler (maliyet yoksa hasılat − brüt kâr kullanılır)."""
    cogs = ("cogs",) if snap.get("cogs") is not None else ("revenue", "gross_profit")
    return {**RATIO_FLOWS, "dio_days": cogs, "dpo_days": cogs, "cash_cycle_days": ("revenue", *cogs)}


def mixed_ratios(snap: dict[str, Any]) -> set[str]:
    """Girdileri farklı 12 aylık dönemlere dayanan oranlar (dönem kaydı olmayan snap'te boş)."""
    periods = snap.get("_periods") or {}
    return {k for k, flows in ratio_flows(snap).items() if len({periods[f]["period"] for f in flows if f in periods}) > 1}


def fiscal_snapshot(snap: dict[str, Any], row: Period) -> dict[str, Any]:
    """Akım kalemlerinin HEPSİ ``row`` mali yılından, bilanço kalemleri snap'ten (yıllık F/K ve ROE ile aynı kural: son bilanço/fiyat)."""
    out = {**{k: snap.get(k) for k in STOCK_KEYS}, **{k: _num(row.get(k)) for k in FLOW_KEYS}}
    if out["ebitda"] is None and snap.get("_ebitda_approx"):
        out["ebitda"] = out["ebit"]  # snap'teki FAVÖK yaklaşımıyla aynı; kalite bayrağı zaten yazılıyor
    return out


def fiscal_year_row(snap: dict[str, Any], key: str) -> Period | None:
    """``key`` oranının bütün akım girdilerini içeren en yeni kullanılabilir mali yıl satırı; yoksa None (girdiler yıllar arasında karıştırılmaz)."""
    for row in reversed(snap.get("_fiscal_years") or []):
        fy = fiscal_snapshot(snap, row)
        if all(fy.get(f) is not None for f in ratio_flows(fy)[key]):
            return row
    return None


def annual_ratios(snap: dict[str, Any], ratios: dict[str, float | None]) -> dict[str, str]:
    """Değeri olan ve yıllık tabloya dayanan oranlar → mali yıl sonu. Burada olmayan akım oranı gerçek TTM'dir.
    Karışık dönemli oranın değeri varsa ``fiscal_year_row``'dan hesaplanmıştır."""
    periods = snap.get("_periods") or {}
    mixed = mixed_ratios(snap)
    out: dict[str, str] = {}
    for k, flows in ratio_flows(snap).items():
        if ratios.get(k) is None:
            continue
        if k in mixed:
            row = fiscal_year_row(snap, k)
            if row is not None:
                out[k] = row["date"]
            continue
        used = [periods[f] for f in flows if f in periods]
        if any(p["basis"] == "yillik" for p in used):
            out[k] = used[0]["period"]
    return out


def compute_ratios(
    snap: dict[str, Any],
    *,
    price: float | None,
    market_cap: float | None,
    dividend_per_share_ttm: float | None = None,
    financial: bool = False,
) -> dict[str, float | None]:
    """TTM anlık görüntüsünden oran seti. Tutarlar TL, oranlar x veya %.

    Girdileri farklı dönemlere dayanan oran TTM kalemlerinden HESAPLANMAZ: bütün girdileri aynı mali yılda varsa o yıldan
    kurulur (``annual_ratios``'ta yılıyla yer alır), yoksa None."""
    kw: dict[str, Any] = {"price": price, "market_cap": market_cap, "dividend_per_share_ttm": dividend_per_share_ttm, "financial": financial}
    out = _raw_ratios(snap, **kw)
    for k in mixed_ratios(snap) & out.keys():
        row = fiscal_year_row(snap, k)
        out[k] = None if row is None else _raw_ratios(fiscal_snapshot(snap, row), **kw)[k]
    return out


def _raw_ratios(
    s: dict[str, Any],
    *,
    price: float | None,
    market_cap: float | None,
    dividend_per_share_ttm: float | None,
    financial: bool,
) -> dict[str, float | None]:
    """Verilen kalemlerden oran seti; dönem uyumunu denetlemez (bkz. ``compute_ratios``)."""
    mcap = _num(market_cap)
    if mcap is None and price and s.get("shares"):
        mcap = price * s["shares"]  # type: ignore[operator]

    debt = s.get("total_debt")
    cash = s.get("cash")
    net_debt = None if debt is None or cash is None else debt - cash
    ev = None if mcap is None or net_debt is None else mcap + net_debt

    out: dict[str, float | None] = {
        "market_cap": _r(mcap, 0),
        "pe": _r(div(mcap, s.get("net_income"), positive_denominator=True)),
        "pb": _r(div(mcap, s.get("equity"), positive_denominator=True)),
        "roe": pct(s.get("net_income"), s.get("equity")) if (s.get("equity") or 0) > 0 else None,
        "roa": pct(s.get("net_income"), s.get("total_assets")),
        "net_margin": pct(s.get("net_income"), s.get("revenue")),
        "equity_to_assets": pct(s.get("equity"), s.get("total_assets")),
        "dividend_yield": pct(dividend_per_share_ttm, price) if price else None,
        "payout_ratio": _payout(s),
    }
    if financial:
        return {k: out.get(k) for k in FINANCIAL_RATIO_KEYS}

    ebitda = s.get("ebitda")
    out.update({
        "enterprise_value": _r(ev, 0),
        "net_debt": _r(net_debt, 0),
        "ev_ebitda": _r(div(ev, ebitda, positive_denominator=True)),
        "ev_sales": _r(div(ev, s.get("revenue"), positive_denominator=True)),
        "p_sales": _r(div(mcap, s.get("revenue"), positive_denominator=True)),
        "gross_margin": pct(s.get("gross_profit"), s.get("revenue")),
        "ebit_margin": pct(s.get("ebit"), s.get("revenue")),
        "ebitda_margin": pct(ebitda, s.get("revenue")),
        "roic": _roic(s),
        "net_debt_ebitda": _r(div(net_debt, ebitda, positive_denominator=True)),
        "debt_to_equity": _r(div(debt, s.get("equity"), positive_denominator=True)),
        "interest_coverage": _r(div(s.get("ebit"), abs(s["interest_expense"]) if s.get("interest_expense") else None)),
        "current_ratio": _r(div(s.get("current_assets"), s.get("current_liabilities"), positive_denominator=True)),
        "quick_ratio": _r(div(
            None if s.get("current_assets") is None else s["current_assets"] - (s.get("inventory") or 0),  # type: ignore[operator]
            s.get("current_liabilities"), positive_denominator=True)),
        "fcf": _fcf(s),
        "fcf_yield": pct(_fcf(s), mcap) if mcap else None,
        "asset_turnover": _r(div(s.get("revenue"), s.get("total_assets"), positive_denominator=True)),
    })
    cogs = s.get("cogs") if s.get("cogs") is not None else (
        None if s.get("revenue") is None or s.get("gross_profit") is None else s["revenue"] - s["gross_profit"])  # type: ignore[operator]
    out["dso_days"] = _r(_days(s.get("receivables"), s.get("revenue")), 0)
    out["dio_days"] = _r(_days(s.get("inventory"), cogs), 0)
    out["dpo_days"] = _r(_days(s.get("payables"), cogs), 0)
    if None not in (out["dso_days"], out["dio_days"], out["dpo_days"]):
        out["cash_cycle_days"] = out["dso_days"] + out["dio_days"] - out["dpo_days"]  # type: ignore[operator]
    else:
        out["cash_cycle_days"] = None
    return out


def _days(balance: float | None, flow: float | None) -> float | None:
    r = div(balance, flow, positive_denominator=True)
    return None if r is None else r * 365


def _payout(s: dict[str, Any]) -> float | None:
    """|Ödenen temettü| ÷ net kâr (%). Zararda tanımsız; temettü kalemi boşsa None (boş ≠ 0)."""
    paid, ni = s.get("dividends_paid"), s.get("net_income")
    return None if paid is None or ni is None or ni <= 0 else pct(abs(paid), ni)


def _fcf(s: dict[str, float | None]) -> float | None:
    cfo, capex = s.get("cfo"), s.get("capex")
    if cfo is None or capex is None:
        return None
    return round(cfo - abs(capex), 0)  # capex işareti kaynağa göre değişir → mutlak değer


def _roic(s: dict[str, float | None]) -> float | None:
    """NOPAT / yatırılan sermaye; vergi oranı sabit %25 (TR kurumlar vergisi)."""
    ebit, eq, debt, cash = s.get("ebit"), s.get("equity"), s.get("total_debt"), s.get("cash")
    if None in (ebit, eq, debt, cash):
        return None
    invested = eq + debt - cash  # type: ignore[operator]
    if invested <= 0:
        return None
    return pct(ebit * 0.75, invested)  # type: ignore[operator]


def growth(cur: Any, prev: Any) -> float | None:
    """Büyüme %. Önceki dönem <= 0 ise tanımsız (işaret değişimi yanıltıcı) → None."""
    c, p = _num(cur), _num(prev)
    if c is None or p is None or p <= 0:
        return None
    return round((c / p - 1) * 100, 2)


def cagr(first: Any, last: Any, years: float) -> float | None:
    f, l = _num(first), _num(last)
    if f is None or l is None or f <= 0 or l <= 0 or years <= 0:
        return None
    return round(((l / f) ** (1 / years) - 1) * 100, 2)


def growth_series(periods: list[Period], key: str, lag: int) -> list[dict[str, Any]]:
    """Her dönem için ``lag`` dönem öncesine göre büyüme (yıllık: lag=1, çeyreklik YoY: lag=4)."""
    out = []
    for i, p in enumerate(periods):
        prev = periods[i - lag].get(key) if i - lag >= 0 else None
        out.append({"date": p.get("date"), "value": _num(p.get(key)), "growth_pct": growth(p.get(key), prev)})
    return out


# Bu bayraklardan biri varsa hisse "şüpheli": ana sayfa liderlik tablolarından elenir.
SUSPECT_FLAGS = ("carpan_uc_deger", "temettu_verimi_uc", "roe_uc_deger", "pe_yahoo_farkli", "oran_asiri_deger")

#: Mutlak üst sınırlar (değerler DEĞİŞTİRİLMEZ; yalnızca satır `suspect` olur ve medyan/tarama/karşılaştırmadan düşer).
#: Sınırlar BIST'in tarihsel aralığının çok üstünde: net marj ±%500 (net kâr gelirin 5 katı: gelir kalemi anlamsız/çok küçük),
#: F/K 300 (net kâr neredeyse sıfır), FD/FAVÖK 200, PD/DD 50. Bunların altı sıradışı olsa da gerçek olabilir ve gösterilir.
MAX_ABS_NET_MARGIN, MAX_PE, MAX_EV_EBITDA, MAX_PB = 500.0, 300.0, 200.0, 50.0


def outlier_flags(
    ratios: dict[str, float | None],
    yahoo_ref: dict[str, float | None] | None,
    currency: str,
    financial: bool = False,
) -> list[str]:
    """Mutlak uç değerler + Yahoo'nun kendi F/K'sı ile çapraz kontrol.

    Yahoo F/K'sı yalnızca TL raporlayanlarda karşılaştırılır: dövizli raporlayanlarda Yahoo TL fiyatı
    ile USD/EUR defter değerini karıştırıyor (THYAO PD/DD 19), bizim kur uyumlu değerimiz doğru.
    """
    flags: list[str] = []
    pe, pb, roe, dy = ratios.get("pe"), ratios.get("pb"), ratios.get("roe"), ratios.get("dividend_yield")
    eve = ratios.get("ev_ebitda")
    if (pe is not None and pe < 2) or (pb is not None and pb < 0.15) or (eve is not None and eve < 1):
        flags.append("carpan_uc_deger")
    if dy is not None and dy > 15:
        flags.append("temettu_verimi_uc")
    if roe is not None and abs(roe) > 100:
        flags.append("roe_uc_deger")
    nm = ratios.get("net_margin")
    if ((nm is not None and abs(nm) > MAX_ABS_NET_MARGIN) or (pe is not None and pe > MAX_PE)
            or (eve is not None and eve > MAX_EV_EBITDA) or (pb is not None and pb > MAX_PB)):
        flags.append("oran_asiri_deger")
    ref_pe = (yahoo_ref or {}).get("pe")
    if currency == "TRY" and pe is not None and ref_pe and ref_pe > 0 and abs(pe / ref_pe - 1) > 0.35:
        flags.append("pe_yahoo_farkli")
    return flags


#: "Olağan dışı" kuralları: oranın KENDİSİNE üst sınır konmaz; PAYDA, şirketin ölçeğine göre anlam taşımayacak kadar küçük mü
#: diye bakılır (payda ÷ ölçek < eşik). Değer değiştirilmez ve silinmez; yalnızca işaretlenir, sıralama ve medyana girmez.
#: Net kâr, özkaynağın %1'inden az: 100 TL özkaynağa yılda 1 TL'den az kâr. Küçük bir kalem oranı katlarca oynatır (F/K, dağıtım).
MIN_NET_INCOME_TO_EQUITY = 0.01
#: FAVÖK, toplam varlıkların %0,5'inden az (evren medyanı ~%8). Hasılata bakılmaz: perakendede düşük marj olağandır.
MIN_EBITDA_TO_ASSETS = 0.005
#: Hasılat, toplam varlıkların %1'inden az (evren medyanı ~%47): holding/GYO'da satış geliri ana gelir kalemi değildir.
MIN_REVENUE_TO_ASSETS = 0.01
#: Faiz gideri, |FVÖK|'ün %1'inden az: fiilen faiz yükü yok ya da kaynak kalemi eksik. Borçla kıyaslanmaz: borcu sıfır olan
#: şirketlerin çoğunda ölçek kaybolur. (FVÖK oranın payı olduğundan bu eşik |oran| > 100 ile aynı kümeyi verir.)
MIN_INTEREST_TO_EBIT = 0.01

#: Oran → (pay, payda, ölçek, eşik).
UNUSUAL_RULES: dict[str, tuple[str, str, str, float]] = {
    "pe": ("market_cap", "net_income", "equity", MIN_NET_INCOME_TO_EQUITY),
    "payout_ratio": ("dividends_paid", "net_income", "equity", MIN_NET_INCOME_TO_EQUITY),
    "ev_ebitda": ("enterprise_value", "ebitda", "total_assets", MIN_EBITDA_TO_ASSETS),
    "net_debt_ebitda": ("net_debt", "ebitda", "total_assets", MIN_EBITDA_TO_ASSETS),
    "net_margin": ("net_income", "revenue", "total_assets", MIN_REVENUE_TO_ASSETS),
    "ebit_margin": ("ebit", "revenue", "total_assets", MIN_REVENUE_TO_ASSETS),
    "ebitda_margin": ("ebitda", "revenue", "total_assets", MIN_REVENUE_TO_ASSETS),
    "ev_sales": ("enterprise_value", "revenue", "total_assets", MIN_REVENUE_TO_ASSETS),
    "p_sales": ("market_cap", "revenue", "total_assets", MIN_REVENUE_TO_ASSETS),
    "interest_coverage": ("ebit", "interest_expense", "ebit", MIN_INTEREST_TO_EBIT),
}


def unusual_ratios(snap: dict[str, Any], ratios: dict[str, float | None]) -> dict[str, dict[str, Any]]:
    """Paydası çok küçük oranlar → {"reason", ham pay ve payda (raporlama para birimi)}. ``ratios`` değiştirilmez.

    ``ratios`` doğrudan ``compute_ratios`` çıktısı olmalı (piyasa değeri raporlama para biriminde). Kalemler oranın gerçekten
    hesaplandığı dönemden okunur (``fiscal_year_row``). Değeri olmayan ya da payı sıfır olan (oran 0) oran işaretlenmez; ölçek kalemi
    yoksa ya da ≤ 0 ise (negatif özkaynak) küçüklük söylenemez, işaretlenmez."""
    out: dict[str, dict[str, Any]] = {}
    mixed = mixed_ratios(snap)
    for key, (num_key, den_key, scale_key, floor) in UNUSUAL_RULES.items():
        if not ratios.get(key):
            continue
        row = fiscal_year_row(snap, key) if key in mixed else None
        items = snap if row is None else fiscal_snapshot(snap, row)
        den, scale = _num(items.get(den_key)), _num(items.get(scale_key))
        num = _num(items.get(num_key) if num_key in FLOW_KEYS else ratios.get(num_key))
        if scale_key == "ebit" and scale is not None:
            scale = abs(scale)
        if num is None or den is None or scale is None or scale <= 0 or abs(den) >= floor * scale:
            continue
        out[key] = {"reason": "payda-cok-kucuk", "numerator_item": num_key, "numerator": num, "denominator_item": den_key, "denominator": den}
    return out


def quarterly_history(quarters: list[Period]) -> list[dict[str, Any]]:
    """Çeyrek bazlı marj ve bilanço oranı serisi (grafikler için).

    Marjlar o çeyreğin kendi gelirine göre. ROE yıllıklandırılmış (çeyrek net kâr × 4 / özkaynak):
    yalnızca ~6-7 çeyrek veri olduğundan gerçek TTM-ROE serisi kurulamaz.
    Kaldıraç = toplam yükümlülük / toplam aktif (%); yükümlülük yoksa aktif − özkaynak.
    """
    out = []
    for p in quarters:
        assets, equity = _num(p.get("total_assets")), _num(p.get("equity"))
        liab = _num(p.get("total_liabilities"))
        if liab is None and assets is not None and equity is not None:
            liab = assets - equity
        ni = _num(p.get("net_income"))
        out.append({
            "date": p.get("date"),
            "gross_margin": pct(p.get("gross_profit"), p.get("revenue")),
            "ebitda_margin": pct(p.get("ebitda"), p.get("revenue")),
            "net_margin": pct(ni, p.get("revenue")),
            "current_ratio": _r(div(p.get("current_assets"), p.get("current_liabilities"), positive_denominator=True)),
            "leverage": pct(liab, assets) if (assets or 0) > 0 else None,
            "roe_annualized": pct(None if ni is None else ni * 4, equity) if (equity or 0) > 0 else None,
        })
    return out


def ratio_history(annual: list[Period]) -> list[dict[str, Any]]:
    """Yıllık dönem sonu bazında marj/ROE/ROA/borçluluk geçmişi (fiyatsız oranlar)."""
    hist = []
    for p in annual:
        debt, cash, ebitda = _num(p.get("total_debt")), _num(p.get("cash")), _num(p.get("ebitda"))
        nd = None if debt is None or cash is None else debt - cash
        hist.append({
            "date": p.get("date"),
            "gross_margin": pct(p.get("gross_profit"), p.get("revenue")),
            "ebitda_margin": pct(ebitda, p.get("revenue")),
            "net_margin": pct(p.get("net_income"), p.get("revenue")),
            "roe": pct(p.get("net_income"), p.get("equity")) if (_num(p.get("equity")) or 0) > 0 else None,
            "roa": pct(p.get("net_income"), p.get("total_assets")),
            "net_debt_ebitda": _r(div(nd, ebitda, positive_denominator=True)),
            "current_ratio": _r(div(p.get("current_assets"), p.get("current_liabilities"), positive_denominator=True)),
        })
    return hist
