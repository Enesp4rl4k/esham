"""Makro ve sektör fiyat hareketlerinden otomatik haber tetikleyici.

Tasarım: Her tarama turunda GlobalMacroSource ve SectorSource'dan anlık veri çeker,
önceki değerlerle karşılaştırır. Eşiği aşan hareketler `MarketEvent` listesi olarak
döner — bunlar NewsStream kuyruğuna eklenir ve AI analiz raporu + tweet olarak yayınlanır.

Haber türleri:
- MAKRO_HAREKET : VIX sıçraması, faiz hareketi, dolar/TL değişimi, altın rallisi vb.
- SEKTÖR_HAREKET: BIST sektör endeksinde güçlü yükseliş veya sert düşüş
- BIST_HAREKET  : XU100 endeksinde ani sert hareket
- HISSE_HAREKET : BIST-30 watchlist hisselerinde bireysel fiyat alarmı (±3%)

Her enstrüman için eşikler ENV değişkeniyle ayarlanabilir; varsayılanlar gerçekçi
piyasa eşikleri (örn. VIX %5+, ABD 10Y 5 baz puan+, altın %0.8+).
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Literal

from .. import translation as _translation
from ..config import get_logger
from ..formatting import TR_TZ, parse_tr_pct, tr_date, tr_datetime, tr_number, tr_pct
from ..translation import ensure_turkish, is_mostly_english, looks_untranslated, translate_to_turkish
from .global_macro import GlobalMacroSource, MacroTicker
from .sector import SectorMove, SectorSource

log = get_logger(__name__)

# ---- eşikler (ENV override ile ayarlanabilir) ----------------------------------

def _env_float(key: str, default: float) -> float:
    try:
        return float(os.getenv(key, str(default)))
    except ValueError:
        return default


# Her sembol için "haber tetiklensin" minimum değişim eşikleri (%)
THRESHOLDS: dict[str, float] = {
    # ABD 10Y eşiği YÜZDE PUAN farkıdır (0,04 = 4 baz puan); eskiden yüzde değişimle (göreli) kıyaslanıyordu
    # ve %4,9 faizde 0,2 baz puanlık oynamada bile tetikleniyordu. Bkz. macro_move_size.
    "ABD 10Y":  _env_float("ESHAM_THRESH_ABD10Y",   0.04),
    "EUR/USD":  _env_float("ESHAM_THRESH_EURUSD",    0.30),   # %0.30
    "USD/TRY":  _env_float("ESHAM_THRESH_USDTRY",    0.50),   # %0.50 — Dolar/TL
    "ALTIN":    _env_float("ESHAM_THRESH_ALTIN",     0.80),   # %0.80
    "VIX":      _env_float("ESHAM_THRESH_VIX",       5.00),   # %5.00 (VIX oynak)
    "BRENT":    _env_float("ESHAM_THRESH_BRENT",     1.00),   # %1.00
    "Bitcoin":  _env_float("ESHAM_THRESH_BTC",       1.50),   # %1.50
    "Ethereum": _env_float("ESHAM_THRESH_ETH",       2.00),   # %2.00
    "Solana":   _env_float("ESHAM_THRESH_SOL",       2.50),   # %2.50
    "Ripple":   _env_float("ESHAM_THRESH_XRP",       3.00),   # %3.00
}

# Sektör endeksi eşiği
SECTOR_THRESHOLD: float = _env_float("ESHAM_THRESH_SECTOR", 2.0)   # %2.0
# BIST XU100 endeks günlük hareket eşiği
BIST_THRESHOLD: float = _env_float("ESHAM_THRESH_BIST", 1.5)       # %1.5

# Makro (yabancı borsa) verisinin "olay" sayılabileceği en büyük yaş (saat). Koşular 09:05–18:50 TSİ arasındadır;
# DAX ~19:30, ABD borsaları 23:00/00:00 TSİ'de kapanır. 18 saat, son kapanışın ertesi sabahki ilk koşuda BİR KEZ
# (veri zamanıyla) raporlanmasına izin verir; tatil/hafta sonu boyunca aynı kapanış yeniden "olay" olmaz.
MACRO_EVENT_MAX_AGE_HOURS: float = _env_float("ESHAM_EVENT_MAX_AGE_HOURS", 18.0)

# İçeriği Türkçe olan RSS kaynakları: başlık/gövde çevrilmez. Listede OLMAYAN her kaynak yabancı dilde sayılır ve
# başlığı her zaman çevrilir (bkz. NewsDetector._turkish_headline).
TURKISH_SOURCES = frozenset({"AA Ekonomi", "Sabah Ekonomi", "Hürriyet Ekonomi", "Investing.com TR"})

# Çevrilemeyen haber (başlık ya da gövde) en çok bu kadar koşuda yeniden denenir, sonra bırakılır.
MAX_TRANSLATION_ATTEMPTS = 3
# Çeviriye gönderilen açıklamanın üst sınırı (karakter): RSS açıklaması makalenin tamamı olabilir; çok uzun
# istek servis tarafından reddedilir ve haber hiç yayınlanamaz.
MAX_DETAILS_CHARS = 1500
# Çeviride AYNEN geri dönen açıklama bu kadar kısaysa ve neredeyse yalnız özel ad/sayıdan oluşuyorsa (şirket adı,
# sembol, dönem) çevrilecek bir şey yoktur: açıklama atılır, haber başlıkla yayınlanır.
NAMES_ONLY_MAX_CHARS = 80

_NEWS_KEY_PREFIXES = ("news:", "cryptonews:", "tech:")
_DATA_TIME_RE = re.compile(r"veri zamanı:\s*(\d{2})\.(\d{2})\.(\d{4})")
_SOURCE_LINK_RE = re.compile(r"\*\*Kaynak:\*\*\s*\[[^\]]*\]\((https?://[^)\s]+)\)")

EventKind = Literal["MAKRO_HAREKET", "SEKTÖR_HAREKET", "BIST_HAREKET", "SON_DAKIKA", "KRIPTO_HAREKET", "TEKNOLOJI_HAREKET"]


@dataclass
class MarketEvent:
    """Otomatik tespit edilen tek bir piyasa gelişmesi.

    kind      — olayın türü (MAKRO_HAREKET / SEKTÖR_HAREKET / BIST_HAREKET)
    label     — insan okunur kısa ad (ör. "VIX", "Bankacılık", "XU100")
    change_pct— tespit anındaki % değişim (negatif = düşüş)
    value_str — enstrümanın güncel değer metni (ör. "2.340 $")
    change_str— biçimlendirilmiş değişim metni (ör. "+5,2%")
    headline  — AI prompt'una ve tweet başlığına hazır açıklama
    key       — tekrar tespiti engellemek için benzersiz anahtar
    details   — haberin tam açıklaması veya piyasa/teknik veri detayları
    source_url— haberin orijinal bağlantısı
    source_name— haber kaynağının adı
    """

    kind: EventKind
    label: str
    change_pct: float
    value_str: str
    change_str: str
    headline: str
    key: str
    tags: list[str] = field(default_factory=list)
    details: str = ""
    source_url: str = ""
    source_name: str = ""

    custom_category: str = ""

    @property
    def emoji(self) -> str:
        if self.kind == "SON_DAKIKA":
            return "🚨"
        if self.kind == "TEKNOLOJI_HAREKET":
            return "⚡"
        if self.kind == "KRIPTO_HAREKET":
            return "🪙"
        if self.kind == "MAKRO_HAREKET":
            return "🌍"
        if self.kind == "SEKTÖR_HAREKET":
            return "📊"
        return "📈" if self.change_pct >= 0 else "📉"

    @property
    def category(self) -> str:
        if self.custom_category:
            return self.custom_category
        if self.kind == "TEKNOLOJI_HAREKET":
            return "teknoloji"
        if self.kind == "KRIPTO_HAREKET":
            return "kripto"
        if self.kind in ("SEKTÖR_HAREKET", "BIST_HAREKET", "HISSE_HAREKET"):
            return "bist"
        if self.kind == "SON_DAKIKA":
            return "gundem"
        return "global"


# ---- yardımcı formatlayıcılar ---------------------------------------------------
# Başlıklar yalnız veriyi aktarır: ne olduğu (önceki kapanışa göre değişim), değeri ve zamanı. "güçlü/sert"
# gibi nitelemeler ve "yükseldi/geriledi" gibi tamamlanmış hareket bildiren fiiller kullanılmaz (gün içi veri
# için yanlış zaman kipi olur).

def _fmt_pct(pct: float) -> str:
    return tr_pct(pct)


def _now() -> datetime:
    return datetime.now(TR_TZ)


def _data_day(as_of: object) -> str | None:
    """Verinin ait olduğu Türkiye takvim günü (YYYY-AA-GG); bilinmiyorsa None.

    ``as_of``: datetime (son işlem zamanı), date (son barın günü) ya da hazır gün metni olabilir.
    """
    if as_of is None or as_of == "":
        return None
    if isinstance(as_of, str):
        return as_of[:10]
    if hasattr(as_of, "hour"):  # datetime
        aware = as_of if as_of.tzinfo else as_of.replace(tzinfo=timezone.utc)  # type: ignore[union-attr]
        return aware.astimezone(TR_TZ).date().isoformat()
    return as_of.isoformat()  # type: ignore[attr-defined]


def _weekday_age(as_of: datetime, now: datetime) -> timedelta:
    """``as_of``'tan ``now``'a geçen süre; hafta sonu (Cumartesi 00:00 – Pazartesi 00:00 TSİ) SAYILMAZ.

    Koşular yalnız hafta içidir: Cuma akşamı kapanan borsanın (DAX, ABD) kapanışı Pazartesi sabahı 57 saatlik
    olur ve düz yaş kuralıyla hiç raporlanmazdı. Resmî tatiller sayılır (tatilde eskiyen veri eski kalır).
    """
    start, end = as_of.astimezone(TR_TZ), now.astimezone(TR_TZ)
    if end <= start:
        return end - start
    skipped = timedelta(0)
    day = start.replace(hour=0, minute=0, second=0, microsecond=0)
    while day < end:
        nxt = day + timedelta(days=1)
        if day.weekday() >= 5:
            skipped += min(nxt, end) - max(day, start)
        day = nxt
    return (end - start) - skipped


def _is_recent(as_of: datetime | None, now: datetime) -> bool:
    """Makro veri hâlâ "yeni" mi: zamanı biliniyor ve hafta sonu sayılmadan MACRO_EVENT_MAX_AGE_HOURS'tan eski
    (ya da gelecekte) değil."""
    if as_of is None:
        return False
    aware = as_of if as_of.tzinfo else as_of.replace(tzinfo=timezone.utc)
    age = _weekday_age(aware, now)
    return timedelta(hours=-1) <= age <= timedelta(hours=MACRO_EVENT_MAX_AGE_HOURS)


def _names_only(text: str) -> bool:
    """Kısa ve harf içeren kelimelerinin hemen hepsi özel ad/kısaltma (büyük harfle başlayan) olan metin mi?

    Yalnız çevirinin aynen geri verdiği açıklamayı atmak için kullanılır; emin olunamayan her durumda False.
    """
    if not text or len(text) > NAMES_ONLY_MAX_CHARS:
        return False
    words = [w for w in re.findall(r"[^\W\d_]+", text) if len(w) > 1]
    if not words:
        return bool(re.search(r"\d", text))  # yalnız sayı/sembol
    lower = [w for w in words if not w[0].isupper()]
    return not lower or (len(words) >= 5 and len(lower) == 1 and len(lower[0]) <= 3)


def _dedup_key(prefix: str, label: str, day: str | None = None) -> str:
    """Aynı enstrüman için VERİ GÜNÜ başına en fazla bir kez tetikleme anahtarı.

    Kullanıcı kuralı: Gün içi aynı varlık hakkında (yön değişse dahi) tek bir
    kaliteli paylaşım yeterlidir; mükerrer paylaşım ASLA yapılmaz.

    ``day`` verinin günüdür (``_data_day``), koşunun günü DEĞİL: eskiden koşunun UTC günü kullanılıyordu ve
    borsa kapalıyken aynı son kapanış her yeni günde yeni bir anahtarla yeniden yayınlanıyordu. Yalnız veri
    zamanı taşımayan kaynakta (7/24 işlem gören kripto) ``day`` verilmez ve koşunun UTC günü kullanılır.
    """
    if day is None:
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return f"{prefix}:{label}:{day}"


def macro_move_size(ticker: MacroTicker) -> float:
    """Eşikle kıyaslanan büyüklük: faizde yüzde PUAN farkı, diğerlerinde yüzde değişim (mutlak)."""
    pts = ticker.change_points
    if ticker.is_rate:
        return abs(pts) if pts is not None else 0.0
    return abs(ticker.change_pct) if ticker.change_pct is not None else 0.0


# ---- olay oluşturucular ---------------------------------------------------------

_MACRO_NAMES = {"VIX": "VIX endeksi", "ABD 10Y": "ABD 10 yıllık tahvil faizi", "ALTIN": "Altın (COMEX vadeli)",
                "BRENT": "Brent petrol (vadeli)"}


def _macro_event(ticker: MacroTicker) -> MarketEvent:
    name = _MACRO_NAMES.get(ticker.label, ticker.label)
    change = ticker.change_report
    headline = f"{name} önceki kapanışa göre {change} ({ticker.value_str})."
    when = f" (veri zamanı: {tr_datetime(ticker.as_of)})" if ticker.as_of else ""
    details = f"{name} son değeri {ticker.value_str}{when}; önceki kapanışa göre değişim {change}."

    tags = ["Makro", ticker.label.replace("/", ""), "Küresel"]
    return MarketEvent(
        kind="MAKRO_HAREKET",
        label=ticker.label,
        change_pct=ticker.change_pct,
        value_str=ticker.value_str,
        change_str=change,
        headline=headline,
        key=_dedup_key("macro", ticker.label, ticker.session_day),
        tags=tags,
        details=details,
    )


def _sector_event(move: SectorMove) -> MarketEvent:
    when = f" (veri tarihi: {tr_date(move.as_of)})" if move.as_of else ""
    headline = f"BIST {move.name} sektör endeksi önceki kapanışa göre {move.change_str}{when}."
    tags = ["Sektör", move.name, "BIST"]
    return MarketEvent(
        kind="SEKTÖR_HAREKET",
        label=move.name,
        change_pct=move.change_pct,
        value_str=move.change_str,
        change_str=move.change_str,
        headline=headline,
        key=_dedup_key("sector", move.code, _data_day(move.as_of)),
        tags=tags,
    )


# ---- ana dedektör sınıfı --------------------------------------------------------

class NewsDetector:
    """Her `scan()` çağrısında yeni tetikleyici olayları döner.

    Aynı olay ikinci kez döndürülmez:
    - Makro/sektör/BIST/hisse olayları VERİ GÜNÜNE göre anahtarlanır, durum dosyasında 7 gün tutulur.
    - Haber olayları bağlantıya göre anahtarlanır, durum dosyasında 14 gün tutulur.

    "Görüldü" işareti (KAP tarafındaki desenle aynı): `scan()` bir olayı döndürdüğünde anahtar yalnız BELLEKTE
    "beklemede" tutulur (aynı süreçte ikinci kez kuyruğa girmesin). Kalıcı işaret yayın sonucuna göre konur:
    yayınlandı/mükerrer → `confirm()`; yayınlanamadı → `release()` (sonraki tarama yeniden bulur). Eskiden işaret
    yayından ÖNCE yazılıyordu: kuyrukta kalan ya da yayını hata veren olay sessizce kayboluyordu.
    Kalıcı karar olan elemeler (önemsiz haber) ise hemen işaretlenir.
    """

    def __init__(self) -> None:
        from ..state import get_state
        self._state = get_state()
        # Makro/sektör/bist/hisse olayları — artık diske kalıcı (1 günlük TTL).
        # Bellekte tutulduğunda GitHub Actions her çalıştırmasında sıfırlanıyor ve
        # aynı sektör/makro olay günde onlarca kez paylaşılıyordu.
        self._seen_keys: set[str] = self._state.load_seen_market_events()
        # Haberler için kalıcı seen set (14 günlük TTL)
        self._seen_news_keys: set[str] = self._state.load_seen_news()
        # scan()'in döndürdüğü, yayın sonucu henüz belli olmayan olaylar (yalnız bellekte).
        self._pending: set[str] = set()
        # Disk korumasından (bugünün rapor dosyaları) türetilen anahtarlar: yalnız bu süreçte geçerli, durum
        # dosyasına YAZILMAZ (yazılırsa tahmini anahtarlar 7 gün kalır ve sonraki günün verisini yutar).
        self._guard_keys: set[str] = set()
        # Bu koşuda çevrilemediği için yayınlanmayan haber sayısı (koşu sonu özeti için).
        self.translation_drops: int = 0
        # Disk üzerindeki bugün yayınlanmış raporları seen set'e ekle (CI/stateless konteyner koruması)
        self._populate_seen_from_disk_reports()

        self._macro_src = GlobalMacroSource()
        self._sector_src = SectorSource()
        from .bist import BistSource  # noqa: PLC0415
        from .global_news import GlobalNewsSource
        from .crypto import CryptoSource
        from ..ai.analyzer import MarketAIAnalyzer
        self._bist_src = BistSource()
        self._global_news_src = GlobalNewsSource()
        self._crypto_src = CryptoSource()
        self._ai = MarketAIAnalyzer()
        # Kripto haber kaynağı ayrı instance (farklı RSS URL'leri)
        from .global_news import CRYPTO_NEWS_SOURCES
        self._crypto_news_src = GlobalNewsSource(CRYPTO_NEWS_SOURCES)
        # Bireysel hisse watchlist
        from .watchlist import fetch_watchlist_moves, STOCK_ALERT_THRESHOLD
        self._fetch_watchlist = fetch_watchlist_moves
        self._watchlist_threshold = STOCK_ALERT_THRESHOLD


    # ---- "görüldü" işareti ----------------------------------------------------------

    def _known(self, key: str) -> bool:
        return (key in self._seen_keys or key in self._seen_news_keys
                or key in getattr(self, "_pending", ()) or key in getattr(self, "_guard_keys", ()))

    def _hold(self, key: str) -> None:
        """Olay kuyruğa gidiyor: yayın sonucu gelene kadar yalnız bellekte beklemede."""
        self._pending.add(key)

    def _mark(self, key: str) -> None:
        """Kalıcı karar: anahtar durum dosyasına yazılır, bir daha olay üretilmez."""
        self._pending.discard(key)
        self._seen_keys.add(key)
        if key.startswith(_NEWS_KEY_PREFIXES):
            self._seen_news_keys.add(key)
            self._state.save_seen_news(self._seen_news_keys)
        else:
            self._state.save_seen_market_events(self._seen_keys)

    def confirm(self, event: MarketEvent) -> None:
        """Olay yayınlandı (ya da kalıcı olarak bırakıldı): bir daha üretilmez."""
        if event.key:
            self._mark(event.key)

    def release(self, event: MarketEvent) -> None:
        """Olay yayınlanamadı: işaret konmaz, sonraki tarama yeniden bulur."""
        self._pending.discard(event.key)

    def _populate_seen_from_disk_reports(self) -> None:
        """Disk üzerindeki bugün yayınlanmış raporları tarayarak seen set'e ekler.

        Bu koruma sayesinde:
        - GitHub Actions yeni/temiz bir container'da başlasa dahi,
        - veya state dosyası silinse dahi,
        bugün web sitesine commit edilmiş hiçbir varlık/haber ikinci kez paylaşılmaz.

        Rapor dosyası YAYIN gününü taşır; makro anahtarı ise VERİ gününe göredir (bugün yayınlanan rapor dünkü
        kapanışı anlatıyor olabilir). Veri günü rapor gövdesindeki "veri zamanı" satırından okunur (borsanın
        yerel günü TSİ gününden bir gün geride olabilir: o gün ve bir öncesi); satır yoksa bugün ve dün
        varsayılır. Bu anahtarlar TAHMİNDİR: yalnız bellekte (`_guard_keys`) tutulur, durum dosyasına yazılmaz.
        Haberin bağlantısı raporda ayrı bir alan olarak DEĞİL, gövdedeki "**Kaynak:** [ad](bağlantı)" satırında
        durur; bağlantı kesin bilgidir ve kalıcı kümeye eklenir.
        """
        try:
            now = _now()
            days = sorted({now.date().isoformat(), (now.date() - timedelta(days=1)).isoformat(),
                           now.astimezone(timezone.utc).date().isoformat()})
            file_days = sorted({now.date().isoformat(), now.astimezone(timezone.utc).date().isoformat()})
            from ..config import settings
            reports_dir = settings.content_dir
            if not reports_dir.exists():
                return
            guard = self._guard_keys
            report_files = [f for day in file_days for f in reports_dir.glob(f"{day}-*.json")]
            for report_file in report_files:
                fname = report_file.stem.lower()
                try:
                    data = json.loads(report_file.read_text(encoding="utf-8"))
                except Exception:
                    data = {}
                if not isinstance(data, dict):
                    data = {}
                macro_days = days
                if m := _DATA_TIME_RE.search(data.get("body") or ""):
                    try:
                        data_day = datetime(int(m.group(3)), int(m.group(2)), int(m.group(1))).date()
                        macro_days = [data_day.isoformat(), (data_day - timedelta(days=1)).isoformat()]
                    except ValueError:
                        pass
                for macro_name, macro_lbl in (
                    ("nasdaq", "NASDAQ"),
                    ("s-p-500", "S&P 500"),
                    ("dow-jones", "Dow Jones"),
                    ("dax", "DAX"),
                    ("sanghay", "ŞANGHAY"),
                    ("vix", "VIX"),
                    ("altin", "ALTIN"),
                    ("brent", "BRENT"),
                    ("dolar", "USD/TRY"),
                    ("usd-try", "USD/TRY"),
                    ("eur-usd", "EUR/USD"),
                    ("abd-10y", "ABD 10Y"),
                    ("abd-10-yillik", "ABD 10Y"),
                ):
                    if macro_name in fname:
                        for day in macro_days:
                            guard.add(f"macro:{macro_lbl}:{day}")

                for crypto_label, crypto_sym in (
                    ("bitcoin", "BTC-USD"),
                    ("ethereum", "ETH-USD"),
                    ("solana", "SOL-USD"),
                    ("ripple", "XRP-USD"),
                ):
                    if crypto_label in fname:
                        for day in file_days:
                            guard.add(f"crypto:{crypto_sym}:{day}")

                if "bist-seans-acilisi" in fname or "xu100" in fname:
                    for day in file_days:
                        guard.add(f"bist:XU100:{day}")

                try:
                    for tag in data.get("tags", []):
                        if len(tag) in (4, 5) and tag.isupper():
                            for day in file_days:
                                guard.add(f"hisse:{tag}:{day}")
                                guard.add(f"sector:{tag}:{day}")
                    links = _SOURCE_LINK_RE.findall(data.get("body") or "")
                    if data.get("source_url"):
                        links.append(data["source_url"])
                    for src_url in links:
                        norm = src_url.split("?")[0].rstrip("/")
                        self._seen_news_keys.add(f"news:{norm}")
                        self._seen_news_keys.add(f"tech:{norm}")
                        self._seen_news_keys.add(f"cryptonews:{norm}")
                except Exception:
                    pass
        except Exception as exc:
            log.warning("Disk raporlarından seen kümesi yüklenirken hata: %s", exc)

    def scan(self) -> list[MarketEvent]:
        """Tüm kaynakları tarar; yeni tetikleyici olayları listeler."""
        events: list[MarketEvent] = []
        events.extend(self._scan_macro())
        events.extend(self._scan_sectors())
        events.extend(self._scan_bist())
        events.extend(self._scan_watchlist())
        events.extend(self._scan_global_news())
        events.extend(self._scan_crypto())
        events.extend(self._scan_crypto_news())
        events.extend(self._scan_tech_news())
        self._settle_service_failures()
        return events

    # ---- makro tarama -----------------------------------------------------------

    def _scan_macro(self) -> list[MarketEvent]:
        events: list[MarketEvent] = []
        try:
            snap = self._macro_src.snapshot()
        except Exception as exc:
            log.warning("Makro tarama hatası: %s", exc)
            return events

        now = _now()
        for ticker in snap.tickers:
            threshold = THRESHOLDS.get(ticker.label, 1.0)
            if macro_move_size(ticker) < threshold:
                continue
            # Veri zamanı bilinmeyen ya da eski (borsa kapalı: tatil/hafta sonu) hareket "yeni olay" değildir.
            if not _is_recent(ticker.as_of, now):
                log.info("Makro hareket var ama veri güncel değil (%s, veri zamanı: %s); olay üretilmedi.",
                         ticker.label, ticker.as_of_str)
                continue
            event = _macro_event(ticker)
            if self._known(event.key):
                continue
            self._hold(event.key)
            events.append(event)
            log.info(
                "Makro olay tespit edildi: %s %s (eşik: ±%.2f%%)",
                ticker.label, ticker.change_str, threshold,
            )

        return events

    # ---- BIST endeks tarama -----------------------------------------------------

    def _scan_bist(self) -> list[MarketEvent]:
        """XU100 günlük %BIST_THRESHOLD+ hareket ettiğinde olay üretir."""
        events: list[MarketEvent] = []
        try:
            summary = self._bist_src.market_summary()
        except Exception as exc:
            log.warning("BIST endeks tarama hatası: %s", exc)
            return events

        if summary is None:
            return events
        pct = summary.change_pct if summary.change_pct is not None else parse_tr_pct(summary.change)
        if pct is None:
            return events

        if abs(pct) < BIST_THRESHOLD:
            return events

        # Son işlem zamanı bilinmiyorsa olay üretilmez: zamansız bir fiyatı "güncel" diye yazmayız.
        if summary.as_of is None:
            log.info("BIST hareketi var ama son işlem zamanı bilinmiyor; olay üretilmedi.")
            return events
        # Son işlem bugünün seansına ait değilse (seans öncesi, tatil) dünkü kapanış "yeni olay" değildir.
        day = _data_day(summary.as_of)
        if day != _now().date().isoformat():
            log.info("BIST hareketi bugünün seansına ait değil (veri günü: %s); olay üretilmedi.", day)
            return events
        key = _dedup_key("bist", summary.index, day)
        if self._known(key):
            return events
        self._hold(key)

        headline = (
            f"BIST {summary.index} endeksi önceki kapanışa göre {_fmt_pct(pct)}; "
            f"son işlem {summary.price} ({tr_datetime(summary.as_of)})."
        )
        event = MarketEvent(
            kind="BIST_HAREKET",
            label=summary.index,
            change_pct=pct,
            value_str=summary.price,
            change_str=_fmt_pct(pct),
            headline=headline,
            key=key,
            tags=["BIST", summary.index, "Borsa"],
            source_name=summary.source,
        )
        events.append(event)
        log.info(
            "BIST endeks olayı tespit edildi: %s %s (eşik: ±%.2f%%)",
            summary.index, _fmt_pct(pct), BIST_THRESHOLD,
        )
        return events

    # ---- bireysel hisse watchlist tarama ----------------------------------------

    def _scan_watchlist(self) -> list[MarketEvent]:
        """BIST-30 watchlist hisselerini tarar; ±3%+ hareket edenleri olaya dönüştürür."""
        events: list[MarketEvent] = []
        try:
            moves = self._fetch_watchlist(self._watchlist_threshold)
        except Exception as exc:
            log.warning("Watchlist tarama hatası: %s", exc)
            return events

        today = _now().date().isoformat()
        for move in moves:
            # Fiyatın işlem günü bilinmiyorsa ya da bugün değilse (seans öncesi, tatil) olay üretilmez.
            if move.price_date != today:
                log.info("Hisse hareketi bugünün seansına ait değil (%s, işlem günü: %s); olay üretilmedi.",
                         move.ticker, move.price_date or "bilinmiyor")
                continue
            # "hacim" alanı 3 aylık ORTALAMA hacimdir; günün hacmi gibi yazılmaz (başlıktan çıkarıldı).
            headline = (
                f"{move.ticker} hissesi önceki kapanışa göre {move.change_str}; son fiyat {move.price_str}."
            )
            key = _dedup_key("hisse", move.ticker, move.price_date)
            if self._known(key):
                continue
            self._hold(key)

            event = MarketEvent(
                kind="HISSE_HAREKET",
                label=move.ticker,
                change_pct=move.change_pct,
                value_str=move.price_str,
                change_str=move.change_str,
                headline=headline,
                key=key,
                tags=["BIST", move.ticker, "Hisse"],
            )
            events.append(event)
            log.info(
                "Hisse alarmı: %s %s (eşik: ±%.1f%%)",
                move.ticker, move.change_str, self._watchlist_threshold,
            )

        return events

    # ---- sektör tarama ----------------------------------------------------------

    def _scan_sectors(self) -> list[MarketEvent]:
        events: list[MarketEvent] = []
        try:
            moves = self._sector_src.snapshot()
        except Exception as exc:
            log.warning("Sektör tarama hatası: %s", exc)
            return events

        today = _now().date().isoformat()
        for move in moves:
            if move.change_pct is None or abs(move.change_pct) < SECTOR_THRESHOLD:
                continue
            # Son barı bugüne ait olmayan (seans öncesi, tatil) sektör hareketi "yeni olay" değildir.
            if _data_day(move.as_of) != today:
                continue
            event = _sector_event(move)
            if self._known(event.key):
                continue
            self._hold(event.key)
            events.append(event)
            log.info(
                "Sektör olayı tespit edildi: %s %s (eşik: ±%.2f%%)",
                move.name, move.change_str, SECTOR_THRESHOLD,
            )

        return events

    # ---- global haber tarama ----------------------------------------------------

    def _scan_global_news(self) -> list[MarketEvent]:
        events: list[MarketEvent] = []
        try:
            news_items = self._global_news_src.fetch_latest()
        except Exception as exc:
            log.warning("Global haber tarama hatası: %s", exc)
            return events

        for item in news_items:
            norm_link = item.link.split("?")[0].rstrip("/")
            key = f"news:{norm_link}"

            if self._known(key):
                continue

            is_domestic = item.source in ("AA Ekonomi", "Sabah Ekonomi", "Hürriyet Ekonomi")
            context_hint = f"{item.title} — {item.description[:200]}" if item.description else item.title

            # AI Analizi — önemsizse None döner
            translated = self._ai.analyze_global_breaking_news(context_hint)

            # AI kapalı veya sessiz kaldıysa yedek anahtar kelime filtresi
            if not translated:
                t_lower = f"{item.title} {item.description}".lower()
                if is_domestic:
                    is_major = any(k in t_lower for k in (
                        "tcmb", "faiz", "enflasyon", "tüfe", "üfe", "asgari ücret", "vergi",
                        "bddk", "spk", "hazine", "bakan", "mehmet şimşek", "fitch", "moody's",
                        "s&p", "kredi notu", "cari açık", "bütçe", "ihracat", "ithalat",
                        "döviz", "rezerv", "kkm", "büyüme", "istihdam", "sanayi", "borsa",
                        "bist", "türkiye", "merkez bankası", "mevduat", "kredi", "konut",
                    ))
                else:
                    is_major = any(k in t_lower for k in (
                        "fed", "powell", "rate", "inflation", "ecb", "lagarde", "tariff",
                        "trade", "oil", "brent", "crude", "opec", "gold", "dollar", "yield",
                        "treasury", "stocks", "wall street", "s&p", "nasdaq", "china",
                        "gdp", "recession", "war", "iran", "israel", "russia", "ukraine",
                        "sanction", "jobs", "payrolls", "cpi", "ppi", "central bank", "faiz",
                    ))
                if not is_major:
                    self._mark(key)  # kalıcı karar: önemsiz haber
                    continue

            headline, details = self._turkish_texts(key, item, translated)
            if not headline:
                continue

            self._hold(key)
            target_category = "gundem" if is_domestic else "global"
            label = "Ekonomi Gündemi" if is_domestic else "Küresel Piyasalar"
            tags = ["Gündem", "Ekonomi", "Türkiye"] if is_domestic else ["Küresel", "Makro", "Piyasalar"]

            event = MarketEvent(
                kind="SON_DAKIKA",
                label=label,
                change_pct=0.0,
                value_str="",
                change_str="",
                headline=headline,
                key=key,
                tags=tags,
                details=details,
                source_url=item.link,
                source_name=item.source or "",
                custom_category=target_category,
            )
            events.append(event)
            log.info(
                "Haber tespit edildi [%s | %s]: %s",
                target_category,
                item.source or "?",
                headline[:80],
            )

        return events

    # ---- kripto tarama ----------------------------------------------------------

    def _scan_crypto(self) -> list[MarketEvent]:
        events: list[MarketEvent] = []
        try:
            tickers = self._crypto_src.snapshot()
        except Exception as exc:
            log.warning("Kripto tarama hatası: %s", exc)
            return events

        for ticker in tickers:
            if ticker.change_pct is None:
                log.warning("Kripto taraması: %s için önceki kapanış yok; değişim ölçülemedi.", ticker.label)
                continue
            threshold = THRESHOLDS.get(ticker.label, 3.0)
            if abs(ticker.change_pct) < threshold:
                continue
                
            # Yahoo kripto "önceki kapanış"ı bir önceki UTC gününün kapanışıdır; "son 24 saat" DEĞİLDİR.
            headline = (
                f"{ticker.label} önceki günlük kapanışa (UTC) göre {_fmt_pct(ticker.change_pct)} "
                f"(${tr_number(ticker.price, 0)})."
            )
            details = (
                f"{ticker.label} ({ticker.symbol}) son fiyatı ${tr_number(ticker.price, 2)}; "
                f"önceki günlük kapanışa (UTC) göre değişim {_fmt_pct(ticker.change_pct)}."
            )
            # Kripto 7/24 işlem görür ve kaynak veri zamanı taşımaz: anahtar koşunun UTC günüdür ("önceki
            # günlük kapanış (UTC)" ile aynı gün tanımı).
            key = _dedup_key("crypto", ticker.symbol)
            if self._known(key):
                continue
            self._hold(key)

            event = MarketEvent(
                kind="KRIPTO_HAREKET",
                label=ticker.label,
                change_pct=ticker.change_pct,
                value_str=f"${tr_number(ticker.price, 0)}",
                change_str=_fmt_pct(ticker.change_pct),
                headline=headline,
                key=key,
                tags=["Kripto", ticker.label],
                details=details,
                source_url="https://finance.yahoo.com/crypto",
                source_name="Yahoo Finance",
            )
            events.append(event)
            log.info("Kripto olayı tespit edildi: %s %s (eşik: ±%.2f%%)", ticker.label, _fmt_pct(ticker.change_pct), threshold)

        return events

    # ---- kripto haber tarama (CoinDesk, CoinTelegraph, Decrypt) ----------------

    def _scan_crypto_news(self) -> list[MarketEvent]:
        """Kripto haber kaynaklarını tarar; AI filtresiyle önemli olanları kuyruğa atar.

        Fiyat hareketi değil, haber bazlı: büyük exchange kararları, düzenleyici
        haberler, balina hareketi haberleri, protokol güncellemeleri vb.
        """
        events: list[MarketEvent] = []
        try:
            news_items = self._crypto_news_src.fetch_crypto_news()
        except Exception as exc:
            log.warning("Kripto haber tarama hatası: %s", exc)
            return events

        for item in news_items:
            norm_link = item.link.split("?")[0].rstrip("/")
            key = f"cryptonews:{norm_link}"

            if self._known(key):
                continue

            # AI ile önem filtresi — sadece piyasayı etkileyen haberler geçer
            context_hint = f"{item.title} — {item.description[:200]}" if item.description else item.title
            translated = self._ai.analyze_global_breaking_news(context_hint)
            if not translated:
                t_lower = f"{item.title} {item.description}".lower()
                is_major = any(k in t_lower for k in (
                    "bitcoin", "btc", "ethereum", "eth", "solana", "sol", "crypto", "sec",
                    "etf", "binance", "coinbase", "tether", "stablecoin", "fed", "rate",
                    "rally", "crash", "ath", "record", "hack", "whale", "halving", "inflow",
                ))
                if not is_major:
                    self._mark(key)  # kalıcı karar: önemsiz haber
                    continue

            headline, details = self._turkish_texts(key, item, translated)
            if not headline:
                continue
            self._hold(key)
            event = MarketEvent(
                kind="KRIPTO_HAREKET",
                label="Kripto Haber",
                change_pct=0.0,
                value_str="",
                change_str="",
                headline=headline,
                key=key,
                tags=["Kripto", "DijitalVarlıklar"],
                details=details,
                source_url=item.link,
                source_name=item.source or "",
                custom_category="kripto",
            )
            events.append(event)
            log.info(
                "Kripto haber tespit edildi [%s]: %s",
                item.source or "?",
                headline[:80],
            )

        return events

    # ---- teknoloji haber tarama (TechCrunch, The Verge, Ars Technica, VentureBeat) --

    def _scan_tech_news(self) -> list[MarketEvent]:
        """Teknoloji/AI haber kaynaklarını tarar; ekonomik etkisi olan haberleri kuyruğa atar.

        Yalnızca piyasaları/ekonomiyi doğrudan etkileyen teknoloji haberleri geçer:
        büyük AI modeli lansmanları, donanım kıtlığı/fazlalığı, büyük şirket satın almaları,
        çip/yarı iletken haberleri, veri merkezi yatırımları vb.
        AI filtresi "NO" döndürürse (önemsiz) haber atlanır.
        """
        events: list[MarketEvent] = []

        try:
            from .global_news import TECH_NEWS_SOURCES
            tech_items = self._global_news_src._fetch_and_dedup(TECH_NEWS_SOURCES)
        except Exception as exc:
            log.warning("Teknoloji haber tarama hatası: %s", exc)
            return events

        for item in tech_items:
            norm_link = item.link.split("?")[0].rstrip("/")
            key = f"tech:{norm_link}"

            if self._known(key):
                continue

            # AI filtresi: sadece ekonomi/piyasa etkisi olan teknoloji haberlerini geçir
            context_hint = f"{item.title} — {item.description[:200]}" if item.description else item.title
            translated = self._ai.analyze_global_breaking_news(context_hint)
            if not translated:
                t_lower = f"{item.title} {item.description}".lower()
                is_major_tech = any(k in t_lower for k in (
                    "ai", "artificial intelligence", "model", "openai", "chatgpt", "gemini",
                    "claude", "anthropic", "nvidia", "gpu", "chip", "semiconductor", "tsmc",
                    "intel", "amd", "apple", "microsoft", "google", "meta", "blackwell",
                    "acquisition", "buys", "deal", "billion", "data center", "robot",
                ))
                if not is_major_tech:
                    self._mark(key)  # kalıcı karar: önemsiz haber
                    continue

            headline, details = self._turkish_texts(key, item, translated)
            if not headline:
                continue
            self._hold(key)
            event = MarketEvent(
                kind="TEKNOLOJI_HAREKET",
                label="Teknoloji & AI",
                change_pct=0.0,
                value_str="",
                change_str="",
                headline=headline,
                key=key,
                tags=["Teknoloji", "YapayZeka", "AI"],
                details=details,
                source_url=item.link,
                source_name=item.source or "",
                custom_category="teknoloji",
            )
            events.append(event)
            log.info(
                "Teknoloji haberi tespit edildi [%s]: %s",
                item.source or "?",
                headline[:80],
            )

        return events

    # ---- dil: yabancı kaynak her zaman çevrilir ------------------------------------

    @staticmethod
    def _turkish_headline(item: object, ai_title: str | None) -> str:
        """Yayınlanacak TÜRKÇE başlık; üretilemiyorsa "" (haber yayınlanmaz).

        Yabancı kaynakta "İngilizce mi?" ön kontrolüne GÜVENİLMEZ (stop-word sayımı "Coinbase confirms exploit on
        Christmas, says user funds safe" gibi başlıkları kaçırıyor ve metin aynen yayınlanıyordu): modelin
        başlığı kaynak başlıkla aynıysa/İngilizceyse atılır ve özgün başlık her zaman çeviriye gönderilir;
        çeviri başarısızsa ya da girdiyle aynıysa boş döner. Türkçe kaynağın başlığı çevrilmez.
        """
        title = getattr(item, "title", "") or ""
        candidate = (ai_title or "").strip().removeprefix("SON DAKİKA:").strip()
        if getattr(item, "source", "") in TURKISH_SOURCES:
            candidate = candidate or translate_to_turkish(title)
        else:
            if candidate and (looks_untranslated(candidate, title) or is_mostly_english(candidate)):
                log.warning("Model başlığı çevirmeden geri verdi; çeviri servisine gönderiliyor: %s", title[:60])
                candidate = ""
            candidate = candidate or translate_to_turkish(title, force=True)
        if not candidate or is_mostly_english(candidate):
            return ""
        return ensure_turkish(candidate)

    @staticmethod
    def _turkish_details(item: object) -> str | None:
        """Haber açıklaması Türkçe olarak; açıklama yoksa "", yabancı kaynakta çevrilemiyorsa None."""
        desc = (getattr(item, "description", "") or "").strip()
        if not desc:
            return ""
        if getattr(item, "source", "") in TURKISH_SOURCES:
            return translate_to_turkish(desc) if is_mostly_english(desc) else desc
        if len(desc) > MAX_DETAILS_CHARS:
            cut = desc[:MAX_DETAILS_CHARS]
            end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "), cut.rfind("\n"))
            desc = cut[:end + 1].strip() if end > MAX_DETAILS_CHARS // 2 else cut.rsplit(" ", 1)[0]
        translated = translate_to_turkish(desc, force=True)
        if not translated and _translation.last_failure == "same" and _names_only(desc):
            # Servis çalıştı ve metni aynen geri verdi; metin yalnız özel ad/sayı. Çevrilecek bir şey yok:
            # açıklama atılır (İngilizce metin yayınlanmaz), haber başlıkla yayınlanır.
            return ""
        return translated or None

    def _turkish_texts(self, key: str, item: object, ai_title: str | None) -> tuple[str, str]:
        """(Türkçe başlık, Türkçe gövde). Biri üretilemiyorsa ("", "") döner ve haber YAYINLANMAZ: İngilizce ya
        da gövdesiz yayın yerine sonraki koşuda yeniden denenir; MAX_TRANSLATION_ATTEMPTS koşudan sonra
        bırakılır (kalıcı işaret). Her düşen haber Actions'ta uyarı olarak görünür."""
        attempt_key = f"translate:{key}"
        _translation.last_failure = ""
        headline = self._turkish_headline(item, ai_title)
        details = self._turkish_details(item) if headline else None
        if headline and details is not None:
            try:
                self._state.clear_attempt(attempt_key)
            except Exception:  # noqa: BLE001 — sayaç temizliği yayını engellemez
                pass
            return headline, details
        part = "gövde" if headline else "başlık"
        self.translation_drops = getattr(self, "translation_drops", 0) + 1
        if _translation.last_failure == "service":
            # Servis hatası: deneme sayılıp sayılmayacağına tarama sonunda karar verilir (kesintiyse sayılmaz).
            self.__dict__.setdefault("_service_failed", []).append((key, item, part))
            return "", ""
        self._count_translation_attempt(key, item, part)
        return "", ""

    def _settle_service_failures(self) -> None:
        """Çeviri servisi hatası yüzünden bekleyen haberler: servis KESİNTİDEYSE (üst üste hata) deneme
        sayılmaz — acil durdurmadaki gibi; yoksa kesinti boyunca her haberin 3 hakkı tükenir ve servis
        dönünce haberler kayıp olurdu. Tek tük servis hatası (kesinti değil) normal deneme sayılır."""
        failed = self.__dict__.pop("_service_failed", [])
        if not failed:
            return
        if _translation.service_down():
            print(f"::warning title=Haber çevrilemedi::Çeviri servisi kesintide; {len(failed)} haber yayınlanmadı, "
                  "deneme sayılmadı, servis dönünce yeniden denenecek.")
            return
        for key, item, part in failed:
            self._count_translation_attempt(key, item, part)

    def _count_translation_attempt(self, key: str, item: object, part: str) -> None:
        attempt_key = f"translate:{key}"
        try:
            attempts = int(self._state.bump_attempt(attempt_key))
        except Exception:  # noqa: BLE001 — sayaç tutulamıyorsa sonsuz deneme yerine hemen bırak
            attempts = MAX_TRANSLATION_ATTEMPTS
        title = (getattr(item, "title", "") or "")[:120]
        source = getattr(item, "source", "") or "?"
        if attempts >= MAX_TRANSLATION_ATTEMPTS:
            self._mark(key)
            try:
                self._state.clear_attempt(attempt_key)
            except Exception:  # noqa: BLE001
                pass
            print(f"::warning title=Haber çevrilemedi::{part} {attempts} koşuda Türkçeye çevrilemedi; haber "
                  f"yayınlanmadı ve bırakıldı [{source}]: {title}")
        else:
            print(f"::warning title=Haber çevrilemedi::{part} Türkçeye çevrilemedi (deneme {attempts}/"
                  f"{MAX_TRANSLATION_ATTEMPTS}); haber yayınlanmadı, sonraki koşuda yeniden denenecek [{source}]: {title}")

    def reset(self) -> None:
        """Görülmüş anahtarları sıfırlar — test veya günlük reset için."""
        self._pending.clear()
        self._seen_keys.clear()
        self._seen_news_keys.clear()
        self._state.save_seen_market_events(set())
        self._state.save_seen_news(set())
