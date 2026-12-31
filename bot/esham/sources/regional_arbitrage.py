"""Bölgesel ve Depolar Arası TÜRİB Arbitraj Motoru.

Farklı illerdeki lisanslı depolarda (LİDAŞ) aynı ürün için oluşan fiyat makaslarını (spread)
tarar, tahmini nakliye maliyeti düşüldükten sonra kalan farkı hesaplar (diğer masraflar hesapta yoktur).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from ..config import get_logger
from ..formatting import today_tr
from ..formatting import tr_number as _tr_number
from ..sources.turib import TuribSource
from ..turkish import tr_fold

log = get_logger(__name__)

# Standart ortalama yurt içi dökme tahıl nakliye maliyeti göstergesi (~0.50 TL/kg)
VARSAYILAN_NAKLIYE_TL_KG = 0.50

#: Farkın yanında verilen varsayım cümlesi: hesapta neyin düşüldüğü ve neyin düşülmediği.
HESAP_VARSAYIMI = (
    "yalnız tahmini nakliye düşülmüştür; yükleme-boşaltma, depo, fire, komisyon, finansman ve taşıma süresindeki "
    "fiyat değişimi hesapta yoktur; fiyatlar bülten ortalamasıdır, bu fiyattan işlem yapılabileceği anlamına gelmez"
)


@dataclass
class RegionalPriceGroup:
    il: str
    lidas_adi: str
    agirlikli_ortalama_fiyat: float
    toplam_miktar_kg: float
    toplam_hacim_tl: float
    islem_adedi: int


@dataclass
class ArbitrageSpread:
    urun: str
    ucuz_il: str
    ucuz_lidas: str
    ucuz_fiyat: float
    pahali_il: str
    pahali_lidas: str
    pahali_fiyat: float
    brut_makas_tl_kg: float
    tahmini_nakliye_tl_kg: float
    net_arbitraj_tl_kg: float
    net_arbitraj_pct: float
    firsat_seviyesi: str  # yalnız veri sınıfı: NET_FARK_0_50_USTU, NET_FARK_POZITIF, NET_FARK_YOK
    aciklama: str


@dataclass
class RegionalArbitrageReport:
    tarih: str
    urun_filtresi: str
    taranan_islem_sayisi: int
    bolgesel_fiyatlar: list[RegionalPriceGroup] = field(default_factory=list)
    en_iyi_firsatlar: list[ArbitrageSpread] = field(default_factory=list)
    genel_degerlendirme: str = ""
    taranan_depo_sayisi: int = 0  # `bolgesel_fiyatlar` ilk 15 ile kırpılır; bu, karşılaştırılanların tümü


class RegionalArbitrageScanner:
    """TÜRİB günlük bültenlerinden lisanslı depolar ve iller arası fiyat farklarını hesaplar."""

    def __init__(self) -> None:
        self.turib_source = TuribSource()

    def scan(
        self,
        urun: str = "BUĞDAY",
        tarih_str: str | None = None,
        nakliye_maliyeti_tl_kg: float = VARSAYILAN_NAKLIYE_TL_KG,
    ) -> RegionalArbitrageReport:
        if not tarih_str:
            tarih_str = today_tr().isoformat()

        # Önce bülteni çek
        raw_trades = self.turib_source.fetch_bulletin_table(tarih_str)
        # Eğer bugün hafta sonu veya seans açılmadıysa geriye doğru 3 gün ara
        if not raw_trades:
            dt = datetime.strptime(tarih_str, "%Y-%m-%d")
            for geri in range(1, 4):
                onceki = (dt - timedelta(days=geri)).strftime("%Y-%m-%d")
                raw_trades = self.turib_source.fetch_bulletin_table(onceki)
                if raw_trades:
                    tarih_str = onceki
                    break

        norm_urun = tr_fold(urun)

        # Ham satırları ayrıştır
        # Beklenen satır formatı: [isin, enstrumanSinifi, oncekiKapanis, enDusuk, enYuksek, agirlikliOrt, kapanis, islemAdedi, miktarKg, hacimTl, lidasAdi, il, ilce, ...]
        kovalar: dict[str, list[dict[str, Any]]] = {}

        for t in raw_trades:
            cols = t.get("raw_cols", [])
            if len(cols) < 13:
                continue

            sinif = cols[2] if len(cols) > 2 else ""
            if norm_urun not in tr_fold(sinif):
                continue

            try:
                # 6: Ağırlıklı Ortalama, 7: Kapanış, 9: Miktar, 10: Hacim, 11: LİDAŞ, 12: İl
                f_str = cols[6] if cols[6] else cols[7]
                fiyat_val = float(f_str.replace(".", "").replace(",", "."))
                m_str = cols[9]
                miktar_val = float(m_str.replace(".", "").replace(",", "."))
                h_str = cols[10]
                hacim_val = float(h_str.replace(".", "").replace(",", ".")) if h_str else 0.0
                if hacim_val <= 0:  # hacim yazılmamış: 0 TL sayılırsa depo ortalaması sahte biçimde ucuzlar
                    hacim_val = fiyat_val * miktar_val
                lidas = cols[11] if len(cols) > 11 and cols[11] else "Genel LİDAŞ"
                il = cols[12] if len(cols) > 12 and cols[12] else "Merkez"
            except (ValueError, IndexError):
                continue

            if fiyat_val <= 0 or miktar_val <= 0:
                continue

            key = f"{il}::{lidas}"
            if key not in kovalar:
                kovalar[key] = []
            kovalar[key].append({
                "fiyat": fiyat_val,
                "miktar": miktar_val,
                "hacim": hacim_val,
                "il": il,
                "lidas": lidas,
            })

        bolgesel_list: list[RegionalPriceGroup] = []
        for key, items in kovalar.items():
            toplam_miktar = sum(x["miktar"] for x in items)
            toplam_hacim = sum(x["hacim"] for x in items)
            ort_fiyat = (toplam_hacim / toplam_miktar) if toplam_miktar > 0 else 0.0
            il = items[0]["il"]
            lidas = items[0]["lidas"]

            bolgesel_list.append(
                RegionalPriceGroup(
                    il=il,
                    lidas_adi=lidas,
                    agirlikli_ortalama_fiyat=round(ort_fiyat, 2),
                    toplam_miktar_kg=round(toplam_miktar, 1),
                    toplam_hacim_tl=round(toplam_hacim, 2),
                    islem_adedi=len(items),
                )
            )

        # Sadece pozitif fiyatı olan geçerli işlemleri al ve fiyata göre sırala
        bolgesel_list = [b for b in bolgesel_list if b.agirlikli_ortalama_fiyat > 0]
        bolgesel_list.sort(key=lambda x: x.agirlikli_ortalama_fiyat)

        firsatlar: list[ArbitrageSpread] = []

        # En ucuz ile en pahalı bölgeler arasındaki spread'leri çıkar
        if len(bolgesel_list) >= 2:
            ucuzlar = bolgesel_list[:3]
            pahalilar = bolgesel_list[-3:]
            pahalilar.reverse()

            for u in ucuzlar:
                for p in pahalilar:
                    if u.il == p.il and u.lidas_adi == p.lidas_adi:
                        continue
                    if u.agirlikli_ortalama_fiyat <= 0:
                        continue
                    brut = round(p.agirlikli_ortalama_fiyat - u.agirlikli_ortalama_fiyat, 2)
                    if brut <= 0:
                        continue

                    net = round(brut - nakliye_maliyeti_tl_kg, 2)
                    net_pct = round((net / u.agirlikli_ortalama_fiyat) * 100, 2) if u.agirlikli_ortalama_fiyat > 0 else 0.0

                    if net > 0.50:
                        seviye = "NET_FARK_0_50_USTU"
                        aciklama = f"{u.il} ({u.lidas_adi}) ortalaması {u.agirlikli_ortalama_fiyat:.2f} TL, {p.il} ({p.lidas_adi}) ortalaması {p.agirlikli_ortalama_fiyat:.2f} TL; {nakliye_maliyeti_tl_kg:.2f} TL/kg nakliye varsayımı sonrası fark {net:.2f} TL/kg."
                    elif net > 0.0:
                        seviye = "NET_FARK_POZITIF"
                        aciklama = f"İki depo arasındaki fiyat farkı {brut:.2f} TL/kg; {nakliye_maliyeti_tl_kg:.2f} TL/kg nakliye varsayımı sonrası {net:.2f} TL/kg."
                    else:
                        seviye = "NET_FARK_YOK"
                        aciklama = f"Fiyat farkı ({brut:.2f} TL/kg), nakliye varsayımını ({nakliye_maliyeti_tl_kg:.2f} TL/kg) aşmıyor."

                    firsatlar.append(
                        ArbitrageSpread(
                            urun=urun,
                            ucuz_il=u.il,
                            ucuz_lidas=u.lidas_adi,
                            ucuz_fiyat=u.agirlikli_ortalama_fiyat,
                            pahali_il=p.il,
                            pahali_lidas=p.lidas_adi,
                            pahali_fiyat=p.agirlikli_ortalama_fiyat,
                            brut_makas_tl_kg=brut,
                            tahmini_nakliye_tl_kg=nakliye_maliyeti_tl_kg,
                            net_arbitraj_tl_kg=net,
                            net_arbitraj_pct=net_pct,
                            firsat_seviyesi=seviye,
                            aciklama=aciklama,
                        )
                    )

        # Nakliye sonrası farka göre sırala
        firsatlar.sort(key=lambda x: x.net_arbitraj_tl_kg, reverse=True)

        # Karşılaştırılacak veri yoksa sonuç cümlesi yazılmaz ("dengede" demek için en az iki depo gerekir).
        if not raw_trades:
            genel_degerlendirme = "Veri yok: TÜRİB günlük bülteni alınamadı."
        elif len(bolgesel_list) < 2:
            genel_degerlendirme = "Veri yok: karşılaştırılacak en az iki lisanslı depo işlemi yok."
        elif firsatlar and firsatlar[0].net_arbitraj_tl_kg > 0:
            top = firsatlar[0]
            genel_degerlendirme = (
                f"TÜRİB bülteninde {top.ucuz_il} ile {top.pahali_il} lisanslı depolarının ortalama fiyatları arasında "
                f"{top.brut_makas_tl_kg:.2f} TL/kg fark ölçüldü; {nakliye_maliyeti_tl_kg:.2f} TL/kg nakliye varsayımı "
                f"düşüldükten sonra {top.net_arbitraj_tl_kg:.2f} TL/kg (%{top.net_arbitraj_pct:.1f}) kalıyor. "
                f"Varsayımlar: {HESAP_VARSAYIMI}."
            )
        else:
            genel_degerlendirme = (
                f"Taranan {len(bolgesel_list)} farklı lisanslı depoda tahmini {nakliye_maliyeti_tl_kg:.2f} TL/kg nakliyeyi "
                f"aşan net fiyat farkı bulunmadı; veri tarihi {tarih_str}."
            )

        return RegionalArbitrageReport(
            tarih=tarih_str if raw_trades else "",  # bülten yoksa sorgulanan gün veri tarihi diye yazılmaz
            urun_filtresi=urun,
            taranan_islem_sayisi=len(raw_trades),
            bolgesel_fiyatlar=bolgesel_list[:15],
            en_iyi_firsatlar=firsatlar[:5],
            genel_degerlendirme=genel_degerlendirme,
            taranan_depo_sayisi=len(bolgesel_list),
        )
