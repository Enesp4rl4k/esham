"""Tüm evren için hisse başına finansal+oran JSON'u üretir.

Çıktılar (web/public/data/):
  universe.json            — evren + tarayıcı için özet oranlar
  stocks/<TICKER>.json     — TTM oranlar, yıllık/çeyreklik tablolar, büyüme, geçmiş, sektör medyanı
  prices/<TICKER>.json     — 5 yıllık haftalık kapanış [[tarih, fiyat], ...]
  stocks-nodata.json       — Yahoo'nun veri vermediği hisseler (sayfası yok; haftada bir yeniden denenir)

Koşu BÜTÇELİ ve DÖNENDİR: her koşu en eski satırdan başlar, süre/adet bütçesi bitince kalanları atlar (eski
``updated_at``'larıyla korunur; bayatlık/gizleme ``merge_universe_rows``'ta) ve atladıklarını yazar.
"""
from __future__ import annotations

import json
import os
import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from ..config import get_logger
from ..formatting import price_day, today_tr
from ..freshness import STOCK_ROW_STALE_HOURS
from .. import ratios as R
from ..kap_merge import choose_source, merge_statements
from ..sources.financials import SourceBlocked, dividend_ttm, fetch_financials, fx_to_try, is_rate_limited
from ..universe import load_universe

log = get_logger(__name__)

DATA_DIR = Path(__file__).resolve().parents[3] / "web" / "public" / "data"
MEDIAN_KEYS = ("pe", "pb", "ev_ebitda", "ev_sales", "p_sales", "net_debt_ebitda", "roe", "roic", "net_margin", "dividend_yield")
MIN_MEDIAN_N = 3  # bir sektörde bir anahtar için en az bu kadar değer yoksa medyan YOK (web: "sektör medyanı yok")
SCREENER_KEYS = ("market_cap", "pe", "pb", "ev_ebitda", "ev_sales", "p_sales", "roe", "roic", "net_margin", "dividend_yield", "net_debt_ebitda")


def _quality_flags(snap: dict, quarterly: list, annual: list, financial: bool, today: date | None = None) -> list[str]:
    flags: list[str] = []
    if snap.get("_basis") == "yillik":
        flags.append("ttm_yok_yillik_kullanildi")
    last = (quarterly or annual)[-1]["date"] if (quarterly or annual) else None
    if last and ((today or today_tr()) - date.fromisoformat(last)).days > 200:
        flags.append("bilanco_eski")
    # TTM gelir, aralık sonu yıllık gelirle uyuşmalı (TMS 29 / çeyrek kümülatif hatası tespiti)
    if quarterly and annual and len(quarterly) >= 4:
        q4 = quarterly[-4:]
        match = next((a for a in annual if a["date"] == q4[-1]["date"]), None)
        qsum, a_rev = R.ttm(quarterly, "revenue"), match.get("revenue") if match else None
        if qsum and a_rev and abs(qsum / a_rev - 1) > 0.05:
            flags.append("ceyreklik_toplam_yillikle_uyusmuyor")
    if snap.get("_ebitda_approx") and not financial:
        flags.append("favok_yaklasik_ebit")
    flags.append("enflasyon_muhasebesi_tms29_karsilastirma_dikkat")
    return flags


def _fetch_prices(ticker: str) -> list[list[Any]]:
    import yfinance as yf

    try:
        h = yf.Ticker(f"{ticker}.IS").history(period="5y", interval="1wk", auto_adjust=False, timeout=PRICE_TIMEOUT_SECONDS)
        return [[str(i.date()), round(float(c), 2)] for i, c in h["Close"].dropna().items()]
    except Exception as exc:
        if is_rate_limited(exc):
            raise SourceBlocked(f"Yahoo hız sınırı/engel (fiyat {ticker}): {exc}") from exc
        log.warning("Fiyat geçmişi alınamadı %s: %s", ticker, exc)
        return []


def _load_kap(ticker: str) -> dict[str, Any] | None:
    path = DATA_DIR / "kap" / f"{ticker}.json"
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    except (OSError, ValueError) as exc:
        log.warning("KAP dosyası okunamadı %s: %s", ticker, exc)
        return None


def build_stock(meta: dict[str, Any]) -> dict[str, Any] | None:
    ticker, financial = meta["ticker"], bool(meta["financial"])
    raw = fetch_financials(ticker)
    if not raw:
        log.warning("Veri yok, atlandı: %s", ticker)
        return None
    q, a = raw["quarterly"], raw["annual"]
    # Birincil kaynak: KAP (resmî IFRS/XBRL); koşullar sağlanmazsa Yahoo (bkz. kap_merge)
    fx_yahoo = fx_to_try(raw["currency"])
    kap_doc = _load_kap(ticker)
    source, source_note = choose_source(kap_doc, q, fx_yahoo)
    currency = raw["currency"]
    annual_source = "Yahoo"
    if source == "KAP" and kap_doc:
        q, a = merge_statements(kap_doc, q, a, raw["currency"])
        currency = kap_doc.get("currency") or "TRY"
        if a is not raw["annual"]:  # KAP yıllık serisi kısa kalırsa merge_statements Yahoo yıllığını korur
            annual_source = "KAP"
    snap = R.build_ttm_snapshot(q, a)
    as_of = (q or a)[-1]["date"]
    # Tablolar raporlama para biriminde (ör. THYAO USD); piyasa değeri TL.
    # Çarpanların tutarlı olması için piyasa değerini raporlama birimine çeviriyoruz.
    fx = fx_to_try(currency)
    mcap = raw["market_cap"]
    if currency != "TRY":
        if not fx or not mcap:
            log.warning("Kur/piyasa değeri yok, çarpanlar hesaplanamadı: %s (%s)", ticker, currency)
            mcap = None
        else:
            mcap = mcap / fx
    rat = R.compute_ratios(
        snap,
        price=raw["price"],
        market_cap=mcap,
        # Yahoo'da hiç temettü kaydı yoksa "0" demek yanıltıcı → None (UI "—")
        dividend_per_share_ttm=dividend_ttm(raw["dividends"], today_tr().isoformat()) if raw["dividends"] else None,
        financial=financial,
    )
    unusual = R.unusual_ratios(snap, rat)
    rat["market_cap"] = raw["market_cap"]  # gösterim/tarayıcı için her zaman TL
    quality = _quality_flags(snap, q, a, financial) + R.outlier_flags(rat, None if source == "KAP" else raw.get("yahoo_ref"), currency, financial)
    if source_note:
        quality.append(source_note)
    # Finansallar sekmesi tabloları için tüm normalize kalemler (eksik = null)
    keep = ("date",) + R.FLOW_KEYS + R.STOCK_KEYS
    return {
        "ticker": ticker,
        "name": meta["name"],
        "sector": meta["sector"],
        "financial": financial,
        "watch": bool(meta.get("watch")),  # Alt Pazar / Yakın İzleme / PÖİP: sayfa var, sektör medyanına girmez
        "market": meta.get("market"),
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "as_of": as_of,  # en yeni tablo satırı (bilanço kalemlerinin tarihi); akım rakamlarının dönemi: "period"
        **period_fields(snap, rat),
        "data_source": source,  # "KAP" | "Yahoo" — çeyreklik tablolar/TTM kaynağı (fiyat/piyasa değeri/temettü her zaman Yahoo)
        "annual_source": annual_source,  # yıllık tabloların kaynağı
        "currency": currency,  # tabloların para birimi
        "fx_to_try": fx,
        "price": raw["price"],  # her zaman TL
        "price_date": price_day(raw.get("price_time")) if raw["price"] else None,
        "ratios": rat,
        "unusual": unusual,  # paydası çok küçük oranlar (değer aynen durur) → ham pay/payda
        "ttm": {k: v for k, v in snap.items() if not k.startswith("_")},
        "growth": {
            "annual_revenue": R.growth_series(a, "revenue", 1),
            "annual_net_income": R.growth_series(a, "net_income", 1),
            "quarterly_revenue_yoy": R.growth_series(q, "revenue", 4),
            "quarterly_net_income_yoy": R.growth_series(q, "net_income", 4),
            "revenue_cagr_3y": R.cagr(a[-4].get("revenue"), a[-1].get("revenue"), 3) if len(a) >= 4 else None,
        },
        "history": R.ratio_history(a),
        "quarterly_history": R.quarterly_history(q),
        "annual": [{k: p.get(k) for k in keep} for p in a],
        "quarterly": [{k: p.get(k) for k in keep} for p in q],
        "quality": quality,
        "suspect": any(f in R.SUSPECT_FLAGS for f in quality),
    }


def period_fields(snap: dict[str, Any], ratios: dict[str, float | None]) -> dict[str, Any]:
    """Akım rakamlarının gerçekte dayandığı esas ve dönem (hisse düzeyi + kalem + oran bazında)."""
    return {
        "basis": snap["_basis"],  # "TTM" (net kâr ve hasılat gerçek son 12 ay) | "yillik" | None (karışık/veri yok)
        "period": snap["_period"],
        "flow_periods": snap["_periods"],
        "annual_ratios": R.annual_ratios(snap, ratios),  # yıllık tabloya dayanan oran → mali yıl sonu
    }


def row_period_fields(stock: dict[str, Any]) -> dict[str, Any]:
    """Evren satırına hisse dosyasından taşınan dönem alanları (alanı olmayan eski dosyada satıra da yazılmaz)."""
    if "annual_ratios" not in stock:
        return {}
    return {"basis": stock["basis"], "period": stock["period"],
            "annual_ratios": {k: v for k, v in stock["annual_ratios"].items() if k in SCREENER_KEYS}}


def row_unusual_fields(stock: dict[str, Any]) -> dict[str, Any]:
    """Evren satırına "olağan dışı" işaretli oranların adları (alanı olmayan eski dosyada satıra da yazılmaz)."""
    return {"unusual_ratios": [k for k in stock["unusual"] if k in SCREENER_KEYS]} if "unusual" in stock else {}


def eligible_for_median(row: dict[str, Any]) -> bool:
    """Sektör medyanına yalnızca taze, şüphesiz ve izleme-dışı satırlar girer."""
    return not (row.get("stale") or row.get("suspect") or row.get("watch"))


def sector_medians(rows: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    """Sektör → {anahtar: medyan}. Yalnızca ``eligible_for_median`` satırlar; bir anahtarda ≥3 değer yoksa o anahtar YOK
    (web "sektör medyanı yok" der). Yıllık tabloya dayanan oran (``annual_ratios``) son 12 aylık medyana, paydası çok
    küçük oran (``unusual_ratios``) hiçbir medyana girmez. Finansal satırlarda FAVÖK/FD vb. zaten hesaplanmaz (None) → medyana girmez."""
    by_sector: dict[str, dict[str, list[float]]] = {}
    for r in rows:
        if not eligible_for_median(r):
            continue
        skip = {*(r.get("annual_ratios") or {}), *(r.get("unusual_ratios") or [])}
        for k in MEDIAN_KEYS:
            v = None if k in skip else r.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                by_sector.setdefault(r["sector"], {}).setdefault(k, []).append(float(v))
    out = {
        sec: {k: round(statistics.median(vs), 2) for k, vs in d.items() if len(vs) >= MIN_MEDIAN_N}
        for sec, d in by_sector.items()
    }
    return {sec: d for sec, d in out.items() if d}


def _write(path: Path, obj: Any) -> None:
    """Atomik yazım (geçici dosya + replace): süreç ortasında kesilirse dosya yarım/bozuk kalmaz."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, path)


#: Son başarılı güncellemesi bu kadar saatten eski satır `stale: true` işaretlenir; bu kadar günden eskiyse gizlenir.
STALE_ROW_HOURS = STOCK_ROW_STALE_HOURS
HIDE_ROW_DAYS = 30


def merge_universe_rows(
    prev_rows: dict[str, Any],
    new_rows: dict[str, Any],
    universe_tickers: list[str],
    prev_stamp: str | None,
    now: datetime,
    partial: bool = False,
) -> tuple[dict[str, Any], list[str], list[str]]:
    """(birleşik satırlar, bu turda alınamayanlar, gizlenenler).

    Alınamayan hissenin son iyi satırı kendi ``updated_at``'ıyla korunur (satırda yoksa önceki dosya damgası);
    tarihi bilinmiyorsa satır taşınmaz. ``partial``: yalnızca bir alt küme istendiyse kalan hisseler "alınamadı"
    sayılmaz, olduğu gibi kalır.
    """
    merged: dict[str, Any] = {}
    failed: list[str] = []
    hidden: list[str] = []
    for t, row in prev_rows.items():
        if t in new_rows:
            continue
        stamp = row.get("updated_at") or prev_stamp
        try:
            age = now - datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            hidden.append(t)  # tarihsiz eski satır taze gibi sunulmaz
            continue
        if age > timedelta(days=HIDE_ROW_DAYS):
            hidden.append(t)
            continue
        carried = {**{k: v for k, v in row.items() if k != "stale"}, "updated_at": stamp}  # eşik değişince eski "stale" taşınmaz
        if age > timedelta(hours=STALE_ROW_HOURS):
            carried["stale"] = True
        merged[t] = carried
        if not partial and t in universe_tickers:
            failed.append(t)
    merged.update(new_rows)
    if not partial:  # evrende olup hiç satırı olmayan (ilk kez alınamayan) hisseler de raporlanır
        failed.extend(t for t in universe_tickers if t not in merged and t not in failed)
    return merged, failed, hidden


#: Verisi alınamayan (Yahoo .IS boş döndü) ve hiç satırı olmayan hisseler: sayfa YOK; en çok haftada bir yeniden denenir.
NODATA_PATH = DATA_DIR / "stocks-nodata.json"
NODATA_RETRY_DAYS = 7
NODATA_REASON = "Yahoo Finance (.IS) finansal tablo/özet döndürmedi"
#: Yayınlanmış ama bu turda alınamayan hisse: sonraki ``FAIL_BACKOFF_DAYS`` gün boyunca sıraya girmez (her koşuda bir slot yemesin).
FAIL_BACKOFF_DAYS = 3
#: Sonuçlar bu kadar hissede bir diske yazılır (adım zaman aşımında/çökmede o ana kadar alınanlar kaybolmaz).
BATCH_SIZE = 30
#: Zamanlanmış CI adımı `stocks --workers 3` (bayraksız) çalıştırır; adım 22 dk: 11 dk kap-financials + bu koşu. Varsayılan bütçe
#: 7 dk (yeni hisseye başlama süresi); en kötü durumda sürüp giden tek hisse + parti yazımı eklenir, adım sınırının çok altında kalır.
DEFAULT_BUDGET_SECONDS = 420.0
#: Ölçüm (6 Ara 2026, yerel, workers 3): ~0,85 sn/hisse. 400 hisse/koşu ≈ 6 dk; 626 hisse ≈ 2 koşuda bir tur (en yaşlı satır
#: kaçırılmış bir koşu dahil ≤ 120 sa; eşik 192 sa) ve Yahoo'ya yük ~560 hisse/koşudan düşük (o hızda 401 engeli görüldü).
DEFAULT_MAX_TICKERS = 400
#: yfinance'in fiyat çağrısı için açık zaman aşımı (sn). Finansal tablo/info çağrılarında yfinance çağrı başı zaman aşımı sunmaz;
#: o yüzden toplam süre bütçesi + parti yazımı koruma sağlar.
PRICE_TIMEOUT_SECONDS = 15


def load_nodata(path: Path | None = None) -> dict[str, dict[str, Any]]:
    path = path or NODATA_PATH
    try:
        doc = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        rows = doc.get("tickers", {})
        return {str(t): dict(v) for t, v in rows.items() if isinstance(v, dict)}
    except (OSError, ValueError, AttributeError) as exc:
        log.warning("Veri-yok listesi okunamadı, boş sayıldı: %s", exc)
        return {}


def save_nodata(nodata: dict[str, dict[str, Any]], now: datetime, path: Path | None = None) -> None:
    _write(path or NODATA_PATH, {
        "updated_at": now.isoformat(timespec="seconds"),
        "retry_days": NODATA_RETRY_DAYS,
        "note": "Yahoo'nun veri vermediği hisseler: sayfa üretilmez, en çok haftada bir yeniden denenir "
                "(retry_now: sonraki koşuda hemen yeniden denenir).",
        "tickers": dict(sorted(nodata.items())),
    })


def _parse_ts(v: Any) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def in_fail_backoff(row: dict[str, Any] | None, now: datetime) -> bool:
    d = _parse_ts((row or {}).get("last_fail"))
    return d is not None and now - d < timedelta(days=FAIL_BACKOFF_DAYS)


def order_for_refresh(
    universe: list[dict[str, Any]],
    prev_rows: dict[str, Any],
    nodata: dict[str, dict[str, Any]],
    now: datetime,
) -> tuple[list[dict[str, Any]], list[str]]:
    """(en eskiden en yeniye sıralı yenilenecekler, bekleme/geri çekilme süresindeki hisseler).

    Anahtar: satırın ``updated_at``'ı; hiç satırı olmayan hisse en eskidir. Veri-yok listesindeki hisse ``NODATA_RETRY_DAYS``
    dolmadan (``retry_now`` yoksa) sıraya girmez. Yayınlanmış ama yakın zamanda alınamamış hisse ``FAIL_BACKOFF_DAYS`` boyunca
    sıraya girmez: her koşuda hep başarısız olan hisse bir slotu işgal edip başkalarını aç bırakmaz."""
    cooling: list[str] = []
    keyed: list[tuple[str, str, dict[str, Any]]] = []
    for u in universe:
        t = str(u["ticker"])
        nd = nodata.get(t)
        if nd and t not in prev_rows:
            if nd.get("retry_now"):
                keyed.append(("", t, u))
                continue
            last = _parse_ts(nd.get("last_try"))
            if last is not None and now - last < timedelta(days=NODATA_RETRY_DAYS):
                cooling.append(t)
                continue
            keyed.append((nd.get("last_try") or "", t, u))
            continue
        row = prev_rows.get(t)
        if in_fail_backoff(row, now):
            cooling.append(t)
            continue
        keyed.append(((row or {}).get("updated_at") or "", t, u))
    keyed.sort(key=lambda x: (x[0], x[1]))
    return [u for _s, _t, u in keyed], cooling


@dataclass
class RunReport:
    attempted: int = 0
    refreshed: int = 0
    no_data: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    cooling: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    blocked: str | None = None
    seconds: float = 0.0


last_report = RunReport()


def run_stocks(
    tickers: list[str] | None = None,
    workers: int = 4,
    with_prices: bool = True,
    max_tickers: int | None = None,
    budget_seconds: float | None = None,
) -> int:
    """Bütçeli, dönen, KADEMELİ yazan yenileme. ``tickers`` verilirse yalnızca onlar (bütçe yalnızca açıkça verilirse).

    Hisseler ``BATCH_SIZE``'lık partilerle işlenir; her parti sonunda hisse/fiyat dosyaları ve universe.json (atomik yazım) güncellenir.
    Adım zaman aşımı/çökme o ana kadarki ilerlemeyi kaybettirmez. Ulaşılamayan satırlar eski ``updated_at``'larıyla kalır."""
    global last_report
    t0 = time.monotonic()
    universe = load_universe()
    now = datetime.now(timezone.utc)
    uni_path = DATA_DIR / "universe.json"
    prev_rows: dict[str, Any] = {}
    prev_stamp: str | None = None
    if uni_path.exists():
        try:
            prev = json.loads(uni_path.read_text(encoding="utf-8"))
            prev_stamp = prev.get("updated_at")
            prev_rows = {r["ticker"]: r for r in prev.get("stocks", [])}
        except (OSError, ValueError, KeyError) as exc:
            log.warning("Önceki universe.json okunamadı, birleştirme yapılmadı: %s", exc)
    all_tickers = [str(u["ticker"]) for u in universe]
    in_universe = set(all_tickers)
    nodata = load_nodata()
    pruned = [t for t in nodata if t not in in_universe]
    for t in pruned:  # evrenden çıkmış hisse veri-yok listesinde kalmaz
        del nodata[t]
    report = last_report = RunReport()

    if tickers:
        want = {t.upper() for t in tickers}
        todo = [u for u in universe if u["ticker"] in want]
    else:
        todo, report.cooling = order_for_refresh(universe, prev_rows, nodata, now)
        if budget_seconds is None:
            budget_seconds = DEFAULT_BUDGET_SECONDS
        if max_tickers is None:
            max_tickers = DEFAULT_MAX_TICKERS
    if max_tickers is not None and max_tickers < len(todo):
        report.skipped = [str(u["ticker"]) for u in todo[max_tickers:]]
        todo = todo[:max_tickers]
    deadline = None if not budget_seconds else t0 + budget_seconds
    stop = threading.Event()
    meta_by = {str(u["ticker"]): u for u in universe}
    today = now.date().isoformat()

    def work(meta: dict[str, Any]) -> tuple[str, dict[str, Any] | None, list[list[Any]], str]:
        """(ticker, hisse, fiyat serisi, durum): durum ok | nodata | skipped | blocked | error."""
        t = str(meta["ticker"])
        if stop.is_set() or (deadline is not None and time.monotonic() >= deadline):
            return t, None, [], "skipped"
        try:
            s = build_stock(meta)
            series = _fetch_prices(t) if (s and with_prices) else []
        except SourceBlocked as exc:
            if not stop.is_set():
                stop.set()
                report.blocked = str(exc)
                log.error("Kaynak engeli/429: koşu durduruluyor, atlatma denenmeyecek: %s", exc)
            return t, None, [], "blocked"
        except Exception as exc:  # beklenmeyen hata tek hisseyi düşürür; "veri yok" DEĞİLDİR (listeye yazılmaz)
            log.exception("Hisse işlenemedi %s: %s", t, exc)
            return t, None, [], "error"
        return t, s, series, "ok" if s else "nodata"

    done: list[dict[str, Any]] = []  # bu koşuda alınan hisseler (bellekte; sonda sector_median güncellenir)
    series_by: dict[str, list[list[Any]]] = {}
    new_rows: dict[str, Any] = {}
    failed_prev: set[str] = set()  # yayınlanmış olup bu turda alınamayanlar → last_fail
    medians: dict[str, dict[str, float]] = {}
    hidden: list[str] = []
    merged: dict[str, Any] = dict(prev_rows)

    def checkpoint(batch_stocks: list[dict[str, Any]]) -> None:
        nonlocal medians, hidden, merged
        for s in batch_stocks:
            new_rows[s["ticker"]] = {
                "ticker": s["ticker"], "name": s["name"], "sector": s["sector"], "financial": s["financial"],
                "watch": bool(meta_by.get(s["ticker"], {}).get("watch")), "market": meta_by.get(s["ticker"], {}).get("market"),
                "price": s["price"], "price_date": s.get("price_date"), "as_of": s["as_of"], "suspect": s["suspect"], "updated_at": s["updated_at"],
                **row_period_fields(s), **row_unusual_fields(s),
                **{k: s["ratios"].get(k) for k in SCREENER_KEYS},
            }
        if not new_rows:
            return  # hiçbir hisse alınamadıysa hisse/evren dosyalarına dokunma (taze damgayla eski veriyi örtmesin)
        merged, _failed, hidden = merge_universe_rows(prev_rows, new_rows, all_tickers, prev_stamp, now, partial=True)
        for t, row in merged.items():  # taşınan satırlarda ad/sektör/watch/market güncel evrenden
            m = meta_by.get(t)
            if m and t not in new_rows:
                row.update({"name": m["name"], "sector": m["sector"], "financial": m["financial"],
                            "watch": bool(m.get("watch")), "market": m.get("market")})
            if t in failed_prev and t not in new_rows:
                row["last_fail"] = now.isoformat(timespec="seconds")
        medians = sector_medians(list(merged.values()))
        for s in batch_stocks:
            s["sector_median"] = medians.get(s["sector"], {})
            _write(DATA_DIR / "stocks" / f"{s['ticker']}.json", s)
            if series_by.get(s["ticker"]):
                _write(DATA_DIR / "prices" / f"{s['ticker']}.json", series_by[s["ticker"]])
        _write(uni_path, {
            "updated_at": now.isoformat(timespec="seconds"),
            "count": len(merged),
            "sector_median": medians,
            "stocks": sorted(merged.values(), key=lambda r: -(r.get("market_cap") or 0)),
        })

    nd_changed = bool(pruned)
    failed_now: list[str] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for i in range(0, len(todo), BATCH_SIZE):
            results = list(pool.map(work, todo[i:i + BATCH_SIZE]))
            batch = [s for _t, s, _p, st in results if s and st == "ok"]
            for t, s, p, st in results:
                if st == "ok" and s:
                    series_by[t] = p
                    if nodata.pop(t, None) is not None:
                        nd_changed = True
                elif st == "nodata":
                    failed_now.append(t)
                    if t in prev_rows:
                        failed_prev.add(t)  # geçici hata: son iyi satır korunur
                    else:
                        prior = nodata.get(t, {})
                        nodata[t] = {"since": prior.get("since", today), "last_try": today, "reason": NODATA_REASON}
                        nd_changed = True
                elif st == "error":
                    report.errors.append(t)
                    if t in prev_rows:
                        failed_prev.add(t)
                elif st in ("skipped", "blocked"):
                    report.skipped.append(t)
            done.extend(batch)
            report.attempted += sum(1 for _t, _s, _p, st in results if st in ("ok", "nodata", "error"))
            report.refreshed = len(done)
            checkpoint(batch)
            if nd_changed:
                save_nodata(nodata, now)
                nd_changed = False
            if stop.is_set():
                report.skipped.extend(str(u["ticker"]) for u in todo[i + BATCH_SIZE:])
                break
    if nd_changed:
        save_nodata(nodata, now)
    report.no_data = sorted(t for t in nodata if t in in_universe)
    report.seconds = time.monotonic() - t0

    if not done:
        log.error("Hiçbir hisse için veri alınamadı; mevcut hisse/evren dosyaları değiştirilmedi.")
        _print_summary(report, len(todo), 0, 0)
        return 0
    if len(done) > BATCH_SIZE:  # ara partilerin sector_median'ı o anki kısmi medyandı: nihai medyanla yeniden yaz
        for s in done:
            final = medians.get(s["sector"], {})
            if s.get("sector_median") != final:
                s["sector_median"] = final
                _write(DATA_DIR / "stocks" / f"{s['ticker']}.json", s)
    if failed_now:
        log.warning("Hisse verisi alınamadı (%d): %s — eski satırlar kendi tarihleriyle korundu / veri-yok listesine yazıldı.",
                    len(failed_now), ", ".join(sorted(failed_now)))
    if hidden:
        log.warning("Çok eski olduğu için evrenden gizlendi (%d): %s", len(hidden), ", ".join(sorted(hidden)))
    _print_summary(report, len(todo), sum(1 for r in merged.values() if r.get("stale")), len(hidden))
    log.info("Hisse verisi yazıldı: %d/%d (%.0f sn)", len(done), len(todo), report.seconds)
    return len(done)


def _print_summary(r: RunReport, planned: int, stale_rows: int, hidden: int) -> None:
    head = ", ".join(r.skipped[:30]) + (f" … (+{len(r.skipped) - 30})" if len(r.skipped) > 30 else "")
    print(f"Hisse özeti: {r.refreshed} güncellendi / {r.attempted} denendi / {planned} planlandı ({r.seconds:.0f} sn); "
          f"{len(r.no_data)} hisse veri-yok listesinde; {len(r.cooling)} hisse bekleme/geri çekilmede; "
          f"{len(r.skipped)} hisse bütçe/engel nedeniyle atlandı; {len(r.errors)} beklenmeyen hata; "
          f"{stale_rows} satır eski işaretli; {hidden} gizlendi.")
    if r.skipped:
        print(f"Atlananlar (eski satırlarıyla korundu, sonraki koşuda en eskiden devam): {head}")
    if r.blocked:
        print(f"UYARI: kaynak engeli/429 — koşu durduruldu: {r.blocked}")


#: Tablolardan ve oranlardan türetilen kalite bayrakları: yeniden hesapta baştan kurulur (kaynak notları ``kap_*`` olduğu gibi kalır).
DERIVED_FLAGS = ("ttm_yok_yillik_kullanildi", "bilanco_eski", "ceyreklik_toplam_yillikle_uyusmuyor", "favok_yaklasik_ebit",
                 "enflasyon_muhasebesi_tms29_karsilastirma_dikkat", *R.SUSPECT_FLAGS)


def recompute_stock(s: dict[str, Any], today: date) -> dict[str, Any] | None:
    """AĞSIZ: hisse dosyasındaki ``quarterly``/``annual`` dizilerinden TTM, oranlar, dönem alanları ve kalite bayrakları.

    ``build_stock`` ile aynı fonksiyonlar kullanılır. Dizilerden türetilemeyenler dosyadaki değeriyle kalır: fiyat, TL piyasa
    değeri, kur, temettü verimi, ``updated_at``. Diziler (ya da ``ratios``) yoksa None: dosyaya dokunulmaz."""
    q, a, stored = s.get("quarterly"), s.get("annual"), s.get("ratios")
    if not isinstance(q, list) or not isinstance(a, list) or not (q or a) or not isinstance(stored, dict):
        return None
    currency, financial = s.get("currency") or "TRY", bool(s.get("financial"))
    mcap_try, fx = stored.get("market_cap"), s.get("fx_to_try")
    mcap = mcap_try if currency == "TRY" else (mcap_try / fx if mcap_try and fx else None)
    snap = R.build_ttm_snapshot(q, a, today)
    rat = R.compute_ratios(snap, price=s.get("price"), market_cap=mcap, financial=financial)
    unusual = R.unusual_ratios(snap, rat)
    rat["market_cap"] = mcap_try
    rat["dividend_yield"] = stored.get("dividend_yield")  # temettü kayıtları dosyada yok
    before = list(s.get("quality") or [])
    quality = _quality_flags(snap, q, a, financial, today) + R.outlier_flags(rat, None, currency, financial)
    if "pe_yahoo_farkli" in before and rat["pe"] is not None:
        quality.append("pe_yahoo_farkli")  # Yahoo'nun F/K'sı dosyada yok: verilmiş uyarı ağsız kaldırılamaz
    quality += [f for f in before if f not in DERIVED_FLAGS]
    return {**s, **period_fields(snap, rat), "ratios": rat, "unusual": unusual, "ttm": {k: v for k, v in snap.items() if not k.startswith("_")},
            "quality": quality, "suspect": any(f in R.SUSPECT_FLAGS for f in quality)}


def recompute_committed(data_dir: Path | None = None, now: datetime | None = None, dry_run: bool = False) -> dict[str, Any]:
    """AĞSIZ: commit'li ``stocks/<T>.json`` + ``universe.json`` üzerinde güncel kuralları yeniden uygular.

    Ham tablolar, fiyat ve ``updated_at`` DEĞİŞMEZ. Yapılanlar: ad/sektör/financial/watch/market güncel evrenden; TTM, oranlar, dönem
    alanları ve bayraklar dosyadaki dizilerden (``recompute_stock``); evren satırları hisse dosyasından; ``stale`` ve sektör
    medyanları yeniden. Dizileri olmayan dosyaya ve evren satırının oranlarına dokunulmaz; ``untouched``'ta raporlanır.
    Yalnızca içeriği değişen dosya yazılır (ikinci çalıştırma hiçbir şey değiştirmez); ``dry_run`` hiç yazmaz, yalnızca sayar."""
    d = data_dir or DATA_DIR
    now = now or datetime.now(timezone.utc)
    meta_by = {str(u["ticker"]): u for u in load_universe()}
    uni_path = d / "universe.json"
    uni_before = uni_path.read_text(encoding="utf-8")
    uni = json.loads(uni_before)
    rows = {r["ticker"]: r for r in uni["stocks"]}
    stocks: dict[str, dict[str, Any]] = {}
    originals: dict[str, dict[str, Any]] = {}
    untouched: list[str] = []
    newly_suspect = 0
    for t, row in rows.items():
        p = d / "stocks" / f"{t}.json"
        m = meta_by.get(t)
        if not p.exists() or not m:
            untouched.append(t)
            continue
        old = json.loads(p.read_text(encoding="utf-8"))
        s = recompute_stock({**old, "name": m["name"], "sector": m["sector"], "financial": m["financial"],
                             "watch": bool(m.get("watch")), "market": m.get("market")}, now.date())
        if s is None:
            untouched.append(t)
            continue
        newly_suspect += int(s["suspect"] and not old.get("suspect"))
        row.update({"name": s["name"], "sector": s["sector"], "financial": s["financial"], "watch": s["watch"],
                    "market": s["market"], "suspect": s["suspect"], **row_period_fields(s), **row_unusual_fields(s),
                    **{k: s["ratios"].get(k) for k in SCREENER_KEYS}})
        originals[t], stocks[t] = old, s
    for row in rows.values():
        row.pop("stale", None)
        ts = _parse_ts(row.get("updated_at"))
        if ts is None or now - ts > timedelta(hours=STALE_ROW_HOURS):
            row["stale"] = True
    medians = sector_medians(list(rows.values()))
    changed = 0
    for t, s in stocks.items():
        s["sector_median"] = medians.get(s["sector"], {})
        if s != originals[t]:
            changed += 1
            if not dry_run:
                _write(d / "stocks" / f"{t}.json", s)
    uni["sector_median"] = medians
    uni["count"] = len(rows)
    uni["stocks"] = sorted(rows.values(), key=lambda r: -(r.get("market_cap") or 0))
    universe_changed = uni != json.loads(uni_before)
    if universe_changed and not dry_run:
        _write(uni_path, uni)
    return {"rows": len(rows), "changed": changed, "universe_changed": universe_changed, "untouched": sorted(untouched),
            "suspect": sum(1 for r in rows.values() if r.get("suspect")), "newly_suspect": newly_suspect,
            "stale": sum(1 for r in rows.values() if r.get("stale")), "sectors_with_median": len(medians)}
