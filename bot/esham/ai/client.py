"""Ortak LLM istemcisi — görev bazlı provider seçimi.

Öncelik sırası: DeepSeek primary → Groq fallback → Gemini son fallback.

- DeepSeek (api.deepseek.com): primary provider — ucuz, yüksek kalite, OpenAI uyumlu
  deepseek-chat  : hızlı/ucuz, genel analiz + tweet
  deepseek-reasoner: R1 modeli, derin akıl yürütme (ESHAM_DEEPSEEK_MODEL ile seçilir)
- Groq: ikinci fallback — ücretsiz tier (dakikada 30 req), llama-3.3-70b-versatile
- Gemini: son fallback — her ikisi de başarısız/yoksa devreye girer

DeepSeek key yoksa Groq primary olur (eski davranış korunur).
Her üçü de yoksa None döner, pipeline şablona düşer.

Bağımlılıklar:
    pip install openai>=1.0.0   # DeepSeek OpenAI-uyumlu SDK kullanır
    pip install groq==0.13.1    # Groq için

Rate-limit (429) yönetimi:
- DeepSeek 429 → Groq fallback
- Groq 429 → Gemini fallback
- Hepsi başarısız → None
"""
from __future__ import annotations

import json
import re

from ..config import get_logger, settings

log = get_logger(__name__)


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
        return self._client is not None

    def generate(self, prompt: str, *, max_tokens: int = 8192, temperature: float = 0.4) -> str | None:
        if not self._client:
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
            if "402" in msg or "insufficient_balance" in msg.lower():
                log.warning("DeepSeek bakiyesi bitti (402); DeepSeek devre dışı bırakılıyor, fallback'e geçiliyor.")
                self._client = None
                return None
            is_rate = "429" in msg or "rate_limit" in msg.lower() or "rate limit" in msg.lower()
            if is_rate:
                log.warning("DeepSeek rate-limit (429); Groq fallback'e geçiliyor.")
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
        return self._client is not None

    def generate(self, prompt: str, *, max_tokens: int = 8192, temperature: float = 0.4) -> str | None:
        if not self._client:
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
            is_rate = "429" in msg or "rate_limit" in msg.lower() or "rate limit" in msg.lower()
            is_too_large = "413" in msg or "payload too large" in msg.lower()
            if is_rate:
                log.warning("Groq rate-limit (429); Gemini fallback'e geçiliyor.")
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
                log.error("Groq 413: payload hatası; Gemini fallback'e geçiliyor.")
            else:
                log.error("Groq üretim hatası: %s", exc)
            return None


# ── Gemini backend ────────────────────────────────────────────────────────────

# Bu süreçte "model yok" (404/NOT_FOUND) yanıtı vermiş Gemini model adları. Emekliye ayrılmış bir ad
# her çağrıda yeniden denenmesin (koşu başına onlarca boş istek) ve günlükte TEK bir ERROR satırı çıksın.
_GEMINI_UNAVAILABLE_MODELS: set[str] = set()
# Bu süreçte `thinking_config`'i reddetmiş (400) modeller: bir daha o ayarla denenmez.
_GEMINI_NO_THINKING_CONFIG: set[str] = set()
_gemini_exhausted_logged = False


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
        return self._client is not None

    def _config(self, *, as_json: bool = False, disable_thinking: bool = False,
                max_output_tokens: int = 8192, temperature: float = 0.4):
        from google.genai import types
        kwargs: dict = {"max_output_tokens": max_output_tokens, "temperature": temperature}
        if as_json:
            kwargs["response_mime_type"] = "application/json"
        if disable_thinking:
            kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=0)
        return types.GenerateContentConfig(**kwargs)

    def models_to_try(self) -> list[str]:
        """Deneme sırası: yapılandırılan model, sonra config'teki yedekler; "model yok" demiş olanlar hariç."""
        names = [self.model]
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

    def _call(self, model: str, prompt: str, *, as_json: bool, disable_thinking: bool,
              max_output_tokens: int, temperature: float):
        """Tek model çağrısı. Model `thinking_config`'i reddederse o ayar olmadan bir kez daha dener."""
        use_thinking = disable_thinking and model not in _GEMINI_NO_THINKING_CONFIG

        def _send(thinking: bool):
            return self._client.models.generate_content(
                model=model,
                contents=prompt,
                config=self._config(
                    as_json=as_json, disable_thinking=thinking,
                    max_output_tokens=max_output_tokens, temperature=temperature,
                ),
            )

        try:
            return _send(use_thinking)
        except Exception as exc:
            if not (use_thinking and _gemini_is_thinking_rejected(exc)):
                raise
            _GEMINI_NO_THINKING_CONFIG.add(model)
            log.warning(
                "Gemini (%s) thinking_config ayarını kabul etmedi (%s); bu süreçte o ayar olmadan denenecek.",
                model, exc,
            )
            return _send(False)

    def generate(self, prompt: str, *, disable_thinking: bool = False,
                 max_tokens: int = 8192, as_json: bool = False,
                 max_output_tokens: int = 8192, temperature: float = 0.4) -> str | None:
        # `max_tokens` eskiden beri yok sayılır (Gemini'de 8192 sabit); davranış korunuyor.
        global _gemini_exhausted_logged
        if not self._client:
            return None
        candidates = self.models_to_try()
        for m in candidates:
            try:
                resp = self._call(
                    m, prompt, as_json=as_json, disable_thinking=disable_thinking,
                    max_output_tokens=max_output_tokens, temperature=temperature,
                )
                text = (resp.text or "").strip()
                if text:
                    return text
            except Exception as exc:
                if _gemini_is_rate_limit(exc):
                    log.warning("Gemini (%s) rate-limit (429); sonraki model veya fallback deneniyor.", m)
                elif _gemini_is_model_not_found(exc):
                    self._mark_unavailable(m, exc)
                else:
                    log.warning("Gemini (%s) üretim hatası (%s); yedek model deneniyor.", m, exc)
        if not self.models_to_try() and not _gemini_exhausted_logged:
            _gemini_exhausted_logged = True
            log.error(
                "Gemini: denenebilecek model kalmadı (hepsi 'model yok' dedi); "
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


# Groq primary tüm görevler için — dakikada 30 req ücretsiz kota, Gemini'den çok cömert.
# Gemini fallback olarak kalır: Groq rate-limit veya hata verirse devreye girer.
_GEMINI_PRIMARY_TASKS: frozenset[str] = frozenset()  # artık hiçbir görev için Gemini primary değil


class LlmClient:
    """Görev bazlı provider seçimi: DeepSeek primary → Groq fallback → Gemini son fallback.

    task_type bazlı öncelik:
    - "filter": DeepSeek → Groq fast (llama-3.1-8b-instant) → Groq default → Gemini
    - diğer tüm görevler: DeepSeek → Groq default → Gemini

    DeepSeek key yoksa Groq primary olur (eski davranış).
    Her üçü de başarısız/yoksa None döner, pipeline şablona düşer.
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
        self.model_name = model_name or settings.deepseek_model

        self._deepseek = _DeepSeekBackend(settings.deepseek_model)
        self._groq_default = _GroqBackend(settings.groq_model)
        self._groq_fast = _GroqBackend(settings.groq_tweet_model)
        self._gemini = _GeminiBackend(model_name or settings.gemini_model)

        if self._deepseek.enabled:
            log.info(
                "LLM: DeepSeek primary (%s) + Groq fallback (%s) + Gemini son fallback.",
                settings.deepseek_model, settings.groq_model,
            )
        elif self._groq_default.enabled:
            log.info(
                "LLM: Groq primary (%s) + Gemini fallback (%s) — DeepSeek key yok.",
                settings.groq_model, settings.gemini_model,
            )
        elif self._gemini.enabled:
            log.info("LLM: Gemini only (%s) — DeepSeek ve Groq key yok.", settings.gemini_model)
        else:
            log.warning("LLM: API key yok; şablon üretimi kullanılacak.")

    def _groq_for_task(self, task_type: str) -> "_GroqBackend":
        """Görev türüne göre uygun Groq backend'ini döner."""
        if task_type == "filter":
            return self._groq_fast if self._groq_fast.enabled else self._groq_default
        return self._groq_default

    @property
    def enabled(self) -> bool:
        return self._deepseek.enabled or self._groq_default.enabled or self._gemini.enabled

    def generate(self, prompt: str, *, disable_thinking: bool = False,
                 task_type: str = "default") -> str | None:
        """Provider zinciriyle üretim: DeepSeek → Groq → Gemini.

        task_type:
        - "filter" → DeepSeek → Groq fast → Groq default → Gemini
        - diğer tüm → DeepSeek → Groq default → Gemini
        """
        if not self.enabled:
            return None

        # 1. DeepSeek primary
        if self._deepseek.enabled:
            result = self._deepseek.generate(
                prompt,
                max_tokens=self.max_output_tokens,
                temperature=self.temperature,
            )
            if result:
                return result
            log.info("DeepSeek başarısız/boş [task=%s]; Groq fallback deneniyor.", task_type)

        # 2. Groq fallback
        groq = self._groq_for_task(task_type)
        if groq.enabled:
            result = groq.generate(
                prompt,
                max_tokens=self.max_output_tokens,
                temperature=self.temperature,
            )
            if result:
                return result
            log.info("Groq başarısız/boş [task=%s]; Gemini fallback deneniyor.", task_type)

        # 3. Gemini son fallback
        if self._gemini.enabled:
            return self._gemini.generate(
                prompt,
                disable_thinking=disable_thinking,
                max_tokens=self.max_output_tokens,
            )
        return None

    def generate_json(self, prompt: str) -> dict | None:
        """JSON üretim — Groq önce (text modu), sonra Gemini (native JSON)."""
        if not self.enabled:
            return None

        # Groq'ta JSON modu yok, prompt'a ekle
        if self._groq_default.enabled:
            json_prompt = (
                prompt
                + "\n\nÖNEMLİ: Yanıtın sadece geçerli JSON olsun. "
                "Başka metin, açıklama veya markdown kodu ekleme."
            )
            raw = self._groq_default.generate(
                json_prompt,
                max_tokens=self.max_output_tokens,
                temperature=0.1,
            )
            if raw:
                result = self._parse_json(raw)
                if result is not None:
                    return result
            log.info("Groq JSON parse başarısız; Gemini fallback deneniyor.")

        # Gemini native JSON modu (aynı model sırası ve "model yok" kaydıyla)
        if self._gemini.enabled:
            raw = self._gemini.generate(
                prompt,
                as_json=True,
                max_output_tokens=self.max_output_tokens,
                temperature=0.1,
            )
            if raw:
                return self._parse_json(raw)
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
