"""Ortak LLM istemcisi — ücretsiz-öncelikli sağlayıcı zinciri.

Sıra TEK yerde tanımlıdır: `config.LLM_DEFAULT_ORDER` (varsayılan Gemini → Groq), `ESHAM_LLM_ORDER`
ile değiştirilir. DeepSeek ücretlidir: anahtarı tanımlı olsa bile varsayılan sırada YOKTUR; yalnız
`ESHAM_LLM_ORDER` içinde açıkça yazılırsa kullanılır.

- Gemini: ücretsiz katman; model adları ve yedek model sırası `config.py`'de.
- Groq: ücretsiz katman yedeği; "filter" görevinde hızlı model.
- DeepSeek (api.deepseek.com, OpenAI uyumlu): yalnız açıkça istenirse.

Sıradaki hiçbir sağlayıcı yanıt vermezse None döner, çağıran şablona/yalın veriye düşer.

Hata yönetimi (süreç boyunca hatırlanır, günlükte TEK satır):
- 401/403 "geçersiz/süresi dolmuş anahtar" → o sağlayıcı bu süreçte bir daha denenmez.
- DeepSeek 402 (bakiye bitti) → DeepSeek devre dışı.
- Gemini 404 (model yok) → o model bir daha denenmez; günlük kota (429, "PerDay") → o model bir daha denenmez.
- Gemini 400 INVALID_ARGUMENT → aynı istek YALIN yapılandırmayla (config yok) bir kez daha denenir; tutarsa
  o model bu süreçte hep yalın gider. Yalın da 400 verirse ve bu art arda 2 FARKLI istemde olursa model
  bu süreçte bir daha denenmez (tek ERROR satırı).
- 429: sunucu bekleme süresi önerdiyse ve bekleme bütçesi yetiyorsa beklenip BİR kez daha denenir;
  yoksa sıradaki modele/sağlayıcıya geçilir.
- Gemini istekleri arasında en az `settings.gemini_min_interval_seconds` sn bırakılır (ücretsiz katman
  dakikalık sınırı). Hız düzeni + 429 beklemelerinin toplamı `settings.llm_max_total_wait_seconds`'i aşamaz.
"""
from __future__ import annotations

import json
import re
import threading
import time

from ..config import LLM_MAX_SINGLE_WAIT_SECONDS, get_logger, settings

log = get_logger(__name__)


# ── Süreç durumu: geçersiz anahtar, bekleme bütçesi, hız düzeni ───────────────

# Testlerde sahte saat/uyku ile değiştirilir.
_clock = time.monotonic
_sleep = time.sleep

# Bu süreçte 401/403 (geçersiz/süresi dolmuş anahtar) vermiş sağlayıcılar: bir daha denenmez.
_AUTH_FAILED: set[str] = set()

_wait_lock = threading.Lock()
_wait_spent = 0.0                 # bu süreçte hız düzeni + 429 için beklenen toplam süre (sn)
_wait_budget_logged = False

_gemini_pace_lock = threading.Lock()
_gemini_last_request: float | None = None


def _status_code(exc: Exception) -> int | None:
    for attr in ("status_code", "code"):
        value = getattr(exc, attr, None)
        if isinstance(value, int) and not isinstance(value, bool):
            return value
    return None


def _is_rate_limit(exc: Exception) -> bool:
    msg = str(exc)
    low = msg.lower()
    return (
        _status_code(exc) == 429 or "429" in msg or "RESOURCE_EXHAUSTED" in msg
        or "rate_limit" in low or "rate limit" in low
    )


_AUTH_MARKERS = (
    "invalid api key", "invalid_api_key", "api key not valid", "api_key_invalid", "api key expired",
    "unauthenticated", "permission_denied", "authentication fails", "authentication_error",
    "error code: 401", "error code: 403",
)


def _is_auth_error(exc: Exception) -> bool:
    """Anahtar geçersiz/süresi dolmuş/yetkisiz (401/403). Kota (429) DEĞİL."""
    if _is_rate_limit(exc):
        return False
    if _status_code(exc) in (401, 403):
        return True
    msg = str(exc)
    low = msg.lower()
    return msg.startswith(("401", "403")) or any(marker in low for marker in _AUTH_MARKERS)


def _mark_auth_failed(provider: str, exc: Exception) -> None:
    if provider in _AUTH_FAILED:
        return
    _AUTH_FAILED.add(provider)
    log.error(
        "%s anahtarı geçersiz ya da süresi dolmuş (401/403): anahtarı yenile. "
        "Bu süreçte %s bir daha denenmeyecek. Sunucu yanıtı: %s",
        provider, provider, exc,
    )


_RETRY_PATTERNS = (
    re.compile(r"retryDelay['\"]?\s*[:=]\s*['\"]?(?P<s>\d+(?:\.\d+)?)s"),          # Gemini RetryInfo
    re.compile(r"retry in (?P<s>\d+(?:\.\d+)?)\s*s", re.IGNORECASE),                # Gemini ileti metni
    re.compile(r"try again in (?:(?P<m>\d+)m)?(?P<s>\d+(?:\.\d+)?)s", re.IGNORECASE),  # Groq ileti metni
)


def _retry_after_seconds(exc: Exception) -> float | None:
    """429 yanıtında sunucunun önerdiği bekleme (sn); önerilmediyse None."""
    headers = getattr(getattr(exc, "response", None), "headers", None)
    if headers is not None:
        try:
            raw = headers.get("retry-after")
            if raw is not None:
                value = float(str(raw).strip())
                if value >= 0:
                    return value
        except (ValueError, TypeError, AttributeError):
            pass
    msg = str(exc)
    for pattern in _RETRY_PATTERNS:
        m = pattern.search(msg)
        if m:
            minutes = m.groupdict().get("m")
            return float(m.group("s")) + (60.0 * int(minutes) if minutes else 0.0)
    return None


def _budgeted_wait(seconds: float, *, single_cap: float | None = None) -> bool:
    """`seconds` kadar bekler; tek bekleme üst sınırını ya da süreç bütçesini aşacaksa BEKLEMEZ.

    True: beklendi (ya da beklemeye gerek yoktu). False: beklenmedi (üst sınır).
    """
    global _wait_spent, _wait_budget_logged
    if seconds <= 0:
        return True
    if single_cap is not None and seconds > single_cap:
        return False
    with _wait_lock:
        budget = settings.llm_max_total_wait_seconds
        if _wait_spent + seconds > budget:
            if not _wait_budget_logged:
                _wait_budget_logged = True
                log.warning(
                    "LLM bekleme bütçesi doldu (%.0f/%.0f sn); bu süreçte artık beklenmeyecek, "
                    "hız sınırına takılan istek sıradaki sağlayıcıya/şablona düşecek.",
                    _wait_spent, budget,
                )
            return False
        _wait_spent += seconds
    _sleep(seconds)
    return True


def _wait_for_retry(provider: str, exc: Exception) -> bool:
    """429 sonrası sunucunun önerdiği süre kadar (üst sınırlar içinde) bekler. True: yeniden dene."""
    delay = _retry_after_seconds(exc)
    if delay is None:
        return False
    if not _budgeted_wait(delay, single_cap=LLM_MAX_SINGLE_WAIT_SECONDS):
        return False
    log.info("%s rate-limit (429); sunucunun önerdiği %.1f sn beklendi, bir kez daha deneniyor.", provider, delay)
    return True


def _gemini_pace() -> None:
    """Gemini istekleri arasında en az `gemini_min_interval_seconds` bırakır (bütçe yettiği sürece)."""
    global _gemini_last_request
    interval = settings.gemini_min_interval_seconds
    if interval <= 0:
        return
    with _gemini_pace_lock:
        if _gemini_last_request is not None:
            _budgeted_wait(_gemini_last_request + interval - _clock())
        _gemini_last_request = _clock()


# ── DeepSeek backend ──────────────────────────────────────────────────────────

class _DeepSeekBackend:
    """DeepSeek API wrapper — OpenAI-uyumlu, api.deepseek.com."""

    def __init__(self, model: str) -> None:
        self.model = model
        self._client = None
        if not settings.deepseek_api_key:
            return
        try:
            from openai import OpenAI
            self._client = OpenAI(
                api_key=settings.deepseek_api_key,
                base_url="https://api.deepseek.com",
            )
            log.info("DeepSeek istemcisi hazır (model: %s).", model)
        except Exception as exc:
            log.warning("DeepSeek istemcisi kurulamadı (%s).", exc)

    @property
    def enabled(self) -> bool:
        return self._client is not None and "DeepSeek" not in _AUTH_FAILED

    def generate(self, prompt: str, *, max_tokens: int = 8192, temperature: float = 0.4) -> str | None:
        if not self.enabled:
            return None
        try:
            resp = self._client.chat.completions.create(
                model=self.model,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=max_tokens,
                temperature=temperature,
            )
            text = resp.choices[0].message.content or ""
            return text.strip() or None
        except Exception as exc:
            msg = str(exc)
            if _is_auth_error(exc):
                _mark_auth_failed("DeepSeek", exc)
                return None
            if "402" in msg or "insufficient_balance" in msg.lower():
                log.warning("DeepSeek bakiyesi bitti (402); DeepSeek devre dışı bırakılıyor, fallback'e geçiliyor.")
                self._client = None
                return None
            is_rate = "429" in msg or "rate_limit" in msg.lower() or "rate limit" in msg.lower()
            if is_rate:
                log.warning("DeepSeek rate-limit (429); sıradaki sağlayıcıya geçiliyor.")
            else:
                log.error("DeepSeek üretim hatası: %s", exc)
            return None


# ── Groq backend ──────────────────────────────────────────────────────────────

class _GroqBackend:
    """Groq API wrapper — llama-3.3-70b-versatile varsayılan."""

    def __init__(self, model: str) -> None:
        self.model = model
        self._client = None
        if not settings.groq_api_key:
            return
        try:
            from groq import Groq
            self._client = Groq(api_key=settings.groq_api_key)
            log.info("Groq istemcisi hazır (model: %s).", model)
        except Exception as exc:
            log.warning("Groq istemcisi kurulamadı (%s).", exc)

    @property
    def enabled(self) -> bool:
        return self._client is not None and "Groq" not in _AUTH_FAILED

    def generate(self, prompt: str, *, max_tokens: int = 8192, temperature: float = 0.4) -> str | None:
        for attempt in (0, 1):  # 429'da sunucu bekleme önerdiyse bir kez daha denenir
            if not self.enabled:
                return None
            try:
                resp = self._client.chat.completions.create(
                    model=self.model,
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=max_tokens,
                    temperature=temperature,
                )
                text = resp.choices[0].message.content or ""
                return text.strip() or None
            except Exception as exc:
                msg = str(exc)
                if _is_auth_error(exc):
                    _mark_auth_failed("Groq", exc)
                    return None
                is_rate = "429" in msg or "rate_limit" in msg.lower() or "rate limit" in msg.lower()
                is_too_large = "413" in msg or "payload too large" in msg.lower()
                if is_rate:
                    if attempt == 0 and _wait_for_retry("Groq", exc):
                        continue
                    log.warning("Groq rate-limit (429); sıradaki sağlayıcıya geçiliyor.")
                elif is_too_large:
                    # Prompt çok büyük — kısaltarak tek seferlik tekrar dene
                    if len(prompt) > 12000:
                        log.warning("Groq 413: prompt çok büyük (%d karakter); kısaltılıyor.", len(prompt))
                        try:
                            resp = self._client.chat.completions.create(
                                model=self.model,
                                messages=[{"role": "user", "content": prompt[:12000]}],
                                max_tokens=min(max_tokens, 4096),
                                temperature=temperature,
                            )
                            text = resp.choices[0].message.content or ""
                            return text.strip() or None
                        except Exception:
                            pass
                    log.error("Groq 413: payload hatası; sıradaki sağlayıcıya geçiliyor.")
                else:
                    log.error("Groq üretim hatası: %s", exc)
                return None
        return None


# ── Gemini backend ────────────────────────────────────────────────────────────

# Bu süreçte "model yok" (404/NOT_FOUND) yanıtı vermiş Gemini model adları. Emekliye ayrılmış bir ad
# her çağrıda yeniden denenmesin (koşu başına onlarca boş istek) ve günlükte TEK bir ERROR satırı çıksın.
_GEMINI_UNAVAILABLE_MODELS: set[str] = set()
# Bu süreçte `thinking_config`'i reddetmiş (400) modeller: bir daha o ayarla denenmez.
_GEMINI_NO_THINKING_CONFIG: set[str] = set()
# Bu süreçte olağan yapılandırmayı 400 ile reddedip YALIN (config'siz) isteği kabul etmiş modeller:
# bir daha olağan yapılandırmayla denenmez (her çağrıda bir boş istek yanmasın).
_GEMINI_BARE_CONFIG_ONLY: set[str] = set()
# Yalın yapılandırmayla da 400 vermiş modeller → o 400'ü almış FARKLI istemlerin özetleri. Başarıda silinir.
_GEMINI_BARE_400_PROMPTS: dict[str, set[int]] = {}
# Bir modeli "kullanılamaz" saymak için yalın yapılandırmayla art arda 400 almış en az kaç FARKLI istem
# gerekir. 1 olsaydı tek bir bozuk istem (içerik kaynaklı 400) sağlam modeli bütün koşu için kapatırdı.
_GEMINI_BARE_400_LIMIT = 2
_gemini_exhausted_logged = False
# Bu süreçte GÜNLÜK kotası dolmuş (429, "PerDay") modeller: gün dönmeden beklemek işe yaramaz, bir daha denenmez.
_GEMINI_DAILY_EXHAUSTED: set[str] = set()


def _gemini_is_daily_quota(exc: Exception) -> bool:
    """429 günlük kotadan mı? (quotaId içinde "PerDay", ör. GenerateRequestsPerDayPerProjectPerModel-FreeTier)"""
    msg = str(exc)
    return _gemini_is_rate_limit(exc) and ("PerDay" in msg or "per day" in msg.lower())


def _gemini_is_rate_limit(exc: Exception) -> bool:
    msg = str(exc)
    return "429" in msg or "RESOURCE_EXHAUSTED" in msg


def _gemini_is_model_not_found(exc: Exception) -> bool:
    """Model adı artık yok/emekli: 404 NOT_FOUND. Geçici hata ya da kota (429) DEĞİL."""
    if _gemini_is_rate_limit(exc):
        return False
    msg = str(exc)
    return (
        getattr(exc, "code", None) == 404
        or "NOT_FOUND" in msg
        or "is no longer available" in msg
        or "is not found for API version" in msg
    )


def _gemini_is_thinking_rejected(exc: Exception) -> bool:
    """Model `thinking_config` ayarını kabul etmedi (400 INVALID_ARGUMENT, metinde "thinking")."""
    msg = str(exc)
    is_400 = getattr(exc, "code", None) == 400 or "INVALID_ARGUMENT" in msg or msg.startswith("400")
    return is_400 and "thinking" in msg.lower()


def _gemini_is_invalid_argument(exc: Exception) -> bool:
    """400 INVALID_ARGUMENT (istek gövdesi geçersiz). Geçersiz anahtar da 400 döner; o ayrı ele alınır."""
    if _is_auth_error(exc) or _gemini_is_rate_limit(exc):
        return False
    msg = str(exc)
    return getattr(exc, "code", None) == 400 or "INVALID_ARGUMENT" in msg or msg.startswith("400")


_GEMINI_FLASH_LITE_RE = re.compile(r"^gemini-(\d+)(?:\.\d+)?-flash-lite")


def _gemini_rejects_zero_thinking_budget(model: str) -> bool:
    """Gemini 3+ Flash-Lite: `thinking_budget=0` gönderilmez.

    Belge (aistudio.google.com/docs/thinking, "Controlling thinking" tablosu, 2 Ocak 2027'de okundu):
    3.5 Flash-Lite'ta düşünme varsayılan olarak zaten en düşük düzeyde ("On (minimal)") ve tablo
    tam kapatma sunmuyor. Canlıda (1 Ocak 2027) bu modele `thinking_budget=0` ile giden 63 isteğin 63'ü
    400 INVALID_ARGUMENT döndü; aynı gövde 3.6 ve 3.8 Flash'ta 200 döndü. Ayar gönderilmeyince model kendi
    varsayılanıyla (minimal) çalışır; istenen de buydu (düşünmeyi kıs).
    """
    match = _GEMINI_FLASH_LITE_RE.match(model or "")
    return bool(match) and int(match.group(1)) >= 3


class _GeminiBackend:
    """Gemini API wrapper — fallback provider."""

    def __init__(self, model: str) -> None:
        self.model = model
        self._client = None
        if not settings.gemini_api_key:
            return
        try:
            from google import genai
            self._client = genai.Client(api_key=settings.gemini_api_key)
        except Exception as exc:
            log.warning("Gemini istemcisi kurulamadı (%s).", exc)

    @property
    def enabled(self) -> bool:
        return self._client is not None and "Gemini" not in _AUTH_FAILED

    def _config(self, *, as_json: bool = False, disable_thinking: bool = False,
                max_output_tokens: int = 8192, temperature: float = 0.4):
        from google.genai import types
        kwargs: dict = {"max_output_tokens": max_output_tokens, "temperature": temperature}
        if as_json:
            kwargs["response_mime_type"] = "application/json"
        if disable_thinking:
            kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=0)
        return types.GenerateContentConfig(**kwargs)

    def models_to_try(self, first: str | None = None) -> list[str]:
        """Deneme sırası: (varsa) göreve özel `first` modeli, yapılandırılan model, sonra config'teki
        yedekler; "model yok" demiş olanlar hariç."""
        names = [first] if first else []
        if self.model not in names:
            names.append(self.model)
        for fallback_m in settings.gemini_fallback_models:
            if fallback_m not in names:
                names.append(fallback_m)
        return [m for m in names if m not in _GEMINI_UNAVAILABLE_MODELS]

    @staticmethod
    def _mark_unavailable(model: str, exc: Exception) -> None:
        if model in _GEMINI_UNAVAILABLE_MODELS:
            return
        _GEMINI_UNAVAILABLE_MODELS.add(model)
        log.error(
            "Gemini modeli '%s' artık yok (404/NOT_FOUND): model adını güncelle "
            "(bot/esham/config.py ya da ESHAM_GEMINI_MODEL / ESHAM_TWEET_MODEL / "
            "ESHAM_GEMINI_FALLBACK_MODELS). Bu süreçte bir daha denenmeyecek. Sunucu yanıtı: %s",
            model, exc,
        )

    @staticmethod
    def _mark_invalid_argument(model: str, exc: Exception) -> None:
        if model in _GEMINI_UNAVAILABLE_MODELS:
            return
        _GEMINI_UNAVAILABLE_MODELS.add(model)
        log.error(
            "Gemini modeli '%s' yalın yapılandırmayla bile %d farklı istekte 400 INVALID_ARGUMENT döndü: "
            "model adını ya da istek biçimini gözden geçir (bot/esham/config.py, bot/esham/ai/client.py). "
            "Bu süreçte bir daha denenmeyecek. Sunucu yanıtı: %s",
            model, _GEMINI_BARE_400_LIMIT, exc,
        )

    def _call(self, model: str, prompt: str, *, as_json: bool, disable_thinking: bool,
              max_output_tokens: int, temperature: float):
        """Tek model çağrısı.

        - Model `thinking_config`'i adını anarak reddederse o ayar olmadan bir kez daha dener.
        - Başka bir 400 INVALID_ARGUMENT'te aynı isteği YALIN (config'siz) bir kez daha dener; tutarsa model
          bu süreçte hep yalın gider. Yalın da 400 ise ve bu art arda `_GEMINI_BARE_400_LIMIT` farklı
          istemde olduysa model "kullanılamaz" işaretlenir. Tek istemle işaretlenmez: 400 o istemin
          içeriğinden de kaynaklanabilir.
        """
        use_thinking = (
            disable_thinking
            and model not in _GEMINI_NO_THINKING_CONFIG
            and not _gemini_rejects_zero_thinking_budget(model)
        )

        def _send(thinking: bool):
            _gemini_pace()
            return self._client.models.generate_content(
                model=model,
                contents=prompt,
                config=self._config(
                    as_json=as_json, disable_thinking=thinking,
                    max_output_tokens=max_output_tokens, temperature=temperature,
                ),
            )

        def _send_bare():
            _gemini_pace()
            try:
                resp = self._client.models.generate_content(model=model, contents=prompt, config=None)
            except Exception as exc:
                if _gemini_is_invalid_argument(exc):
                    seen = _GEMINI_BARE_400_PROMPTS.setdefault(model, set())
                    seen.add(hash(prompt))
                    if len(seen) >= _GEMINI_BARE_400_LIMIT:
                        self._mark_invalid_argument(model, exc)
                raise
            _GEMINI_BARE_400_PROMPTS.pop(model, None)
            return resp

        if model in _GEMINI_BARE_CONFIG_ONLY:
            return _send_bare()

        try:
            resp = _send(use_thinking)
        except Exception as exc:
            first_exc = exc
            if use_thinking and _gemini_is_thinking_rejected(exc):
                _GEMINI_NO_THINKING_CONFIG.add(model)
                log.warning(
                    "Gemini (%s) thinking_config ayarını kabul etmedi (%s); bu süreçte o ayar olmadan denenecek.",
                    model, exc,
                )
                try:
                    resp = _send(False)
                except Exception as exc2:
                    if not _gemini_is_invalid_argument(exc2):
                        raise
                    first_exc = exc2
                else:
                    _GEMINI_BARE_400_PROMPTS.pop(model, None)
                    return resp
            elif not _gemini_is_invalid_argument(exc):
                raise
            resp = _send_bare()
            if model not in _GEMINI_BARE_CONFIG_ONLY:
                _GEMINI_BARE_CONFIG_ONLY.add(model)
                log.warning(
                    "Gemini (%s) olağan yapılandırmayı 400 INVALID_ARGUMENT ile reddetti (%s) ama yalın "
                    "isteği kabul etti; bu süreçte yalın yapılandırmayla denenecek. Hangi alanın geçersiz "
                    "olduğunu bul (bot/esham/ai/client.py, _config).",
                    model, first_exc,
                )
            return resp
        _GEMINI_BARE_400_PROMPTS.pop(model, None)
        return resp

    def generate(self, prompt: str, *, disable_thinking: bool = False,
                 max_tokens: int = 8192, as_json: bool = False,
                 max_output_tokens: int = 8192, temperature: float = 0.4,
                 model: str | None = None) -> str | None:
        # `model`: göreve özel ilk model (ör. süzgeç); başarısız olursa olağan sıraya düşülür.
        # `max_tokens` eskiden beri yok sayılır (Gemini'de 8192 sabit); davranış korunuyor.
        global _gemini_exhausted_logged
        if not self.enabled:
            return None
        candidates = [m for m in self.models_to_try(model) if m not in _GEMINI_DAILY_EXHAUSTED]
        for m in candidates:
            for attempt in (0, 1):  # 429'da sunucu bekleme önerdiyse aynı model bir kez daha denenir
                try:
                    resp = self._call(
                        m, prompt, as_json=as_json, disable_thinking=disable_thinking,
                        max_output_tokens=max_output_tokens, temperature=temperature,
                    )
                    text = (resp.text or "").strip()
                    if text:
                        return text
                except Exception as exc:
                    if _is_auth_error(exc):
                        _mark_auth_failed("Gemini", exc)
                        return None
                    if _gemini_is_daily_quota(exc):
                        if m not in _GEMINI_DAILY_EXHAUSTED:
                            _GEMINI_DAILY_EXHAUSTED.add(m)
                            log.warning(
                                "Gemini (%s) günlük ücretsiz kotası doldu (429); bu süreçte bir daha "
                                "denenmeyecek, sonraki model veya sağlayıcı deneniyor.", m,
                            )
                    elif _gemini_is_rate_limit(exc):
                        if attempt == 0 and _wait_for_retry(f"Gemini ({m})", exc):
                            continue
                        log.warning("Gemini (%s) rate-limit (429); sonraki model veya fallback deneniyor.", m)
                    elif _gemini_is_model_not_found(exc):
                        self._mark_unavailable(m, exc)
                    else:
                        log.warning("Gemini (%s) üretim hatası (%s); yedek model deneniyor.", m, exc)
                break
        if not self.models_to_try() and not _gemini_exhausted_logged:
            _gemini_exhausted_logged = True
            log.error(
                "Gemini: denenebilecek model kalmadı (hepsi 'model yok' dedi ya da isteği reddetti); "
                "bu süreçte Gemini'ye istek atılmayacak. Model adlarını güncelle."
            )
        return None


# ── Ana LlmClient ─────────────────────────────────────────────────────────────

# ── Görev türleri ──────────────────────────────────────────────────────────────
# Her görev türü için hangi Groq modeli kullanılacağını belirler.
# "filter" görevleri hızlı/ucuz modelle, "analysis" görevleri büyük modelle yapılır.
TASK_MODEL_MAP: dict[str, str] = {
    "filter":   "llama-3.1-8b-instant",    # Haber önem filtresi — binary karar, hızlı
    "tweet":    "llama-3.3-70b-versatile",  # Tweet üretimi — kaliteli metin
    "analysis": "llama-3.3-70b-versatile",  # Rapor analizi — uzun form
    "json":     "llama-3.3-70b-versatile",  # JSON üretimi
    "default":  "llama-3.3-70b-versatile",  # Varsayılan
}


class _DisabledBackend:
    """Sırada olmayan sağlayıcı: hiç kurulmaz, hiç çağrılmaz."""

    enabled = False

    def generate(self, *args, **kwargs) -> None:
        return None


_PROVIDER_LABELS = {"gemini": "Gemini", "groq": "Groq", "deepseek": "DeepSeek"}

_JSON_ONLY_SUFFIX = (
    "\n\nÖNEMLİ: Yanıtın sadece geçerli JSON olsun. "
    "Başka metin, açıklama veya markdown kodu ekleme."
)


class LlmClient:
    """Sağlayıcı zinciri `settings.llm_order` sırasıyla denenir (varsayılan: Gemini → Groq).

    - DeepSeek yalnız sırada açıkça yazılıysa kurulur; anahtarı tanımlı olsa bile varsayılan sırada yoktur.
    - "filter" görevinde Groq hızlı modeli (varsa) kullanılır; diğer görevlerde varsayılan Groq modeli.
    - Sıradaki hiçbir sağlayıcı yanıt vermezse None döner, pipeline şablona düşer.
    """

    def __init__(
        self,
        model_name: str | None = None,
        *,
        max_output_tokens: int = 8192,
        temperature: float = 0.4,
    ) -> None:
        self.max_output_tokens = max_output_tokens
        self.temperature = temperature
        self.model_name = model_name or settings.gemini_model
        self.order: tuple[str, ...] = tuple(settings.llm_order)

        off = _DisabledBackend()
        self._deepseek = _DeepSeekBackend(settings.deepseek_model) if "deepseek" in self.order else off
        self._groq_default = _GroqBackend(settings.groq_model) if "groq" in self.order else off
        self._groq_fast = _GroqBackend(settings.groq_tweet_model) if "groq" in self.order else off
        self._gemini = _GeminiBackend(model_name or settings.gemini_model) if "gemini" in self.order else off

        active = [_PROVIDER_LABELS[name] for name in self.order if self._backend(name, "default").enabled]
        if active:
            log.info("LLM sırası: %s (anahtarı olan: %s).",
                     " → ".join(_PROVIDER_LABELS[name] for name in self.order), ", ".join(active))
        else:
            log.warning("LLM: sıradaki sağlayıcılar için API key yok; şablon üretimi kullanılacak.")

    def _groq_for_task(self, task_type: str) -> "_GroqBackend":
        """Görev türüne göre uygun Groq backend'ini döner."""
        if task_type == "filter":
            return self._groq_fast if self._groq_fast.enabled else self._groq_default
        return self._groq_default

    def _backend(self, name: str, task_type: str):
        if name == "gemini":
            return self._gemini
        if name == "groq":
            return self._groq_for_task(task_type)
        return self._deepseek

    @property
    def enabled(self) -> bool:
        return any(self._backend(name, "default").enabled for name in self.order)

    def generate(self, prompt: str, *, disable_thinking: bool = False,
                 task_type: str = "default") -> str | None:
        """`settings.llm_order` sırasıyla üretim; ilk dolu yanıt döner, hiçbiri yanıt vermezse None."""
        for name in self.order:
            backend = self._backend(name, task_type)
            if not backend.enabled:
                continue
            if name == "gemini":
                result = backend.generate(
                    prompt,
                    disable_thinking=disable_thinking,
                    max_tokens=self.max_output_tokens,
                    # Süzgeç ayrı (ucuz) modelde: analiz modelinin günlük ücretsiz kotasını yemesin.
                    model=settings.gemini_filter_model if task_type == "filter" else None,
                )
            else:
                result = backend.generate(
                    prompt,
                    max_tokens=self.max_output_tokens,
                    temperature=self.temperature,
                )
            if result:
                return result
            log.info("%s başarısız/boş [task=%s]; sıradaki sağlayıcı deneniyor.",
                     _PROVIDER_LABELS[name], task_type)
        return None

    def generate_json(self, prompt: str) -> dict | None:
        """JSON üretim, aynı sırayla: Gemini native JSON modu; Groq/DeepSeek metin modu (istem sonuna not)."""
        for name in self.order:
            backend = self._backend(name, "json")
            if not backend.enabled:
                continue
            if name == "gemini":
                # Gemini native JSON modu (aynı model sırası ve "model yok" kaydıyla)
                raw = backend.generate(
                    prompt,
                    as_json=True,
                    max_output_tokens=self.max_output_tokens,
                    temperature=0.1,
                )
            else:
                # Groq/DeepSeek'te JSON modu kullanılmıyor, prompt'a ekle
                raw = backend.generate(
                    prompt + _JSON_ONLY_SUFFIX,
                    max_tokens=self.max_output_tokens,
                    temperature=0.1,
                )
            if raw:
                result = self._parse_json(raw)
                if result is not None:
                    return result
            log.info("%s JSON üretemedi; sıradaki sağlayıcı deneniyor.", _PROVIDER_LABELS[name])
        return None

    @staticmethod
    def _parse_json(text: str) -> dict | None:
        if not text:
            return None
        text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
        try:
            data = json.loads(text)
            return data if isinstance(data, dict) else None
        except json.JSONDecodeError:
            start, end = text.find("{"), text.rfind("}")
            if 0 <= start < end:
                try:
                    data = json.loads(text[start: end + 1])
                    return data if isinstance(data, dict) else None
                except json.JSONDecodeError:
                    pass
        log.warning("LLM çıktısı JSON olarak ayrıştırılamadı.")
        return None
