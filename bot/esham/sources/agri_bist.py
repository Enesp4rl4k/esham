"""BIST & TÜRİB Çapraz Piyasa Analizi (Agri-BIST Cross-Market Intelligence).

Borsa İstanbul'daki gıda/tarım sanayi şirketleri (ULUUN, PETUN, BANVT, TATGD, TUKAS vb.)
ve BIST Gıda Endeksi (XGIDA) ile TÜRİB ELÜS tarımsal emtia fiyatları (Buğday, Mısır, Arpa)
arasındaki maliyet baskısı, kârlılık korelasyonu ve girdi marjlarını analiz eder.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..config import get_logger
from ..formatting import tr_number as _tr_number
from ..sources.bist import BistSource
from ..sources.turib import TuribSource, TuribSnapshot, TuribProductPrice, change_text

log = get_logger(__name__)

# BIST'teki tarım/gıda hisseleri ve doğrudan bağımlı oldukları TÜRİB ELÜS emtiaları
AGRI_BIST_RELATIONS: dict[str, dict[str, Any]] = {
    "ULUUN": {
        "name": "Ulusoy Un Sanayi",
        "primary_commodity": "BUĞDAY EKMEKLİK",
        "impact_type": "input_cost",  # Buğday artışı hammadde maliyetini artırır, stok değerini yükseltir
        "description": "Un üretiminde ana hammadde ekmeklik buğdaydır.",
    },
    "PETUN": {
        "name": "Pınar Et ve Un",
        "primary_commodity": "BUĞDAY EKMEKLİK",
        "impact_type": "input_cost",
        "description": "Un ve yem sanayii girdi maliyeti.",
    },
    "BANVT": {
        "name": "Banvit",
        "primary_commodity": "MISIR",
        "secondary_commodity": "ARPA",
        "impact_type": "feed_cost",  # Kanatlı et üretim maliyetinin ~%65'i yemdir (mısır/soya)
        "description": "Kanatlı yem rasyonunda mısır ve arpa kritik girdi maliyetidir.",
    },
    "TATGD": {
        "name": "Tat Gıda",
        "primary_commodity": "BUĞDAY MAKARNALIK",
        "impact_type": "input_cost",
        "description": "Makarnalık buğday ve tarımsal hammadde fiyat duyarlılığı.",
    },
    "TUKAS": {
        "name": "Tukaş Gıda",
        "primary_commodity": "BUĞDAY EKMEKLİK",
        "impact_type": "input_cost",
        "description": "Tarımsal mamul ve konserve girdisi.",
    },
}


@dataclass
class AgriCompanyImpact:
    ticker: str
    company_name: str
    stock_price: str
    stock_change: str
    commodity: str
    commodity_price: float
    commodity_change: float | None  # önceki işlem fiyatı yoksa None
    # yalnız veri tanımı: "Girdi fiyatı yükseldi" | "Girdi fiyatı düştü" | "Girdi fiyatı yatay" | "Veri yok"
    margin_pressure: str
    commentary: str


@dataclass
class AgriBistCorrelationReport:
    date: str
    xgida_price: str
    xgida_change: str
    turib_hububat_index: str
    turib_hububat_change: str
    company_impacts: list[AgriCompanyImpact] = field(default_factory=list)
    macro_takeaway: str = ""
    xgida_as_of: str = ""  # XGIDA son işlem günü (YYYY-MM-DD); zaman damgası yoksa boş


class AgriBistAnalyzer:
    """BIST ve TÜRİB verilerini çaprazlayarak gıda enflasyonu ve şirket kârlılık sinyalleri üretir."""

    def __init__(self) -> None:
        self.turib_source = TuribSource()

    def analyze(self, turib_snap: TuribSnapshot | None = None) -> AgriBistCorrelationReport:
        if turib_snap is None:
            turib_snap = self.turib_source.snapshot()

        # 1. BIST Gıda Endeksi (XGIDA.IS)
        xgida = BistSource(symbol="XGIDA.IS").market_summary()

        # TÜRİB Hububat Endeksi
        hububat_val = _tr_number(turib_snap.hububat_index.price) if turib_snap.hububat_index else "—"
        hububat_chg = change_text(turib_snap.hububat_index.change_pct) if turib_snap.hububat_index else "—"

        # TÜRİB ürün fiyat haritası
        prod_map: dict[str, TuribProductPrice] = {p.product: p for p in turib_snap.products}

        company_impacts: list[AgriCompanyImpact] = []
        price_dates: list[str] = []

        for ticker, meta in AGRI_BIST_RELATIONS.items():
            comm_name = meta["primary_commodity"]
            comm = prod_map.get(comm_name)
            if comm is None:
                # Canlı TÜRİB fiyatı yok: 0,0 TL/kg gibi sahte bir değer yayınlama, şirketi atla.
                log.warning("AgriBist: %s için TÜRİB %s fiyatı yok; şirket atlandı.", ticker, comm_name)
                continue
            stock = BistSource(symbol=f"{ticker}.IS").market_summary()

            if comm.date:
                price_dates.append(comm.date)
            comm_price = comm.avg_price_tl_kg
            comm_chg = comm.change_pct

            # Basit deterministik marj duyarlılığı:
            # Emtia fiyatı hızla artıyorsa (>+%3) ve hisse fiyatı ayak uyduramadıysa -> maliyet baskısı
            # Emtia fiyatı düşüyorsa (<-%2) -> kâr marjında rahatlama
            pressure = "Girdi fiyatı yatay"
            commentary = ""

            if comm_chg is None:
                commentary = f"TÜRİB {comm_name} için önceki işlem fiyatı yok; değişim hesaplanamadı ({comm_price} TL/kg)."
            elif comm_chg > 3.0:
                if meta["impact_type"] == "feed_cost":
                    pressure = "Girdi fiyatı yükseldi"
                    commentary = f"TÜRİB {comm_name} fiyatı %{_tr_number(comm_chg)} arttı ({ticker} için girdi kalemi)."
                else:
                    pressure = "Girdi fiyatı yükseldi"
                    commentary = f"TÜRİB {comm_name} fiyatı %{_tr_number(comm_chg)} arttı ({ticker} için hammadde kalemi)."
            elif comm_chg < -2.0:
                pressure = "Girdi fiyatı düştü"
                commentary = f"TÜRİB {comm_name} fiyatı %{_tr_number(comm_chg)} değişti ({ticker} için girdi kalemi)."
            else:
                commentary = f"TÜRİB {comm_name} fiyatı %{_tr_number(comm_chg)} değişti ({comm_price} TL/kg)."
            # Etiket yalnız fiyat yönünü tanımlar (marj/kâr yorumu yok).
            pressure = ("Veri yok" if comm_chg is None
                        else "Girdi fiyatı yükseldi" if comm_chg > 0
                        else "Girdi fiyatı düştü" if comm_chg < 0 else "Girdi fiyatı yatay")

            company_impacts.append(
                AgriCompanyImpact(
                    ticker=ticker,
                    company_name=meta["name"],
                    stock_price=stock.price if stock else "—",  # veri yoksa eksik görünür
                    stock_change=stock.change if stock else "—",
                    commodity=comm_name,
                    commodity_price=comm_price,
                    commodity_change=comm_chg,
                    margin_pressure=pressure,
                    commentary=commentary,
                )
            )

        # Makro çıkarım
        macro_takeaway = (
            (f"BIST Gıda Endeksi (XGIDA) {xgida.change} hareket ederken, " if xgida else "BIST Gıda Endeksi verisi alınamadı; ")
            + ("TÜRİB Hububat Endeksi verisi alınamadı." if not turib_snap.hububat_index
               else f"TÜRİB Hububat Endeksi {hububat_chg} seviyesinde." if turib_snap.hububat_index.change_pct is not None
               else "TÜRİB Hububat Endeksi değişimi bilinmiyor.")
        )

        return AgriBistCorrelationReport(
            date=min(price_dates, default=""),  # kullanılan TÜRİB fiyatlarının tarihi, koşu tarihi değil
            xgida_price=xgida.price if xgida else "—",
            xgida_change=xgida.change if xgida else "—",
            turib_hububat_index=hububat_val,
            turib_hububat_change=hububat_chg,
            company_impacts=company_impacts,
            macro_takeaway=macro_takeaway,
            xgida_as_of=xgida.as_of.date().isoformat() if xgida and xgida.as_of else "",
        )
