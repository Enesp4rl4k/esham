"""TÜRİB ELÜS ve Tarımsal Emtia verilerini web/public/data/turib-market.json'a yazar.

Statik export (Cloudflare Pages) ortamında Next.js API route yerine bot tarafından
her tarama turunda bu modül çağrılır. Üretilen JSON dosyası /tarim-emtia sayfasında
kullanıcılar tarafından dinamik incelenir ve doğrudan ham veri olarak indirilebilir.
"""
from __future__ import annotations

import json
from concurrent.futures import TimeoutError as FuturesTimeout
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from ..background import run_in_daemon
from ..config import PROJECT_ROOT, get_logger
from ..freshness import build_section_meta
from ..sources.turib import VARSAYILAN_URUNLER, TuribSource, change_text, latest_day_products
from ..sources.tmo import TmoSource, fark_cumlesi
from ..sources.real_returns import RealReturnsCalculator
from ..sources.storage_backtest import (
    StorageStrategyBacktester, VadeIstatistik, en_cok_gecen_vade, ozet_cumlesi, vade_istatistikleri,
)
from ..sources.regional_arbitrage import RegionalArbitrageScanner
from ..sources.agri_bist import AgriBistAnalyzer

log = get_logger(__name__)

TURIB_JSON = PROJECT_ROOT / "web" / "public" / "data" / "turib-market.json"


#: Taşınan (son iyi) değer bundan eski ise yayından çıkarılır: eski veri "güncel değil" notuyla bile sonsuza dek asılı kalmaz.
MAX_CARRY_DAYS = 14

#: Boğaz sayıları haftalık ve ~1 hafta gecikmeli yayımlanır: daha uzun tolerans.
STRAIT_MAX_CARRY_DAYS = 35

TR_TZ = timezone(timedelta(hours=3))


def _today() -> date:
    return datetime.now(TR_TZ).date()


def _too_old(as_of: str | None, max_days: int | None = MAX_CARRY_DAYS) -> bool:
    """as_of (YYYY-MM-DD...) `max_days`ten eskiyse ya da çözülemiyorsa True (max_days None: sınırsız)."""
    if max_days is None:
        return False
    try:
        d = date.fromisoformat(str(as_of)[:10])
    except (TypeError, ValueError):
        return True
    return (_today() - d).days > max_days


def load_previous_market_data(path: Path | None = None) -> dict[str, Any] | None:
    """Daha önce yayınlanmış turib-market.json'u okur; yoksa/bozuksa None."""
    p = path or TURIB_JSON
    try:
        prev = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return prev if isinstance(prev, dict) else None


def _carried_entry(
    old: dict[str, Any], as_of: Any, previous: dict[str, Any], max_age_days: int | None = MAX_CARRY_DAYS
) -> dict[str, Any] | None:
    """Taşınacak kopya; taşınamıyorsa None.

    Veri tarihi yalnız girdinin kendi özgün tarihidir: yoksa ``asOf`` yazılmaz (önceki yayının tarihi veri tarihi
    olmaz). ``carriedSince`` taşımanın başladığı günü tutar; tarihsiz girdinin taşıma süresi de ondan ölçülür.
    """
    published = previous.get("date")
    since = old.get("carriedSince") or (published if old.get("stale") else _today().isoformat())
    if as_of:
        if _too_old(as_of, max_age_days):
            return None
    elif not (published or old.get("carriedSince")) or _too_old(since, max_age_days):
        return None
    entry = {k: v for k, v in old.items() if k != "asOf"}
    if as_of:
        entry["asOf"] = as_of
    if since:
        entry["carriedSince"] = since
    entry["stale"] = True
    return entry


def _carry_over(
    skipped: list[str],
    previous: dict[str, Any] | None,
    section: str,
    key: str,
    date_keys: tuple[str, ...],
    max_age_days: int | None = MAX_CARRY_DAYS,
) -> list[dict[str, Any]]:
    """Canlı veri alınamayan girdiler için son yayınlanmış değeri taşır (bkz. ``_carried_entry``)."""
    carried: list[dict[str, Any]] = []
    if not previous:
        return carried
    old_entries = previous.get(section)
    if not isinstance(old_entries, list):
        return carried
    for name in skipped:
        old = next((e for e in old_entries if isinstance(e, dict) and e.get(key) == name), None)
        if old is None:
            continue
        as_of = old.get("asOf") or next((old[k] for k in date_keys if old.get(k)), None)
        entry = _carried_entry(old, as_of, previous, max_age_days)
        if entry is None:
            continue
        carried.append(entry)
        log.warning("TuribData: %s %s canlı veri yok; son yayınlanan değer (veri tarihi: %s) taşındı.",
                    section, name, as_of or "bilinmiyor")
    return carried


_SECTION_DATE_KEYS = ("asOf", "date", "cpiDate", "endDate")


def _section_as_of(entry: Any) -> str | None:
    """Bölüm/girdi için özgün veri tarihi; bilinmiyorsa None."""
    if isinstance(entry, dict):
        for k in _SECTION_DATE_KEYS:
            if entry.get(k):
                return str(entry[k])
        if entry.get("updatedAt"):
            return str(entry["updatedAt"])[:10]
    return None


def _carry_entries(old: list[Any], previous: dict[str, Any]) -> list[dict[str, Any]]:
    carried = (_carried_entry(e, _section_as_of(e), previous) for e in old if isinstance(e, dict))
    return [e for e in carried if e is not None]


def _has_volume(summary: Any) -> bool:
    """Bülten özetinde gerçek bir işlem toplamı var mı. Sıfır toplam "değer yok" demektir: canlı seri
    alınamayınca toplam 0 çıkar ve bu, gerçekten işlemsiz bir günden ayırt edilemez."""
    return isinstance(summary, dict) and all((summary.get(k) or 0) > 0 for k in ("totalVolumeTon", "totalValueTl"))


def _carry_section(data: dict[str, Any], previous: dict[str, Any] | None, section: str) -> None:
    """Bölüm bu turda boş çıktıysa son iyi bölümü taşır (`stale: true`; tarih yalnız özgün tarih, bkz. ``_carried_entry``).

    Önceki yayında da bölüm yoksa bölüm boş kalır.
    """
    old = previous.get(section) if previous else None
    if section == "petrolTanker" and isinstance(old, dict):
        old = {k: v for k, v in old.items() if k != "straits"}  # boğazlar ayrı taşınır (_collect_straits)
    if data.get(section) or not old or previous is None:
        return
    if section == "bulletinSummary" and (not _has_volume(old) or not old.get("productCount")):
        return  # sıfırlı ya da kapsamı bilinmeyen (eksik olabilecek) özet "son iyi değer" değildir
    if section == "regionalArbitrage" and not old.get("opportunities"):
        return  # karşılaştırma içermeyen (sıfır taramalı) bölüm "son iyi değer" değildir
    if section == "agriBist" and not old.get("companies"):
        return  # şirket satırı olmayan radar "son iyi değer" değildir
    if isinstance(old, list):
        carried = _carry_entries(old, previous)
        data[section].extend(carried)
        if carried:
            log.warning("TuribData: bölüm canlı veri yok; son yayın girdileri taşındı (adet=%d).", len(carried))
    elif isinstance(old, dict):
        entry = _carried_entry(old, _section_as_of(old), previous)
        if entry is not None:
            data[section] = entry
            log.warning("TuribData: bölüm canlı veri yok; son yayın bölümü taşındı.")


def _index_volume_fields(volume_kg: float) -> dict[str, Any]:
    """Endeks hacmi TÜRİB'den KİLOGRAM gelir (buğday endeksi = ekmeklik + makarnalık kg toplamı); sitede ton yazılır."""
    tons = round(volume_kg / 1000.0, 1)
    return {
        "volumeKg": volume_kg,
        "volumeTon": tons,
        "volumeStr": f"{tons:,.1f} Ton".replace(",", "X").replace(".", ",").replace("X", "."),
    }


def _rewrite_carried_texts(data: dict[str, Any]) -> None:
    """Taşınan girdilerin eski yayından gelen cümleleri, kendi sayılarından yeniden yazılır."""
    for e in data["indices"]:
        # ``volumeKg`` alanı olmayan eski yayın, kilogramı "volumeTon" diye yazmıştı
        if e.get("stale") and "volumeKg" not in e and e.get("volumeTon") is not None:
            e.update(_index_volume_fields(e["volumeTon"]))
    for e in data["tmoComparison"]:
        price, base = e.get("turibFreePrice"), e.get("tmoPurchasePrice")
        if e.get("stale") and price and base:
            e["commentary"] = fark_cumlesi(price, base, e.get("year"), e.get("asOf") or "")
    bt = data["storageBacktest"]
    if bt.get("stale"):
        _recount_carried_backtest(bt)


def _term_fields(ist: dict[int, VadeIstatistik]) -> dict[str, Any]:
    """Vade başına oran ve sayım alanları; o vadede hiç fiyat yoksa oran None (sıfır değil)."""
    out: dict[str, Any] = {"avgNetReturn6mPct": ist[6].ortalama_net_getiri_pct}
    for term, i in ist.items():
        out[f"winRate{term}mPct"] = i.kazanma_orani_pct
        out[f"termSeasons{term}m"] = i.sezon_sayisi
        out[f"termWins{term}m"] = i.gecen_sayisi
    return out


def _recount_carried_backtest(bt: dict[str, Any]) -> None:
    """Taşınan testin oranları ve cümleleri sezon satırlarından yeniden sayılır (eski yayın eksik vadeyi
    %0 saymış olabilir). Sezon satırı yoksa payda bilinemez: cümleler yayından çıkar."""
    seasons = bt.get("seasons")
    rate = bt.get("annualInterestPct")
    if not seasons or rate is None:
        bt.pop("bestStrategy", None)
        bt.pop("strategicAdvice", None)
        return
    ist = vade_istatistikleri([
        [(x["termMonths"], x["netReturnPct"], x["beatSpot"]) for x in s["strategies"]] for s in seasons
    ])
    n = len(seasons)
    wins = [ist[t].gecen_sayisi for t in (3, 6, 9)]
    denoms = [ist[t].sezon_sayisi for t in (3, 6, 9)]
    bt.update(_term_fields(ist))
    bt["testedSeasonsCount"] = n
    bt["bestStrategy"] = en_cok_gecen_vade(n, *wins, *denoms)
    bt["strategicAdvice"] = ozet_cumlesi(n, rate, *wins, ist[6].ortalama_net_getiri_pct, *denoms)


def _collect_straits(previous: dict[str, Any] | None) -> list[dict[str, Any]]:
    """PortWatch boğaz sayıları; alınamayan boğaz için son iyi girdi özgün `asOf` ile ve `stale: true` ile taşınır."""
    fresh: list[dict[str, Any]] = []
    try:
        from ..sources.portwatch import STRAITS, PortWatchSource

        fresh = [o.to_dict() for o in (PortWatchSource().fetch_straits() or [])]
        got = {e["strait"] for e in fresh}
        missing = [key for key, _name in STRAITS.values() if key not in got]
    except Exception as exc:  # noqa: BLE001 - kaynak hatası yayını durdurmamalı
        log.warning("TuribData: PortWatch boğaz verisi derlenirken hata: %s", exc)
        missing = ["Bosporus"]
    old_pt = (previous or {}).get("petrolTanker")
    old_straits = old_pt.get("straits") if isinstance(old_pt, dict) else None
    shim = {"straits": old_straits, "date": (previous or {}).get("date")}
    return fresh + _carry_over(missing, shim, "straits", "strait", ("weekEnd",), max_age_days=STRAIT_MAX_CARRY_DAYS)


def generate_turib_market_data(previous: dict[str, Any] | None = None) -> dict[str, Any]:
    """Tüm tarım, emtia, TÜRİB ve emtia veri setini yapılandırılmış sözlük olarak derler.

    `previous`: önceki yayın; atlanan girdiler (örn. TMO MISIR/ARPA) buradan taşınır.
    """
    now = datetime.now(TR_TZ)
    now_str = now.isoformat(timespec="seconds")
    date_str = now.strftime("%Y-%m-%d")

    data: dict[str, Any] = {
        "updatedAt": now_str,
        "date": date_str,
        "indices": [],
        "spotCommodities": [],
        "bulletinSummary": {},
        "tmoComparison": [],
        "storageBacktest": {},
        "regionalArbitrage": {},
        "agriBist": {},
        "realReturns": [],
    }

    # 1. TÜRİB Snapshot & Endeksler
    try:
        turib_src = TuribSource()
        snap = turib_src.snapshot()

        # Endeksler (TRBHUB, TRBBGD, TRBMSR, TRBARP)
        for idx in snap.indices:
            data["indices"].append({
                "code": idx.code,
                "asOf": idx.date,  # TÜRİB'in kendi işlem günü (hafta sonu çalışmada bot tarihinden farklıdır)
                "name": idx.name,
                "value": idx.price,
                "valueStr": f"{idx.price:,.2f}".replace(",", "X").replace(".", ",").replace("X", "."),
                "change": round(idx.price * (idx.change_pct / 100.0), 2) if idx.change_pct is not None else None,
                "changePct": idx.change_pct,
                "changeStr": change_text(idx.change_pct, ""),
                "high": idx.high,
                "low": idx.low,
                **_index_volume_fields(idx.volume),
            })

        # Spot Ürünler
        for prod in snap.products:
            data["spotCommodities"].append({
                "name": prod.product,
                "asOf": prod.date,
                "code": prod.product,
                "avgPrice": prod.avg_price_tl_kg,
                "avgPriceStr": f"{prod.avg_price_tl_kg:.2f} ₺/kg".replace(".", ","),
                "minPrice": prod.low,
                "maxPrice": prod.high,
                "changePct": prod.change_pct,
                "changeStr": change_text(prod.change_pct, ""),
                "volumeTon": round(prod.volume_kg / 1000.0, 1),
                "volumeStr": f"{round(prod.volume_kg / 1000.0, 1):,.1f} Ton".replace(",", "X").replace(".", ",").replace("X", "."),
                "volumeTl": prod.volume_tl,
                "volumeTlStr": f"{prod.volume_tl:,.0f} ₺".replace(",", "X").replace(".", ",").replace("X", "."),
            })

        # Bülten Özeti: toplam yoksa bölüm boş kalır (aşağıda son iyi özet kendi tarihiyle taşınır).
        # "Günlük" toplam TEK güne aittir: yalnız en yeni işlem gününün ürünleri toplanır, tarih o gündür. Başka
        # günde kalmış ürün toplama girmez; sayfa bunu "Kapsam: N/M ürün" diye yazar (satırı kendi tarihiyle durur).
        total_day, total_rows = latest_day_products(snap.products)
        total_tons = sum(p.volume_kg for p in total_rows) / 1000.0
        total_tl = sum(p.volume_tl for p in total_rows)
        summary = {
            "totalVolumeTon": total_tons,
            "totalVolumeTonStr": f"{total_tons:,.1f} Ton".replace(",", "X").replace(".", ",").replace("X", "."),
            "totalValueTl": total_tl,
            "totalValueTlStr": f"{total_tl:,.0f} ₺".replace(",", "X").replace(".", ",").replace("X", "."),
            # Toplam yalnız ürünlerden hesaplanır; işlem görmemiş bir endeksin eski tarihi özete yazılmaz.
            "asOf": total_day or None,
            "hububatIndex": snap.hububat_index.price if snap.hububat_index else None,
            "summaryText": snap.summary_text,
            # Toplam yalnız o günün çekilebilen ürünlerini kapsar; kaçını kapsadığı sayfada yazılır.
            "productCount": len(total_rows),
            "expectedProductCount": len(VARSAYILAN_URUNLER),
        }
        if _has_volume(summary):
            data["bulletinSummary"] = summary
    except Exception as exc:
        log.warning("TuribData: TÜRİB snapshot derlenirken hata: %s", exc)

    # 2. TMO Müdahale & Alım Fiyat Kıyaslama
    try:
        tmo_src = TmoSource()
        commodities_live = [
            ("BUĞDAY EKMEKLİK", None),
            ("BUĞDAY MAKARNALIK", None),
            ("MISIR", None),
            ("ARPA", None),
        ]
        tmo_skipped: list[str] = []
        for comm, live_price in commodities_live:
            try:
                rep = tmo_src.compare(urun_grubu=comm, manuel_fiyat=live_price)
                data["tmoComparison"].append({
                    "commodity": rep.urun_grubu,
                    "asOf": rep.tarih,
                    "tmoProductName": rep.tmo_urun_adi,
                    "year": rep.tmo_yil,
                    "tmoSeason": str(rep.tmo_yil),
                    "tmoSource": rep.tmo_kaynak_url,
                    "tmoAsOf": rep.tmo_duyuru_tarihi,
                    "tmoVerified": rep.tmo_dogrulandi,
                    "tmoPurchasePrice": rep.tmo_alim_fiyati,
                    "farmerPremium": rep.bakanlik_destegi,
                    "totalFarmerIncome": rep.toplam_uretici_fiyati,
                    "tmoSalesPrice": rep.tmo_satis_fiyati,
                    "turibFreePrice": rep.serbest_piyasa_fiyati,
                    "spreadTl": rep.alim_farki_tl,
                    "spreadPct": rep.alim_prim_yuzde,
                    "totalSpreadPct": rep.toplam_prim_yuzde,
                    "status": rep.piyasa_durumu,
                    "commentary": rep.piyasa_yorumu,
                })
            except Exception as e_c:
                log.warning("TuribData: TMO kıyaslama %s hatası: %s", comm, e_c)
                tmo_skipped.append(comm)
        # Eski yayından taşınan satır yalnızca birincil kaynağa bağlı (tmoVerified) ise yayınlanır;
        # kaynaksız/eski şemadaki elle girilmiş TMO değerleri asla geri taşınmaz.
        data["tmoComparison"].extend(
            e for e in _carry_over(tmo_skipped, previous, "tmoComparison", "commodity", (), max_age_days=None)
            if e.get("tmoVerified") is True and e.get("tmoSource")
        )
    except Exception as exc:
        log.warning("TuribData: TMO kıyaslama derlenirken hata: %s", exc)

    # 3. LİDAŞ Depolama Backtest
    try:
        storage_tester = StorageStrategyBacktester()
        bt_rep = storage_tester.run_backtest()
        seasons = []
        for s in bt_rep.sezon_sonuclari:
            strats = []
            for st in s.stratejiler:
                strats.append({
                    "strategyName": st.strateji_adi,
                    "termMonths": st.vade_ay,
                    "saleMonth": st.satis_ayi,
                    "salePrice": st.satis_fiyati,
                    "grossSpread": st.brut_fark_tl_kg,
                    "storageCost": st.depolama_maliyeti,
                    "interestCost": st.finansman_maliyeti,
                    "shrinkageCost": st.fire_maliyeti,
                    "totalCost": st.toplam_maliyet_tl_kg,
                    "netProfitTl": st.net_kar_zarar_tl_kg,
                    "netReturnPct": st.net_getiri_pct,
                    "beatSpot": st.spotu_gecti_mi,
                })
            seasons.append({
                "seasonYear": s.sezon_yili,
                "harvestMonth": s.hasat_ayi,
                "harvestSpotPrice": s.hasat_spot_fiyati,
                "winningStrategy": s.kazanan_strateji,
                "strategies": strats,
            })
        data["storageBacktest"] = {
            "asOf": bt_rep.seri_son_tarih or None,  # fiyat serisinin son işlem günü, hesaplama günü değil
            "productGroup": bt_rep.urun_grubu,
            "testedSeasonsCount": bt_rep.test_edilen_sezon_sayisi,
            "annualInterestPct": bt_rep.yillik_faiz_pct,
            **_term_fields(bt_rep.vadeler),
            "bestStrategy": bt_rep.en_basarili_strateji,
            "strategicAdvice": bt_rep.stratejik_tavsiye,
            "seasons": seasons,
        }
    except Exception as exc:
        log.warning("TuribData: Depolama backtest derlenirken hata: %s", exc)

    # 4. Bölgesel LİDAŞ Depo Arbitrajı
    try:
        arb_scanner = RegionalArbitrageScanner()
        arb_rep = arb_scanner.scan(urun="BUĞDAY")
        best_spreads = []
        for sp in arb_rep.en_iyi_firsatlar:
            best_spreads.append({
                "commodity": sp.urun,
                "cheapCity": sp.ucuz_il,
                "cheapLidas": sp.ucuz_lidas,
                "cheapPrice": sp.ucuz_fiyat,
                "expensiveCity": sp.pahali_il,
                "expensiveLidas": sp.pahali_lidas,
                "expensivePrice": sp.pahali_fiyat,
                "grossSpread": sp.brut_makas_tl_kg,
                "freightCost": sp.tahmini_nakliye_tl_kg,
                "netArbitrage": sp.net_arbitraj_tl_kg,
                "netArbitragePct": sp.net_arbitraj_pct,
                "opportunityLevel": sp.firsat_seviyesi,
                "notes": sp.aciklama,
            })
        # İki depodan az veri varsa karşılaştırma yapılmamıştır: bölüm boş kalır (son iyi bölüm aşağıda taşınır).
        if len(arb_rep.bolgesel_fiyatlar) >= 2:
            data["regionalArbitrage"] = {
                "date": arb_rep.tarih,
                "totalScannedTrades": arb_rep.taranan_islem_sayisi,
                "scannedDepots": arb_rep.taranan_depo_sayisi,
                "evaluation": arb_rep.genel_degerlendirme,
                "opportunities": best_spreads,
            }
    except Exception as exc:
        log.warning("TuribData: Bölgesel arbitraj derlenirken hata: %s", exc)

    # 5. Agri-BIST Çapraz Piyasa Hisseleri
    xgida_only: dict[str, Any] = {}
    try:
        agri_bist = AgriBistAnalyzer()
        ab_rep = agri_bist.analyze()
        companies = []
        for imp in ab_rep.company_impacts:
            companies.append({
                "ticker": imp.ticker,
                "companyName": imp.company_name,
                "stockPrice": imp.stock_price,
                "stockChange": imp.stock_change,
                "commodity": imp.commodity,
                "commodityPrice": imp.commodity_price,
                "commodityChange": imp.commodity_change,
                "marginPressure": imp.margin_pressure,
                "commentary": imp.commentary,
            })
        # Hiç şirket satırı yoksa (TÜRİB fiyatı alınamadı) özet cümlesi de yayınlanmaz.
        if companies:
            data["agriBist"] = {
                "date": ab_rep.date,
                "xgidaPrice": ab_rep.xgida_price,
                "xgidaChange": ab_rep.xgida_change,
                "xgidaAsOf": ab_rep.xgida_as_of or None,
                "turibHububatIndex": ab_rep.turib_hububat_index,
                "turibHububatChange": ab_rep.turib_hububat_change,
                "macroTakeaway": ab_rep.macro_takeaway,
                "companies": companies,
            }
        elif ab_rep.xgida_as_of and not _too_old(ab_rep.xgida_as_of):
            # Şirket satırı yok ama XGIDA değeri gerçek: taşınacak bölüm de yoksa aşağıda tek başına yazılır.
            xgida_only = {
                "date": ab_rep.xgida_as_of,
                "xgidaAsOf": ab_rep.xgida_as_of,
                "xgidaPrice": ab_rep.xgida_price,
                "xgidaChange": ab_rep.xgida_change,
                "companies": [],
            }
    except Exception as exc:
        log.warning("TuribData: Agri-BIST analizi derlenirken hata: %s", exc)

    # 6. Döviz cinsinden getiri (TCMB kurları; son 12 ay). Kur bülteni yoksa girdi atlanır, son iyi değer taşınır.
    try:
        real_calc = RealReturnsCalculator()
        real_skipped: list[str] = []
        window_start = (now - timedelta(days=365)).strftime("%Y-%m-%d")
        for comm in ["BUĞDAY EKMEKLİK", "BUĞDAY MAKARNALIK"]:
            try:
                r = real_calc.calculate(urun_grubu=comm, baslangic=window_start)
                data["realReturns"].append({
                    "commodityGroup": r.urun_grubu,
                    "startDate": r.baslangic_tarihi,
                    "endDate": r.bitis_tarihi,
                    "asOf": r.bitis_tarihi,
                    "tradingDays": r.islem_gun_sayisi,
                    "startPriceTl": r.ilk_fiyat_tl,
                    "endPriceTl": r.son_fiyat_tl,
                    "nominalReturnPct": r.nominal_tl_getiri_pct,
                    "usdReturnPct": r.usd_getiri_pct,
                    "eurReturnPct": r.eur_getiri_pct,
                    "fxDateStart": r.kur_tarihi_baslangic,
                    "fxDateEnd": r.kur_tarihi_bitis,
                    "usdTryStart": r.usd_try_baslangic,
                    "usdTryEnd": r.usd_try_bitis,
                    "eurTryStart": r.eur_try_baslangic,
                    "eurTryEnd": r.eur_try_bitis,
                    "source": r.kaynak,
                    "sourceUrl": r.kaynak_url,
                    "fetchedAt": r.cekilis_zamani,
                    "commentary": r.analiz_yorumu,
                })
            except Exception as e_r:
                log.warning("TuribData: döviz cinsinden getiri %s hatası: %s", comm, e_r)
                real_skipped.append(comm)
        data["realReturns"].extend(
            _carry_over(real_skipped, previous, "realReturns", "commodityGroup", ("endDate",))
        )
    except Exception as exc:
        log.warning("TuribData: döviz cinsinden getiriler derlenirken hata: %s", exc)

    # 8. Petrol & Tanker Navlun Veri Seti
    try:
        from ..sources.tanker_freight import TankerFreightSource
        tanker_src = TankerFreightSource()
        tanker_snap = tanker_src.fetch_snapshot()
        data["petrolTanker"] = tanker_snap.to_dict() if tanker_snap else {}
    except Exception as exc:
        log.warning("TuribData: Petrol & Tanker verisi derlenirken hata: %s", exc)
        data["petrolTanker"] = {}

    # 8b. Boğaz geçiş sayıları (IMF PortWatch; gözlem — yalnızca tamamlanmış haftalar)
    # Brent bölümü önce (son iyi değer taşıma), sonra boğaz girdileri kendi asOf/stale kuralıyla.
    _carry_section(data, previous, "petrolTanker")
    straits = _collect_straits(previous)
    pt = {k: v for k, v in data.get("petrolTanker", {}).items() if k != "straits"}
    if straits:
        pt["straits"] = straits
    data["petrolTanker"] = pt

    # Bölüm düzeyinde başarısızlık: boş yayın yerine son iyi bölümü özgün tarihiyle taşı.
    for section in (
        "indices", "spotCommodities", "bulletinSummary", "storageBacktest",
        "regionalArbitrage", "agriBist", "petrolTanker",
    ):
        _carry_section(data, previous, section)
    if not data["agriBist"]:
        data["agriBist"] = xgida_only
    _rewrite_carried_texts(data)

    data["sections"] = build_section_meta(data, now_str)
    return data


def update_turib_market_data(timeout: float | None = None) -> bool:
    """Tüm TÜRİB ve tarımsal emtia verisini derler ve web/public/data/turib-market.json'a kaydeder.

    ``timeout`` (sn) verilirse derleme en çok o kadar beklenir; süre dolarsa dosyaya DOKUNULMAZ (mevcut yayın olduğu
    gibi kalır) ve False döner. Dosyayı yalnız çağıranın iş parçacığı yazar: terk edilen derleme sonradan yazamaz.
    """
    try:
        previous = load_previous_market_data()
        if timeout is None:
            data = generate_turib_market_data(previous=previous)
        else:
            future = run_in_daemon(lambda: generate_turib_market_data(previous=previous), name="turib-piyasa-json")
            try:
                data = future.result(timeout=timeout)
            except FuturesTimeout:
                log.warning(
                    "TÜRİB Piyasa JSON %s sn içinde derlenemedi; mevcut dosya olduğu gibi bırakıldı.", timeout
                )
                return False
        TURIB_JSON.parent.mkdir(parents=True, exist_ok=True)
        TURIB_JSON.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        log.info("TÜRİB Piyasa JSON güncellendi: %s (%d bayt)", TURIB_JSON, TURIB_JSON.stat().st_size)
        return True
    except Exception as exc:
        log.error("TÜRİB Piyasa JSON yazılamadı: %s", exc)
        return False
