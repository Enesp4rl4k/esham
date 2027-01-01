"""Merkezi konfigürasyon ve loglama.

Tüm ayarlar ortam değişkenlerinden okunur (.env üzerinden). Böylece sırlar koda
gömülmez ve dağıtım ortamına göre değişebilir.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# bot/esham/config.py -> proje kökü iki üst dizin
PROJECT_ROOT = Path(__file__).resolve().parents[2]

# ── Gemini model adları: TEK tanım yeri ──────────────────────────────────────
# Google model adlarını emekliye ayırıyor (2.0-flash 1 Haziran 2026'da kapandı, 1.5-flash yok).
# Ad değişince yalnız burası güncellenir; `ai/client.py` listeyi buradan alır.
# Kaynak (1 Ocak 2027'de okundu): ai.google.dev/gemini-api/docs/models ve .../deprecations
GEMINI_DEFAULT_MODEL = "gemini-3.8-flash"          # analiz/rapor (kararlı, kapanış tarihi duyurulmamış)
GEMINI_TWEET_DEFAULT_MODEL = "gemini-3.5-flash-lite"  # kısa özetler için ucuz/hızlı model
# Haber süzgeci (task=filter) koşu başına onlarca kısa evet/hayır çağrısı yapar; analiz modelinin günlük
# ücretsiz kotasını yemesin diye ayrı (ucuz) modele gider. Ad, tweet modeliyle aynı tanımdan gelir.
GEMINI_FILTER_DEFAULT_MODEL = GEMINI_TWEET_DEFAULT_MODEL
# Yapılandırılan model 429/hata verirse sırayla denenecek yedekler (emekli ad OLMAMALI).
GEMINI_FALLBACK_MODELS: tuple[str, ...] = (
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
)


def _gemini_fallback_models() -> tuple[str, ...]:
    """Yedek listesi; `ESHAM_GEMINI_FALLBACK_MODELS` (virgüllü) ile koda dokunmadan değiştirilebilir."""
    raw = os.getenv("ESHAM_GEMINI_FALLBACK_MODELS", "")
    names = tuple(n.strip() for n in raw.split(",") if n.strip())
    return names or GEMINI_FALLBACK_MODELS


# ── Yapay zekâ sağlayıcı sırası: TEK tanım yeri ─────────────────────────────
# Sahip kararı (1 Ocak 2027): DeepSeek'e bakiye yüklenmeyecek; bot ÜCRETSİZ katmanla çalışır.
# Varsayılan sıra Gemini → Groq. DeepSeek, anahtarı tanımlı olsa bile varsayılan sırada YOKTUR;
# yalnız `ESHAM_LLM_ORDER` ile açıkça istenirse kullanılır (ör. `ESHAM_LLM_ORDER=deepseek,gemini,groq`).
LLM_PROVIDERS: tuple[str, ...] = ("gemini", "groq", "deepseek")
LLM_DEFAULT_ORDER: tuple[str, ...] = ("gemini", "groq")

# ── Ücretsiz katman hız düzeni ───────────────────────────────────────────────
# Google, Flash metin modellerinin ücretsiz katman sınırlarını (dakikada/günde istek) belgede
# YAYINLAMIYOR; "AI Studio'da görülür" diyor (aistudio.google.com/docs/rate-limits, 1 Ocak 2027'de
# okundu). Belgeden sayı türetilemediği için ihtiyatlı bir varsayılan seçildi: istekler arası en az
# 6 sn (dakikada en çok 10 istek). Gerçek sınır AI Studio'dan okununca `ESHAM_GEMINI_MIN_INTERVAL_SECONDS`
# ile ayarlanır (60 / dakikalık sınır); 0 düzenleyiciyi kapatır.
GEMINI_MIN_INTERVAL_SECONDS_DEFAULT = 6.0
# Bir süreçte hız düzeni + 429 beklemeleri için harcanabilecek TOPLAM süre (sn). Bütçe bitince
# beklenmez: istek hemen gider, 429 gelirse sıradaki sağlayıcıya/şablona düşülür. Zamanlanmış iş adımı
# 22 dk ile sınırlı (esham-schedule.yml); 6 dk bekleme o sınırın içinde kalır.
LLM_MAX_TOTAL_WAIT_SECONDS_DEFAULT = 360.0
# Tek bir 429 için sunucunun önerdiği bekleme bundan uzunsa beklenmez (günlük kota gibi).
LLM_MAX_SINGLE_WAIT_SECONDS = 60.0


def parse_llm_order(raw: str | None) -> tuple[str, ...]:
    """`ESHAM_LLM_ORDER` (virgüllü) → sağlayıcı sırası.

    Boşsa ya da içinde bilinmeyen bir ad varsa TÜM değer yok sayılır ve ücretsiz varsayılana
    (`LLM_DEFAULT_ORDER`) düşülür: yazım hatası yüzünden sıra sessizce ücretli sağlayıcıya kalmasın.
    Yinelenen adlar bir kez sayılır; büyük/küçük harf ve boşluk önemsizdir.
    """
    names: list[str] = []
    for part in (raw or "").split(","):
        name = part.strip().lower()
        if not name:
            continue
        if name not in LLM_PROVIDERS:
            return LLM_DEFAULT_ORDER
        if name not in names:
            names.append(name)
    return tuple(names) or LLM_DEFAULT_ORDER


def _safe_float(env_key: str, default: float) -> float:
    """Ortam değişkeninden negatif olmayan sayı; boş/bozuk/negatifse varsayılan."""
    val = (os.getenv(env_key) or "").strip().replace(",", ".")
    try:
        num = float(val) if val else default
    except (ValueError, TypeError):
        return default
    return num if num >= 0 and num == num and num != float("inf") else default


def _default_content_dir() -> Path:
    """Web'in okuduğu rapor klasörü. Bot ile web arasındaki tek sözleşme burası."""
    override = os.getenv("ESHAM_CONTENT_DIR")
    if override:
        return Path(override)
    return PROJECT_ROOT / "web" / "content" / "reports"


def _default_cards_dir() -> Path:
    """Üretilen marka kartlarının (tweet + web hero/OG için) yazıldığı statik klasör."""
    override = os.getenv("ESHAM_CARDS_DIR")
    if override:
        return Path(override)
    return PROJECT_ROOT / "web" / "public" / "cards"


def _safe_int(env_key: str, default: int) -> int:
    val = (os.getenv(env_key) or "").strip()
    try:
        return int(val) if val else default
    except (ValueError, TypeError):
        return default

def _default_state_file() -> Path:
    """Süreç yeniden başlasa da kaybolmaması gereken küçük durum dosyası (seen-set,
    margin-call önceki değer, günlük paylaşım sayacı, iş sağlığı)."""
    override = os.getenv("ESHAM_STATE_FILE")
    if override:
        return Path(override)
    return PROJECT_ROOT / "bot" / "state" / "esham_state.json"


def _default_subscriber_file() -> Path:
    """Bülten aboneleri — JSON listesi (eposta + katılım tarihi)."""
    override = os.getenv("ESHAM_SUBSCRIBER_FILE")
    if override:
        return Path(override)
    return PROJECT_ROOT / "bot" / "state" / "esham_subscribers.json"


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str | None = field(default_factory=lambda: os.getenv("GEMINI_API_KEY"))
    # Derin analiz/sabah raporu modeli.
    gemini_model: str = field(
        default_factory=lambda: os.getenv("ESHAM_GEMINI_MODEL") or GEMINI_DEFAULT_MODEL
    )
    # Anlık tweet özetleri için ucuz/hızlı model.
    tweet_model: str = field(
        default_factory=lambda: os.getenv("ESHAM_TWEET_MODEL") or GEMINI_TWEET_DEFAULT_MODEL
    )
    # Haber süzgeci (task=filter) modeli; 404/kota verirse analiz modeline ve yedek sırasına düşülür.
    gemini_filter_model: str = field(
        default_factory=lambda: (os.getenv("ESHAM_GEMINI_FILTER_MODEL") or "").strip()
        or GEMINI_FILTER_DEFAULT_MODEL
    )
    # Gemini yedek model sırası (yapılandırılan modelden sonra denenir).
    gemini_fallback_models: tuple[str, ...] = field(default_factory=_gemini_fallback_models)

    # Sağlayıcı sırası (ücretsiz-öncelikli) ve ücretsiz katman hız düzeni; bkz. dosya başı.
    llm_order: tuple[str, ...] = field(
        default_factory=lambda: parse_llm_order(os.getenv("ESHAM_LLM_ORDER"))
    )
    gemini_min_interval_seconds: float = field(
        default_factory=lambda: _safe_float(
            "ESHAM_GEMINI_MIN_INTERVAL_SECONDS", GEMINI_MIN_INTERVAL_SECONDS_DEFAULT
        )
    )
    llm_max_total_wait_seconds: float = field(
        default_factory=lambda: _safe_float(
            "ESHAM_LLM_MAX_WAIT_SECONDS", LLM_MAX_TOTAL_WAIT_SECONDS_DEFAULT
        )
    )

    # DeepSeek — ÜCRETLİ; varsayılan sırada yok, yalnız ESHAM_LLM_ORDER ile açıkça istenirse kullanılır.
    # platform.deepseek.com → API Keys
    # Modeller: deepseek-chat (V3, hizli/ucuz), deepseek-reasoner (R1, derin analiz)
    deepseek_api_key: str | None = field(default_factory=lambda: os.getenv("DEEPSEEK_API_KEY"))
    deepseek_model: str = field(
        default_factory=lambda: os.getenv("ESHAM_DEEPSEEK_MODEL", "deepseek-chat")
    )
    # deepseek-chat : hizli, ucuz, genel analiz + tweet icin ideal
    # deepseek-reasoner: R1 modeli, derin akil yurutme, uzun rapor analizi icin

    # Groq — Gemini'den sonraki yedek (ücretsiz katman; sınırlar console.groq.com/settings/limits)
    # console.groq.com → API Keys → ucretsiz kayit
    groq_api_key: str | None = field(default_factory=lambda: os.getenv("GROQ_API_KEY"))
    # Groq modeli — llama-3.3-70b-versatile kaliteli ve hizli, ücretsiz tier dahil
    groq_model: str = field(
        default_factory=lambda: os.getenv("ESHAM_GROQ_MODEL", "llama-3.3-70b-versatile")
    )
    # Groq tweet modeli — hizli ve ucuz
    groq_tweet_model: str = field(
        default_factory=lambda: os.getenv("ESHAM_GROQ_TWEET_MODEL", "llama-3.1-8b-instant")
    )

    twitter_api_key: str | None = field(default_factory=lambda: os.getenv("TWITTER_API_KEY"))
    twitter_api_secret: str | None = field(
        default_factory=lambda: os.getenv("TWITTER_API_SECRET")
    )
    twitter_access_token: str | None = field(
        default_factory=lambda: os.getenv("TWITTER_ACCESS_TOKEN")
    )
    twitter_access_secret: str | None = field(
        default_factory=lambda: os.getenv("TWITTER_ACCESS_SECRET")
    )
    telegram_bot_token: str | None = field(
        default_factory=lambda: os.getenv("TELEGRAM_BOT_TOKEN")
    )
    telegram_chat_id: str | None = field(
        default_factory=lambda: os.getenv("TELEGRAM_CHAT_ID")
    )

    site_url: str = field(
        default_factory=lambda: os.getenv("ESHAM_SITE_URL", "https://esham.pages.dev")
    )
    # Kart footer'ında ve wordmark'ta gösterilen domain (site_url'den türetilir,
    # override için ESHAM_DISPLAY_DOMAIN kullanılır. Örn: "benimsite.com")
    display_domain: str = field(
        default_factory=lambda: os.getenv(
            "ESHAM_DISPLAY_DOMAIN",
            os.getenv("ESHAM_SITE_URL", "https://esham.com.tr")
            .removeprefix("https://")
            .removeprefix("http://")
            .rstrip("/"),
        )
    )
    # Kart wordmark'ında gösterilen marka adı (iki parça: accent renkli + beyaz)
    # Örn: brand_name_accent="Pi", brand_name_rest="yasaBot"
    brand_name_accent: str = field(
        default_factory=lambda: os.getenv("ESHAM_BRAND_ACCENT", "Es")
    )
    brand_name_rest: str = field(
        default_factory=lambda: os.getenv("ESHAM_BRAND_REST", "ham")
    )
    # Kart alt satırı tagline
    # Unsplash — genel haber kartları için otomatik fotoğraf arka plan
    # unsplash.com/developers → New Application → Access Key (ücretsiz, kredi kartı yok)
    unsplash_access_key: str | None = field(
        default_factory=lambda: os.getenv("UNSPLASH_ACCESS_KEY")
    )

    brand_tagline: str = field(
        default_factory=lambda: os.getenv(
            "ESHAM_BRAND_TAGLINE", "KAMUYA AÇIK BİLDİRİM VE VERİ ÖZETLERİ"
        )
    )
    # Takasbank VİOP agregat teminat verisi (opsiyonel; boşsa gerçekçi örnek kullanılır).
    takasbank_viop_url: str | None = field(
        default_factory=lambda: os.getenv("ESHAM_TAKASBANK_VIOP_URL")
    )
    content_dir: Path = field(default_factory=_default_content_dir)
    cards_dir: Path = field(default_factory=_default_cards_dir)
    ipo_output_dir: Path = field(
        default_factory=lambda: PROJECT_ROOT / "bot" / "output" / "ipo_reports"
    )
    http_timeout: int = field(default_factory=lambda: _safe_int("ESHAM_HTTP_TIMEOUT", 15))
    log_level: str = field(default_factory=lambda: os.getenv("ESHAM_LOG_LEVEL", "INFO"))
    # Yayın öncesi guardrail modu: enforce (blokla) | warn (uyar, yayınla) | off
    guardrails_mode: str = field(
        default_factory=lambda: os.getenv("ESHAM_GUARDRAILS", "enforce").lower()
    )

    # Anlık akış: tarama ile yayın hızını ayırır (drip servis).
    news_scan_interval: int = field(
        default_factory=lambda: _safe_int("ESHAM_NEWS_SCAN_INTERVAL", 300)
    )
    news_publish_interval: int = field(
        # 600 saniye = 10 dakikada bir yayın — dakikada max 6 AI isteği, kota koruma.
        # Yoğun KAP günlerinde (130+ bildirim) Groq/Gemini 429 riskini minimize eder.
        default_factory=lambda: _safe_int("ESHAM_NEWS_PUBLISH_INTERVAL", 600)
    )
    news_queue_max: int = field(
        default_factory=lambda: _safe_int("ESHAM_NEWS_QUEUE_MAX", 200)
    )
    # Genel KAP akışı için önem eşiği (insider/IPO bu filtreyi atlar, her zaman
    # önemli sayılır). Yükseltmek daha az/daha seçici paylaşım demektir.
    # 4: yüksek önem sinyalli bildirimler (temettü, birleşme, iflas, dava+iştirak vb.)
    #    Tek başına orta sinyaller (ihale=2, tahvil ihracı=2) geçemez; önem birikimleri geçer.
    # 3: daha geniş kapsam — yüksek 429 riski
    # 5: çok seçici — bazı gerçek önemli bildirimler kaçabilir
    kap_min_importance: int = field(
        default_factory=lambda: _safe_int("ESHAM_KAP_MIN_IMPORTANCE", 4)
    )

    state_file: Path = field(default_factory=_default_state_file)

    # ---- E-posta bülteni / abonelik ---------------------------------------
    # SMTP kimlik bilgileri verilmezse gönderim DRY-RUN olur (kayıt tutulur,
    # e-posta gitmez) — repo'nun zarif bozulma ilkesine uyar.
    smtp_host: str | None = field(default_factory=lambda: os.getenv("ESHAM_SMTP_HOST"))
    smtp_port: int = field(default_factory=lambda: _safe_int("ESHAM_SMTP_PORT", 587))
    smtp_user: str | None = field(default_factory=lambda: os.getenv("ESHAM_SMTP_USER"))
    smtp_password: str | None = field(default_factory=lambda: os.getenv("ESHAM_SMTP_PASSWORD"))
    # 465 → implicit TLS (SSL), diğerleri → STARTTLS
    smtp_use_ssl: bool = field(
        default_factory=lambda: os.getenv("ESHAM_SMTP_SSL", "false").lower() in ("1", "true", "yes")
    )
    email_from: str = field(
        default_factory=lambda: os.getenv("ESHAM_EMAIL_FROM", "Esham <bulten@esham.pages.dev>")
    )
    # Abone deposu (kalıcı) — Render disk kalıcı değilse en kötü durumda liste sıfırlanır.
    subscriber_file: Path = field(default_factory=_default_subscriber_file)
    # Abonelikten çıkış bağlantılarındaki imza tuzu (e-posta sızsa bile imzasız
    # çıkış yapılamaz). Verilmezse zayıf ama işleyen bir varsayılan kullanılır.
    unsubscribe_secret: str = field(
        default_factory=lambda: os.getenv("ESHAM_UNSUBSCRIBE_SECRET", "esham-default-secret")
    )
    # Tek bülten kaç rapor kapsın
    newsletter_limit: int = field(default_factory=lambda: _safe_int("ESHAM_NEWSLETTER_LIMIT", 6))
    # Abone sayısı tavanı (spam/kötü niyetli doldurma koruması)
    subscribers_max: int = field(default_factory=lambda: _safe_int("ESHAM_SUBSCRIBERS_MAX", 5000))

    # Acil durdurma: true ise hiçbir sosyal paylaşım/rapor yayını yapılmaz (dry-run
    # gibi davranır). Redeploy/restart ile değişir — anlık bir "panic switch" değil,
    # ama tek bir ortam değişkeniyle tüm otomasyonu durdurmaya yeter.
    paused: bool = field(
        default_factory=lambda: os.getenv("ESHAM_PAUSED", "false").lower() in ("1", "true", "yes")
    )
    # Günlük sosyal paylaşım tavanı — bir hata/döngü API kotasını tüketmesin diye
    # güvenlik ağı. Normal kullanımda asla dolmaz (varsayılan cömert).
    max_posts_per_day: int = field(
        default_factory=lambda: _safe_int("ESHAM_MAX_POSTS_PER_DAY", 60)
    )

    @property
    def ai_enabled(self) -> bool:
        return bool(self.deepseek_api_key or self.groq_api_key or self.gemini_api_key)

    @property
    def deepseek_enabled(self) -> bool:
        return bool(self.deepseek_api_key)

    @property
    def groq_enabled(self) -> bool:
        return bool(self.groq_api_key)

    @property
    def smtp_enabled(self) -> bool:
        """SMTP yapılandırmışsa gerçek gönderim; yoksa dry-run."""
        return bool(self.smtp_host and self.smtp_user and self.smtp_password)


def sample_data_allowed() -> bool:
    """Yerel geliştirme için örnek/sahte veri opt-in'i (ESHAM_ALLOW_SAMPLE_DATA=1).

    Varsayılan KAPALI. Üretim/zamanlanmış iş akışları bunu ASLA ayarlamamalıdır:
    canlı bir finans sitesinde uydurma rakamlar gerçekmiş gibi yayınlanmamalı.
    Her çağrıda okunur (testler monkeypatch edebilsin diye).
    """
    return os.getenv("ESHAM_ALLOW_SAMPLE_DATA", "").strip().lower() in {"1", "true", "yes"}


settings = Settings()

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
}


def default_headers() -> dict[str, str]:
    return dict(_HEADERS)


_configured = False


def configure_logging() -> None:
    """Uygulama loglamasını bir kez yapılandırır."""
    global _configured
    if _configured:
        return
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%H:%M:%S",
    )
    _configured = True


def get_logger(name: str) -> logging.Logger:
    configure_logging()
    return logging.getLogger(name)
