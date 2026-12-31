"""Tarımsal Emtia Ticaret & Depolama Stratejisi Backtest Motoru.

2020-2026 yılları arasındaki gerçek TÜRİB serileri üzerinde;
"Hasatta Spot Sat" vs "3 Ay Depola" vs "6 Ay Depola" vs "9 Ay Depola"
stratejilerini resmî depolama tarifesi, fire kaybı ve finansman faiziyle geriye dönük test eder.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..config import get_logger
from ..formatting import tr_number as _tr_number
from ..sources.turib import TuribSource
from ..turkish import tr_fold

log = get_logger(__name__)

# Resmî lisanslı depo kira tarifesi yaklaşık günlük TL/kg (0.005 TL/kg/gün = 5 TL/Ton/Gün)
VARSAYILAN_KIRA_GUNLUK_TL_KG = 0.005

# Yasal LİDAŞ fire oranları (süreye göre ürün kaybı kesri)
FIRE_ORANLARI = {
    3: 0.0035,  # 3 ay: %0.35 fire
    6: 0.0075,  # 6 ay: %0.75 fire
    9: 0.0115,  # 9 ay: %1.15 fire
}


@dataclass
class StrategyResult:
    strateji_adi: str
    vade_ay: int
    satis_ayi: int
    satis_fiyati: float
    brut_fark_tl_kg: float
    depolama_maliyeti: float
    finansman_maliyeti: float
    fire_maliyeti: float
    toplam_maliyet_tl_kg: float
    net_kar_zarar_tl_kg: float
    net_getiri_pct: float
    spotu_gecti_mi: bool


@dataclass
class SeasonResult:
    sezon_yili: int
    hasat_ayi: int
    hasat_spot_fiyati: float
    stratejiler: list[StrategyResult] = field(default_factory=list)
    kazanan_strateji: str = ""


#: Serinin sınanan ilk hasat sezonu. Son sezon sabit değildir: serinin son yılından okunur.
ILK_SEZON_YILI = 2020

#: Sınanan depolama vadeleri (ay).
VADELER = (3, 6, 9)


@dataclass
class VadeIstatistik:
    """Bir vadenin sayımı. Satış ayı fiyatı olmayan sezon ne paya ne paydaya girer."""

    sezon_sayisi: int  # bu vadenin hesaplanabildiği sezon
    gecen_sayisi: int  # hasat spotunu geçtiği sezon
    veri_olmayan_sayisi: int  # test edilen sezonlardan bu vadede fiyatı olmayan
    ortalama_net_getiri_pct: float | None  # hiç sezon yoksa None (sıfır değil)

    @property
    def kazanma_orani_pct(self) -> float | None:
        return round(self.gecen_sayisi / self.sezon_sayisi * 100, 1) if self.sezon_sayisi else None


def vade_istatistikleri(sezonlar: list[list[tuple[int, float, bool]]]) -> dict[int, VadeIstatistik]:
    """Sezon başına (vade_ay, net_getiri_pct, spotu_gecti_mi) listelerinden vade başına sayım."""
    sonuc: dict[int, VadeIstatistik] = {}
    for vade in VADELER:
        kayitlar = [(g, w) for sezon in sezonlar for v, g, w in sezon if v == vade]
        k = len(kayitlar)
        sonuc[vade] = VadeIstatistik(
            sezon_sayisi=k,
            gecen_sayisi=sum(1 for _, w in kayitlar if w),
            veri_olmayan_sayisi=len(sezonlar) - k,
            ortalama_net_getiri_pct=round(sum(g for g, _ in kayitlar) / k, 2) if k else None,
        )
    return sonuc


@dataclass
class StorageBacktestReport:
    urun_grubu: str
    test_edilen_sezon_sayisi: int
    yillik_faiz_pct: float
    sezon_sonuclari: list[SeasonResult] = field(default_factory=list)
    # None: o vade için hiçbir sezonda fiyat yok.
    strateji_3ay_kazanma_orani_pct: float | None = None
    strateji_6ay_kazanma_orani_pct: float | None = None
    strateji_9ay_kazanma_orani_pct: float | None = None
    ortalama_6ay_net_getiri_pct: float | None = None
    vadeler: dict[int, VadeIstatistik] = field(default_factory=dict)
    en_basarili_strateji: str = ""
    stratejik_tavsiye: str = ""  # alan adı korunur; içerik yalnız ölçülen sonuçtur, tavsiye değildir
    seri_son_tarih: str = ""  # kullanılan fiyat serisinin son işlem günü (verinin tarihi)


#: "4'ünde" gibi okunuş ekleri (sezon sayısı küçüktür; dışındakiler için düz yazım).
_SAYI_EKI = {1: "inde", 2: "sinde", 3: "ünde", 4: "ünde", 5: "inde", 6: "sında", 7: "sinde", 8: "inde",
             9: "unda", 10: "unda"}


def vade_cumlesi(vade: int, sezon: int, gecen: int, veri_yok: int) -> str:
    """'6 ay: 7 sezonun 4'ünde geçti (2 sezonda 6. ay verisi yok)'; hiç sezon yoksa '6 ay: veri yok'."""
    if not sezon:
        return f"{vade} ay: veri yok"
    if not gecen:
        sonuc = f"{sezon} sezonun hiçbirinde geçmedi"
    elif gecen in _SAYI_EKI:
        sonuc = f"{sezon} sezonun {gecen}'{_SAYI_EKI[gecen]} geçti"
    else:
        sonuc = f"{sezon} sezonda {gecen} kez geçti"
    eksik = f" ({veri_yok} sezonda {vade}. ay verisi yok)" if veri_yok else ""
    return f"{vade} ay: {sonuc}{eksik}"


def en_cok_gecen_vade(
    n: int, s3: int, s6: int, s9: int,
    n3: int | None = None, n6: int | None = None, n9: int | None = None,
) -> str:
    """Hasat spotunu en sık geçen vade; oran her vadenin kendi sezon sayısına göredir.

    `n3/n6/n9` verilmezse payda `n`dir. Verisi olmayan vade (payda 0) yarışmaya girmez.
    """
    paydalar = {v: (n if p is None else p) for v, p in ((6, n6), (3, n3), (9, n9))}
    gecen = {6: s6, 3: s3, 9: s9}
    olan = [v for v, p in paydalar.items() if p]
    if not olan:
        return "Veri yok"
    ay = max(olan, key=lambda v: (gecen[v] / paydalar[v], gecen[v]))
    yok = "".join(f" ({v} ay: veri yok)" for v in VADELER if not paydalar[v])
    if gecen[ay] > paydalar[ay] / 2:
        sayim = f" ({gecen[ay]}/{paydalar[ay]} sezon)" if len(set(paydalar.values())) > 1 else ""
        return f"{ay} Ay Depolama Sonrası Satış{sayim}"
    return f"Hiçbir vade sezonların yarısından fazlasında hasat spotunu geçmedi{yok}"


def ozet_cumlesi(
    n: int, faiz_pct: float, s3: int, s6: int, s9: int, ort_6ay: float | None,
    n3: int | None = None, n6: int | None = None, n9: int | None = None,
) -> str:
    """Yalnız sayılan sonucu yazar; yorum ya da öneri cümlesi yok. `n3/n6/n9` verilmezse payda `n`dir."""
    n3, n6, n9 = (n if p is None else p for p in (n3, n6, n9))
    vadeler = "; ".join(vade_cumlesi(v, p, s, n - p) for v, p, s in ((3, n3, s3), (6, n6, s6), (9, n9, s9)))
    if ort_6ay is None or not n6:
        ortalama = "6 ay depolamanın ortalama net getirisi: veri yok."
    else:
        ortalama = f"6 ay depolamanın ortalama net getirisi ({n6} sezon) %{_tr_number(ort_6ay, 1)}."
    return (
        f"{n} hasat sezonunda (yıllık %{faiz_pct:.0f} finansman faizi varsayımı, depo kirası ve fire düşülerek) "
        f"hasat spot satışını geçme sayımı: {vadeler}. {ortalama}"
    )


class StorageStrategyBacktester:
    """TÜRİB tarihsel serilerinde depolama arbitrajını geriye dönük test eden simülatör."""

    def __init__(self) -> None:
        self.turib_source = TuribSource()

    def run_backtest(
        self,
        urun_grubu: str = "BUĞDAY EKMEKLİK",
        yillik_faiz_pct: float = 50.0,
        kira_gunluk_tl_kg: float = VARSAYILAN_KIRA_GUNLUK_TL_KG,
    ) -> StorageBacktestReport:
        seri = self.turib_source.fetch_product_series(urun_grubu)
        if not seri:
            raise ValueError(f"'{urun_grubu}' için geriye dönük test verisi bulunamadı.")

        norm = tr_fold(urun_grubu)
        is_misir = "misir" in norm
        hasat_ayi = 10 if is_misir else 7  # Mısır: Ekim (10), Buğday/Arpa: Temmuz (07)

        # Aylık ortalama fiyatları hesapla: Map["YYYY-MM", ortalamaFiyat]
        aylik_toplam: dict[str, float] = {}
        aylik_adet: dict[str, int] = {}

        for m in seri:
            key = m["date"][:7]
            f = m["avg"] if m["avg"] > 0 else m["close"]
            aylik_toplam[key] = aylik_toplam.get(key, 0.0) + f
            aylik_adet[key] = aylik_adet.get(key, 0) + 1

        def ay_fiyati(yil: int, ay: int) -> float | None:
            key = f"{yil:04d}-{ay:02d}"
            if key in aylik_toplam and aylik_adet[key] > 0:
                return round(aylik_toplam[key] / aylik_adet[key], 4)
            return None

        # Son sezon seriden okunur (sabit liste 2025'te bitiyordu: 2026 hasadı ve sonrası hiç sınanmıyordu).
        # Hasat ayı ya da satış ayı fiyatı henüz olmayan sezon/vade aşağıda zaten atlanır.
        son_yil = max(int(k[:4]) for k in aylik_toplam)
        # Serinin son ayı henüz dolmamış olabilir (4 Ocak'ta "Ocak ortalaması" tek günün fiyatıdır): satış ayı
        # olarak kullanılmaz, o vade "verisi yok" sayılır; sonraki ayın ilk verisi gelince sayıma girer.
        son_ay = max(aylik_toplam)
        yillar = list(range(ILK_SEZON_YILI, max(son_yil, ILK_SEZON_YILI) + 1))
        sezon_sonuclari: list[SeasonResult] = []

        vadeler = [
            ("3 Ay Depolama Sonrası Satış", 3),
            ("6 Ay Depolama Sonrası Satış", 6),
            ("9 Ay Depolama Sonrası Satış", 9),
        ]

        for yil in yillar:
            spot_fiyat = ay_fiyati(yil, hasat_ayi)
            if spot_fiyat is None:
                continue

            strat_sonuclar: list[StrategyResult] = []

            for ad, ay_fark in vadeler:
                hedef_yil = yil
                hedef_ay = hasat_ayi + ay_fark
                if hedef_ay > 12:
                    hedef_ay -= 12
                    hedef_yil += 1

                satis_fiyati = None if f"{hedef_yil:04d}-{hedef_ay:02d}" >= son_ay else ay_fiyati(hedef_yil, hedef_ay)
                if satis_fiyati is None:
                    continue

                gun_sayisi = ay_fark * 30
                fire_orani = FIRE_ORANLARI.get(ay_fark, 0.0075)

                depolama_maliyeti = kira_gunluk_tl_kg * gun_sayisi
                finansman_maliyeti = spot_fiyat * (yillik_faiz_pct / 100.0) * (gun_sayisi / 365.0)
                fire_maliyeti = spot_fiyat * fire_orani
                toplam_maliyet = depolama_maliyeti + finansman_maliyeti + fire_maliyeti

                brut_fark = satis_fiyati - spot_fiyat
                net_kar = brut_fark - toplam_maliyet
                net_getiri = (net_kar / spot_fiyat) * 100.0

                strat_sonuclar.append(
                    StrategyResult(
                        strateji_adi=ad,
                        vade_ay=ay_fark,
                        satis_ayi=hedef_ay,
                        satis_fiyati=round(satis_fiyati, 2),
                        brut_fark_tl_kg=round(brut_fark, 2),
                        depolama_maliyeti=round(depolama_maliyeti, 2),
                        finansman_maliyeti=round(finansman_maliyeti, 2),
                        fire_maliyeti=round(fire_maliyeti, 2),
                        toplam_maliyet_tl_kg=round(toplam_maliyet, 2),
                        net_kar_zarar_tl_kg=round(net_kar, 2),
                        net_getiri_pct=round(net_getiri, 2),
                        spotu_gecti_mi=net_kar > 0,
                    )
                )

            if strat_sonuclar:
                en_iyi = max(strat_sonuclar, key=lambda s: s.net_kar_zarar_tl_kg)
                kazanan = en_iyi.strateji_adi if en_iyi.net_kar_zarar_tl_kg > 0 else "Hasatta Spot Satış (Maliyetleri Karşılamadı)"
                if len(strat_sonuclar) < len(vadeler):  # fiyatı olmayan vade hakkında sonuç söylenmez
                    kazanan += " (yalnız verisi olan vadeler)"

                sezon_sonuclari.append(
                    SeasonResult(
                        sezon_yili=yil,
                        hasat_ayi=hasat_ayi,
                        hasat_spot_fiyati=round(spot_fiyat, 2),
                        stratejiler=strat_sonuclar,
                        kazanan_strateji=kazanan,
                    )
                )

        n = len(sezon_sonuclari)
        if n == 0:
            raise ValueError(f"'{urun_grubu}' için test edilebilecek yeterli hasat sezonu bulunamadı.")

        ist = vade_istatistikleri(
            [[(x.vade_ay, x.net_getiri_pct, x.spotu_gecti_mi) for x in s.stratejiler] for s in sezon_sonuclari]
        )
        i3, i6, i9 = ist[3], ist[6], ist[9]
        sayim = (i3.gecen_sayisi, i6.gecen_sayisi, i9.gecen_sayisi)
        paydalar = (i3.sezon_sayisi, i6.sezon_sayisi, i9.sezon_sayisi)

        en_basarili = en_cok_gecen_vade(n, *sayim, *paydalar)
        tavsiye = ozet_cumlesi(n, yillik_faiz_pct, *sayim, i6.ortalama_net_getiri_pct, *paydalar)

        return StorageBacktestReport(
            urun_grubu=urun_grubu,
            test_edilen_sezon_sayisi=n,
            yillik_faiz_pct=yillik_faiz_pct,
            sezon_sonuclari=sezon_sonuclari,
            strateji_3ay_kazanma_orani_pct=i3.kazanma_orani_pct,
            strateji_6ay_kazanma_orani_pct=i6.kazanma_orani_pct,
            strateji_9ay_kazanma_orani_pct=i9.kazanma_orani_pct,
            ortalama_6ay_net_getiri_pct=i6.ortalama_net_getiri_pct,
            vadeler=ist,
            en_basarili_strateji=en_basarili,
            stratejik_tavsiye=tavsiye,
            seri_son_tarih=max(m["date"] for m in seri),
        )
