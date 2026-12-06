"""BIST hisse evreni — ticker, ad, sektör, finansal (banka/sigorta/holding?) bayrağı, watch bayrağı.

İki katman:
1. ``_RAW``: elle derlenmiş 110 satır (BIST 100 ağırlıklı) — ad/sektör/financial burada AÇIK GEÇERSİZ KILMADIR ve
   değişmez (``test_universe_expansion`` denetler).
2. ``bot/esham/data/bist_companies.json``: KAP "BIST Şirketleri" listesi (commit'li, tarihli; ``main bist-companies`` yeniler).
   Kalan şirketler buradan gelir; sektör ``sector_map.SECTOR_MAP`` ile etikete çevrilir. İmport anında ağ çağrısı YOK.

``watch=True`` → Alt Pazar / Yakın İzleme / Piyasa Öncesi İşlem Platformu: sayfası olur, sektör medyanına girmez.
Verisi bulunamayan ticker üretimde atlanır ve ``stocks-nodata.json``'a yazılır (bkz. jobs/publish_stocks).
`financial=True` → FAVÖK/FD/stok oranları hesaplanmaz (bkz. ratios.FINANCIAL_RATIO_KEYS).
"""
from __future__ import annotations

import functools
import json
import re
from typing import Any

from .config import get_logger
from .sector_map import map_sector

log = get_logger(__name__)

# (ticker, şirket adı, sektör, financial)
_RAW: list[tuple[str, str, str, bool]] = [
    # Bankalar
    ("AKBNK", "Akbank", "Bankacılık", True), ("GARAN", "Garanti BBVA", "Bankacılık", True),
    ("ISCTR", "İş Bankası (C)", "Bankacılık", True), ("YKBNK", "Yapı Kredi Bankası", "Bankacılık", True),
    ("HALKB", "Halkbank", "Bankacılık", True), ("VAKBN", "Vakıfbank", "Bankacılık", True),
    ("TSKB", "TSKB", "Bankacılık", True), ("SKBNK", "Şekerbank", "Bankacılık", True),
    ("ALBRK", "Albaraka Türk", "Bankacılık", True), ("QNBTR", "QNB Bank", "Bankacılık", True),
    # Sigorta / finans
    ("AKGRT", "Aksigorta", "Sigorta", True), ("ANSGR", "Anadolu Sigorta", "Sigorta", True),
    ("TURSG", "Türkiye Sigorta", "Sigorta", True), ("ANHYT", "Anadolu Hayat", "Sigorta", True),
    ("ISMEN", "İş Yatırım", "Aracı Kurum", True), ("GLBMD", "Global Menkul", "Aracı Kurum", True),
    # Holdingler
    ("KCHOL", "Koç Holding", "Holding", False), ("SAHOL", "Sabancı Holding", "Holding", False),
    ("DOHOL", "Doğan Holding", "Holding", False), ("AGHOL", "AG Anadolu Grubu", "Holding", False),
    ("ALARK", "Alarko Holding", "Holding", False), ("TKFEN", "Tekfen Holding", "Holding", False),
    ("ENKAI", "Enka İnşaat", "İnşaat", False), ("GSDHO", "GSD Holding", "Holding", False),
    # Sanayi / savunma / otomotiv
    ("THYAO", "Türk Hava Yolları", "Ulaştırma", False), ("PGSUS", "Pegasus", "Ulaştırma", False),
    ("TAVHL", "TAV Havalimanları", "Ulaştırma", False), ("ASELS", "Aselsan", "Savunma", False),
    ("FROTO", "Ford Otosan", "Otomotiv", False), ("TOASO", "Tofaş", "Otomotiv", False),
    ("DOAS", "Doğuş Otomotiv", "Otomotiv", False), ("OTKAR", "Otokar", "Otomotiv", False),
    ("TTRAK", "Türk Traktör", "Otomotiv", False), ("ARCLK", "Arçelik", "Dayanıklı Tüketim", False),
    ("VESTL", "Vestel", "Dayanıklı Tüketim", False), ("VESBE", "Vestel Beyaz Eşya", "Dayanıklı Tüketim", False),
    ("EREGL", "Ereğli Demir Çelik", "Metal", False), ("KRDMD", "Kardemir (D)", "Metal", False),
    ("ISDMR", "İskenderun Demir Çelik", "Metal", False), ("BRSAN", "Borusan Boru", "Metal", False),
    # KOZAL / KOZAA / KERVT: Yahoo Finance .IS için veri döndürmüyor (404/delisted, 13 Kas 2026); KAP pay pazarı
    # listesinde de yoktur → evrende yok.
    ("SASA", "Sasa Polyester", "Kimya", False), ("PETKM", "Petkim", "Kimya", False),
    ("GUBRF", "Gübre Fabrikaları", "Kimya", False), ("HEKTS", "Hektaş", "Kimya", False),
    ("AKSA", "Aksa Akrilik", "Kimya", False), ("TUPRS", "Tüpraş", "Enerji", False),
    ("ASTOR", "Astor Enerji", "Elektrikli Teçhizat", False), ("KONTR", "Kontrolmatik", "Elektrikli Teçhizat", False),
    ("EUPWR", "Europower Enerji", "Elektrikli Teçhizat", False), ("ODAS", "Odaş Elektrik", "Enerji", False),
    ("ENJSA", "Enerjisa Enerji", "Enerji", False), ("AKSEN", "Aksa Enerji", "Enerji", False),
    ("ZOREN", "Zorlu Enerji", "Enerji", False), ("CWENE", "CW Enerji", "Enerji", False),
    ("ALFAS", "Alfa Solar Enerji", "Enerji", False), ("YEOTK", "Yeo Teknoloji", "Enerji", False),
    ("SISE", "Şişecam", "Cam", False), ("CIMSA", "Çimsa", "Çimento", False),
    ("OYAKC", "Oyak Çimento", "Çimento", False), ("AKCNS", "Akçansa", "Çimento", False),
    ("BTCIM", "Batıçim", "Çimento", False), ("NUHCM", "Nuh Çimento", "Çimento", False),
    # Perakende / gıda
    ("BIMAS", "BİM Mağazalar", "Perakende", False), ("MGROS", "Migros", "Perakende", False),
    ("SOKM", "Şok Marketler", "Perakende", False), ("ULKER", "Ülker", "Gıda", False),
    ("AEFES", "Anadolu Efes", "İçecek", False), ("CCOLA", "Coca-Cola İçecek", "İçecek", False),
    ("TATGD", "Tat Gıda", "Gıda", False), ("BANVT", "Banvit", "Gıda", False),
    ("ULUUN", "Ulusoy Un", "Gıda", False), ("TUKAS", "Tukaş", "Gıda", False),
    ("PNSUT", "Pınar Süt", "Gıda", False),
    ("MAVI", "Mavi Giyim", "Perakende", False), ("BIZIM", "Bizim Toptan", "Perakende", False),
    # Telekom / teknoloji
    ("TCELL", "Turkcell", "Telekomünikasyon", False), ("TTKOM", "Türk Telekom", "Telekomünikasyon", False),
    ("LOGO", "Logo Yazılım", "Teknoloji", False), ("MIATK", "Mia Teknoloji", "Teknoloji", False),
    ("REEDR", "Reeder Teknoloji", "Teknoloji", False), ("SMRTG", "Smart Güneş Enerjisi", "Elektrikli Teçhizat", False),
    ("KAREL", "Karel Elektronik", "Teknoloji", False), ("INDES", "İndeks Bilgisayar", "Teknoloji", False),
    # GYO / inşaat / sağlık / diğer
    ("EKGYO", "Emlak Konut GYO", "GYO", False), ("ISGYO", "İş GYO", "GYO", False),
    ("TRGYO", "Torunlar GYO", "GYO", False), ("MPARK", "MLP Sağlık", "Sağlık", False),
    ("LKMNH", "Lokman Hekim", "Sağlık", False), ("SELEC", "Selçuk Ecza Deposu", "Sağlık", False),
    ("DOCO", "DO&CO", "Turizm", False), ("MAALT", "Marmaris Altınyunus", "Turizm", False),
    ("TKNSA", "Teknosa", "Perakende", False), ("KLSER", "Kaleseramik", "İnşaat Malz.", False),
    ("AYGAZ", "Aygaz", "Enerji", False), ("BRISA", "Brisa", "Otomotiv", False),
    ("KORDS", "Kordsa", "Kimya", False), ("ASUZU", "Anadolu Isuzu", "Otomotiv", False),
    ("GWIND", "Galata Wind Enerji", "Enerji", False), ("AKMGY", "Akmerkez GYO", "GYO", False),
    ("AGESA", "Agesa Hayat ve Emeklilik", "Sigorta", True),
    ("ALCAR", "Alarko Carrier", "Dayanıklı Tüketim", False), ("ALGYO", "Alarko GYO", "GYO", False),
    ("CANTE", "Çan2 Termik", "Enerji", False), ("BERA", "Bera Holding", "Holding", False),
    ("TABGD", "TAB Gıda", "Gıda", False), ("GESAN", "Girişim Elektrik", "Elektrikli Teçhizat", False),
    ("KMPUR", "Kimteks Poliüretan", "Kimya", False), ("BRYAT", "Borusan Yatırım", "Holding", False),
    ("ECILC", "Eczacıbaşı İlaç", "Sağlık", False), ("SOKE", "Söke Değirmencilik", "Gıda", False),
]


_SMALL_WORDS = {"ve", "ile"}
_LEGAL_SUFFIX = re.compile(r"\s+(T\.?\s?A\.?\s?Ş\.?|A\.?\s?Ş\.?|ANONİM ŞİRKETİ)\s*$")


def _tr_lower(s: str) -> str:
    return s.replace("I", "ı").replace("İ", "i").lower()


def _tr_upper_first(w: str) -> str:
    if not w:
        return w
    head = {"i": "İ", "ı": "I"}.get(w[0], w[0].upper())
    return head + w[1:]


#: Kısa (≤4 harf) Türkçe sözcükler: bunlar kısaltma sayılmaz, normal yazılır. Listede olmayan ≤4 harfli büyük harfli
#: sözcük (GSD, QNB, ICBC, ADEL...) kısaltma/marka sayılıp BÜYÜK kalır.
_TR_SHORT = frozenset((
    "AĞIR ARAÇ ATA BAK BANK BATI BESİ BİRA BORU BOYA CAM DERİ DIŞ DOĞU ECZA EMEK ET EV EŞYA FİLO FREN GAZ GEMİ GIDA GRUP "
    "HALI HALK HAVA ISI IŞIK JANT KART KENT KOLA MALT MALİ MAVİ OTEL PARK PRES SAAT SU SUNİ SÜT TANI UN UNLU UZAY VANA "
    "VİNÇ YAPI YEM YENİ ÇATI ÇAY ÇİT ÖZEL ÜSTÜ İLAÇ İÇ İŞ İŞÇİ ŞİŞE TAŞ TÜRK ORMA ODAŞ AKİŞ AKIN KOÇ SÖKE ÖMER ÖZSU ÖZAK "
    "ÜÇAY ÜNLÜ TURK VE İLE").split())
#: "I" içeren ama Türkçe olmayan sözcükler (ünlü uyumu bozuk yabancı/marka): ı yerine i, düz büyük/küçük harf.
_FOREIGN = frozenset("AKTIENGESELLSCHAFT CARRIER CREDITWEST GIPTA GRAINTURK GRANITE INGRAM INVEO INVESTCO ISUZU MARTI WIND".split())


def _case_word(w: str, first: bool) -> str:
    if w in _SMALL_WORDS_UP and not first:
        return w.lower().replace("İ", "i")
    if "." in w or any(ch.isdigit() for ch in w) or "&" in w:
        return w  # A.V.O.D., T.A.O., ÇAN2, 1000: olduğu gibi
    letters = [ch for ch in w if ch.isalpha()]
    if len(letters) <= 4 and w not in _TR_SHORT:
        return w  # kısaltma/marka
    if w in _FOREIGN or any(ch in w for ch in "QWX"):
        return w[:1].upper() + w[1:].lower()
    low = _tr_lower(w)
    return _tr_upper_first(low)


_SMALL_WORDS_UP = {"VE", "İLE"}


def display_name(title: str) -> str:
    """KAP ünvanı ("AKBANK T.A.Ş.") → site adı: hukuki ek atılır; KAP yalnızca BÜYÜK HARF verdiği için kısaltmalar
    (≤4 harf, noktalı, rakamlı) büyük kalır, Türkçe sözcükler Türkçe kurallarla ("I"→ı, "İ"→i), yabancı sözcükler
    düz kuralla yazılır. Ad kırpılmaz."""
    t = _LEGAL_SUFFIX.sub("", title.strip())
    return " ".join(_case_word(w, i == 0) for i, w in enumerate(t.split()))


@functools.cache
def _build() -> tuple[tuple[tuple[tuple[str, Any], ...], ...], tuple[str, ...]]:
    from .sources.bist_companies import load

    kap = {r["ticker"]: r for r in load()["rows"]}
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for ticker, name, sector, financial in _RAW:
        if ticker in seen:
            continue
        seen.add(ticker)
        k = kap.get(ticker)
        rows.append({"ticker": ticker, "name": name, "sector": sector, "financial": financial,
                     "watch": bool(k and k["watch"]), "market": k["market"] if k else None})
    unmapped: list[str] = []
    for ticker in sorted(kap):
        if ticker in seen:
            continue
        k = kap[ticker]
        mapped = map_sector(k["sector"])
        if mapped is None:
            unmapped.append(ticker)  # sektörü etikete çevrilemeyen şirket uydurma etiketle yayınlanmaz
            continue
        seen.add(ticker)
        rows.append({"ticker": ticker, "name": display_name(k["title"]), "sector": mapped[0], "financial": mapped[1],
                     "watch": bool(k["watch"]), "market": k["market"]})
    return tuple(tuple(r.items()) for r in rows), tuple(unmapped)


def load_universe() -> list[dict[str, object]]:
    rows, unmapped = _build()
    if unmapped:
        log.warning("KAP sektörü etikete çevrilemedi, evrene alınmadı (%d): %s", len(unmapped), ", ".join(unmapped))
    return [dict(r) for r in rows]


def is_financial(ticker: str) -> bool:
    t = ticker.strip().upper()
    return any(u["ticker"] == t and u["financial"] for u in load_universe())
