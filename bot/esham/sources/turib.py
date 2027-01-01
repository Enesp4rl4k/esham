"""TÜRİB (Türkiye Ürün İhtisas Borsası) ELÜS veri kaynağı.

Elektronik Ürün Senedi (ELÜS) tarımsal emtia piyasası:
  - Endeks serileri: TRBHUB (Hububat), TRBBGD (Buğday), TRBMSR (Mısır), TRBARP (Arpa)
    Uç: /wp-content/turib-api/getendeksmenudata.php?Code={kod} (JSON, UTF-8-SIG)
  - Ürün fiyat serileri: BUĞDAY EKMEKLİK, BUĞDAY MAKARNALIK, MISIR, ARPA vb.
    Uç: /tarihsel-veri/?ProductGroup={urun} (chartData JSON)
  - Günlük bülten: Senet (ISIN), LİDAŞ, İl/İlçe kırılımlı işlemler
    Uç: /gunluk-bulten-2/ (POST getbulletin_date=YYYY-MM-DD&submit=Getir)
  - Lisanslı depolar: /lisansli-depo-isletmesi-isin-kodlari/

Fiyatlar TL/kg, miktarlar kg/ton cinsindendir.
"""
from __future__ import annotations

import json
import re
import urllib.parse
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import requests

from ..background import run_in_daemon
from ..config import default_headers, get_logger, settings
from ..formatting import today_tr
from ..formatting import tr_number as _tr_number
from ..formatting import tr_money as _tr_money
from ..http import retry_get
from ..turkish import tr_fold, tr_upper

log = get_logger(__name__)

TURIB_BASE = "https://www.turib.com.tr"

ENDEKS_KODLARI = {
    "TRBHUB": "TÜRİB Hububat Endeksi",
    "TRBBGD": "TÜRİB Buğday Endeksi",
    "TRBBGDEKM": "TÜRİB Ekmeklik Buğday Endeksi",
    "TRBBGDMAK": "TÜRİB Makarnalık Buğday Endeksi",
    "TRBARP": "TÜRİB Arpa Endeksi",
    "TRBMSR": "TÜRİB Mısır Endeksi",
    "TRBMSR1SN": "TÜRİB Mısır 1. Sınıf Endeksi",
    "TRBMSR2SN": "TÜRİB Mısır 2. Sınıf Endeksi",
}

VARSAYILAN_URUNLER = [
    "BUĞDAY EKMEKLİK",
    "BUĞDAY MAKARNALIK",
    "MISIR",
    "ARPA",
]


def urun_adi(name: str) -> str:
    """Kullanıcının yazdığı ürün adını TÜRİB'in yazımına çevirir: "buğday ekmeklik" / "BUGDAY EKMEKLIK" -> "BUĞDAY EKMEKLİK".

    Python'un ``upper()``'ı "ekmeklik"i "EKMEKLIK" yapar; TÜRİB bu adı tanımaz.
    """
    known = next((u for u in VARSAYILAN_URUNLER if tr_fold(u) == tr_fold(name.strip())), None)
    return known or tr_upper(name.strip())


@dataclass
class TuribIndexValue:
    code: str
    name: str
    price: float
    change_pct: float | None    # önceki muma göre %; önceki mum yoksa None (0 DEĞİL)
    high: float
    low: float
    volume: float               # İşlem hacmi (kg)
    date: str


@dataclass
class TuribProductPrice:
    product: str
    price_tl_kg: float          # Son kapanış veya ağırlıklı ortalama (TL/kg)
    avg_price_tl_kg: float      # Ağırlıklı ortalama (TL/kg)
    change_pct: float | None    # Günlük değişim %; önceki mum yoksa None (0 DEĞİL)
    volume_kg: float            # İşlem hacmi (kg)
    volume_tl: float            # İşlem hacmi (TL)
    high: float
    low: float
    date: str


@dataclass
class TuribSnapshot:
    """TÜRİB ELÜS piyasasının sabah/günlük durum özeti."""
    date: str
    indices: list[TuribIndexValue] = field(default_factory=list)
    products: list[TuribProductPrice] = field(default_factory=list)
    hububat_index: TuribIndexValue | None = None
    total_volume_tl: float = 0.0
    total_volume_tons: float = 0.0
    summary_text: str = ""
    #: Toplamın ait olduğu TEK işlem günü ve o gün işlem gören (toplama giren) ürün sayısı (``latest_day_products``).
    total_volume_date: str = ""
    total_volume_products: int = 0


def _change_pct(current: float, previous: float | None) -> float | None:
    """Önceki mumun fiyatına göre yüzde değişim; iki fiyattan biri yoksa (ya da sıfırsa) None."""
    if previous is None or previous <= 0 or current <= 0:
        return None
    return round((current - previous) / previous * 100, 2)


def change_text(pct: float | None, missing: str = "—") -> str:
    """Değişim metni: ``+1,23%`` / ``-0,50%``; bilinmiyorsa ``missing``."""
    if pct is None:
        return missing
    return f"{'+' if pct >= 0 else ''}{_tr_number(pct)}%"


def _oldest_date(rows: list) -> str:
    """Satırların en eski veri tarihi; satır yoksa ya da birinin tarihi yoksa "" (bilinmiyor)."""
    dates = [r.date for r in rows]
    return min(dates) if dates and all(dates) else ""


def latest_day_products(products: list[TuribProductPrice]) -> tuple[str, list[TuribProductPrice]]:
    """(en yeni veri tarihi, o tarihli ürünler). "Günlük" toplam yalnız bunlardan alınır.

    Her ürünün son satırı kendi son İŞLEM günüdür; ürünler farklı günlerde kalmış olabilir. Hepsini toplamak farklı
    günlerin hacmini tek tarihle damgalar. Hiçbir ürünün tarihi yoksa tarih "" ve tüm ürünler döner (tek çekim).
    """
    day = max((p.date for p in products if p.date), default="")
    return day, [p for p in products if p.date == day] if day else list(products)


class TuribSource:
    """TÜRİB verilerini çeken, parse eden ve hata durumunda toleranslı dönen motor."""

    def __init__(self) -> None:
        self.headers = default_headers()
        self.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
            "Referer": f"{TURIB_BASE}/",
        })

    def fetch_index_series(self, code: str = "TRBHUB") -> list[dict[str, Any]]:
        """Endeks tarihsel serisini döner.
        
        Dönen format: [timestamp, open, high, low, close, avg, volume]
        """
        url = f"{TURIB_BASE}/wp-content/turib-api/getendeksmenudata.php?Code={code}"
        try:
            resp = retry_get(url, headers=self.headers, timeout=settings.http_timeout)
            resp.raise_for_status()
            text = resp.content.decode("utf-8-sig", errors="ignore")
            raw_data = json.loads(text)
            if not isinstance(raw_data, list):
                return []
            
            candles = []
            for item in raw_data:
                if len(item) >= 7:
                    dt = datetime.fromtimestamp(item[0] / 1000.0)
                    candles.append({
                        "date": dt.strftime("%Y-%m-%d"),
                        "open": float(item[1]),
                        "high": float(item[2]),
                        "low": float(item[3]),
                        "close": float(item[4]),
                        "avg": float(item[5]),
                        "volume": float(item[6]),
                    })
            return candles
        except Exception as exc:
            log.warning("TÜRİB endeks (%s) serisi çekilemedi: %s", code, exc)
            return []

    def fetch_latest_index(self, code: str = "TRBHUB") -> TuribIndexValue | None:
        """Belirtilen endeksin son günkü değerini ve değişimini hesaplar."""
        candles = self.fetch_index_series(code)
        if not candles:
            return None

        latest = candles[-1]
        # Tek mumda fiyat kendisiyle kıyaslanmaz: değişim bilinmiyor.
        change_pct = _change_pct(latest["close"], candles[-2]["close"] if len(candles) >= 2 else None)

        name = ENDEKS_KODLARI.get(code, code)
        return TuribIndexValue(
            code=code,
            name=name,
            price=round(latest["close"], 2),
            change_pct=change_pct,
            high=round(latest["high"], 2),
            low=round(latest["low"], 2),
            volume=round(latest["volume"], 2),
            date=latest["date"],
        )

    def fetch_product_series(self, product_group: str) -> list[dict[str, Any]]:
        """Ürün grubu tarihsel serisini çeker. (BUĞDAY EKMEKLİK, MISIR vb.)"""
        encoded = urllib.parse.quote(product_group)
        url = f"{TURIB_BASE}/tarihsel-veri/?ProductGroup={encoded}"
        try:
            resp = retry_get(url, headers=self.headers, timeout=settings.http_timeout)
            resp.raise_for_status()
            html = resp.content.decode("utf-8-sig", errors="ignore")
            match = re.search(r"const chartData = (\[[\s\S]*?\]);", html)
            if not match:
                log.warning("TÜRİB %s için chartData bulunamadı.", product_group)
                return []
            raw_data = json.loads(match.group(1))
            candles = []
            for item in raw_data:
                if len(item) >= 7:
                    dt = datetime.fromtimestamp(item[0] / 1000.0)
                    candles.append({
                        "date": dt.strftime("%Y-%m-%d"),
                        "open": float(item[1]),
                        "high": float(item[2]),
                        "low": float(item[3]),
                        "close": float(item[4]),
                        "avg": float(item[5]),
                        "volume_kg": float(item[6]),
                    })
            return candles
        except Exception as exc:
            log.warning("TÜRİB ürün (%s) serisi çekilemedi: %s", product_group, exc)
            return []

    def fetch_latest_product_price(self, product_group: str) -> TuribProductPrice | None:
        """Bir ürün grubunun en son işlem fiyatını, ağırlıklı ortalamasını ve hacmini hesaplar."""
        candles = self.fetch_product_series(product_group)
        if not candles:
            return None

        latest = candles[-1]
        prev = candles[-2] if len(candles) >= 2 else None
        # Ağırlıklı ortalama varsa onun üzerinden, yoksa kapanış üzerinden değişim
        ref_curr = latest["avg"] if latest["avg"] > 0 else latest["close"]
        ref_prev = None if prev is None else prev["avg"] if prev["avg"] > 0 else prev["close"]
        change_pct = _change_pct(ref_curr, ref_prev)

        vol_kg = latest["volume_kg"]
        vol_tl = vol_kg * ref_curr

        return TuribProductPrice(
            product=product_group,
            price_tl_kg=round(latest["close"], 2),
            avg_price_tl_kg=round(ref_curr, 2),
            change_pct=change_pct,
            volume_kg=round(vol_kg, 1),
            volume_tl=round(vol_tl, 2),
            high=round(latest["high"], 2),
            low=round(latest["low"], 2),
            date=latest["date"],
        )

    def fetch_bulletin_table(self, date_str: str | None = None) -> list[dict[str, Any]]:
        """Günlük bülteni çeker (POST /gunluk-bulten-2/).
        
        date_str YYYY-AA-GG formatında olmalıdır. None verilirse bugünün veya son iş gününün verisini çeker.
        """
        if not date_str:
            date_str = today_tr().isoformat()

        url = f"{TURIB_BASE}/gunluk-bulten-2/"
        data = {"getbulletin_date": date_str, "submit": "Getir"}
        try:
            resp = requests.post(url, data=data, headers=self.headers, timeout=settings.http_timeout)
            resp.raise_for_status()
            return self._parse_bulletin_html(resp.content, date_str)
        except Exception as exc:
            log.warning("TÜRİB günlük bülten (%s) alınamadı: %s", date_str, exc)
            return []

    def _parse_bulletin_html(self, html: str | bytes, date_str: str) -> list[dict[str, Any]]:
        """Bülten HTML tablosunu ayrıştırır (15 sütunlu gerçek senet işlemleri tablosunu alır)."""
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        tables = soup.find_all("table")
        trades = []
        for table in tables:
            rows = table.find_all("tr")
            if not rows:
                continue
            th_cells = rows[0].find_all(["th", "td"])
            # Sadece 14+ sütunlu işlem tablosunu al (Endeks=9, Girişler=8 sütun)
            if len(th_cells) >= 12:
                for row in rows[1:]:
                    cols = [td.get_text(strip=True) for td in row.find_all("td")]
                    if len(cols) >= 12:
                        isin = cols[1]
                        sinif = cols[2]
                        # 6: Ağırlıklı Ortalama, 7: Kapanış, 9: Miktar [KG], 10: Hacim [TL], 11: LİDAŞ, 12: İl
                        trades.append({
                            "date": date_str,
                            "isin": isin,
                            "sinif": sinif,
                            "raw_cols": cols,
                        })
        return trades

    def snapshot(self) -> TuribSnapshot:
        """Sabah raporu veya bülten için komple TÜRİB ELÜS piyasa snapshot'ı üretir (paralel)."""
        from concurrent.futures import as_completed

        indices: list[TuribIndexValue] = []
        products: list[TuribProductPrice] = []

        main_indices = ["TRBHUB", "TRBBGD", "TRBMSR", "TRBARP"]

        # İstekler DAEMON iş parçacıklarında koşar (ThreadPoolExecutor işçileri süreç çıkışında beklenir): bu
        # snapshot'ı bekleyen zaman aşımıyla vazgeçtiyse, yanıt vermeyen TÜRİB süreç çıkışını askıda bırakmaz.
        future_indices = {
            run_in_daemon(lambda c=code: self.fetch_latest_index(c), name=f"turib-{code}"): code
            for code in main_indices
        }
        future_products = {
            run_in_daemon(lambda p=prod: self.fetch_latest_product_price(p), name=f"turib-{prod}"): prod
            for prod in VARSAYILAN_URUNLER
        }

        for f in as_completed(future_indices):
            res = f.result()
            if res:
                indices.append(res)

        for f in as_completed(future_products):
            res = f.result()
            if res:
                products.append(res)

        # Sıralama
        indices.sort(key=lambda x: main_indices.index(x.code) if x.code in main_indices else 99)
        products.sort(key=lambda x: VARSAYILAN_URUNLER.index(x.product) if x.product in VARSAYILAN_URUNLER else 99)

        hububat = next((i for i in indices if i.code == "TRBHUB"), None)

        # Toplam hacim: yalnız EN YENİ işlem gününün ürünleri (farklı günlerin hacmi toplanmaz)
        total_day, total_rows = latest_day_products(products)
        total_tl = sum(p.volume_tl for p in total_rows)
        total_kg = sum(p.volume_kg for p in total_rows)
        total_tons = total_kg / 1000.0

        # Özet metin oluştur
        lines = []
        if hububat:
            lines.append(f"TÜRİB Hububat Endeksi (TRBHUB): {_tr_number(hububat.price)} ({change_text(hububat.change_pct)})")

        prod_summaries = []
        for p in products:
            prod_summaries.append(f"{p.product}: {_tr_number(p.avg_price_tl_kg)} TL/kg ({change_text(p.change_pct)})")
        if prod_summaries:
            lines.append(" | ".join(prod_summaries))

        if total_tons > 0:
            # Ürünler farklı günlerde kalmışsa toplamın hangi güne ait olduğu yazılır.
            mixed = len(total_rows) < len(products) and len(total_day) == 10
            day_label = f"{total_day[8:10]}.{total_day[5:7]}.{total_day[:4]}, " if mixed else ""
            lines.append(
                f"İşlem Hacmi ({day_label}{len(total_rows)}/{len(VARSAYILAN_URUNLER)} ürün): "
                f"{_tr_number(total_tons, 1)} Ton ({_tr_money(total_tl)})"
            )

        summary_text = "\n".join(lines)

        return TuribSnapshot(
            # Veri tarihi satırların kendi tarihidir (karışıksa EN ESKİSİ). Bir satır bile tarihsizse ya da
            # hiç veri yoksa boş: "bugün" yazılmaz.
            date=_oldest_date([*indices, *products]),
            indices=indices,
            products=products,
            hububat_index=hububat,
            total_volume_tl=total_tl,
            total_volume_tons=total_tons,
            summary_text=summary_text,
            total_volume_date=total_day,
            total_volume_products=len(total_rows),
        )
