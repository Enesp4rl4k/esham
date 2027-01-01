"""Ücretsiz-öncelikli LLM zinciri — ağsız, sahte istemciler ve sahte saatle.

Arka plan (1 Ocak 2027): DeepSeek bakiyesi bitti (402) ve yüklenmeyecek; Groq anahtarının süresi dolmuş
(401) ve koşu başına 69 boş istek gidiyordu. Varsayılan sıra Gemini → Groq; DeepSeek yalnız açıkça istenirse.
"""
from __future__ import annotations

import dataclasses
import logging
from types import SimpleNamespace

import pytest

from esham import config
from esham.ai import client as client_mod
from esham.ai.client import LlmClient, _DeepSeekBackend, _GeminiBackend, _GroqBackend

GROQ_401 = "Error code: 401 - {'error': {'message': 'Invalid API Key', 'type': 'invalid_request_error', 'code': 'invalid_api_key'}}"
GEMINI_BAD_KEY = "400 INVALID_ARGUMENT. {'error': {'code': 400, 'message': 'API key not valid. Please pass a valid API key.', 'status': 'INVALID_ARGUMENT', 'details': [{'reason': 'API_KEY_INVALID'}]}}"
GEMINI_403 = "403 PERMISSION_DENIED. {'error': {'code': 403, 'status': 'PERMISSION_DENIED'}}"
GEMINI_429 = "429 RESOURCE_EXHAUSTED. {'error': {'code': 429, 'status': 'RESOURCE_EXHAUSTED'}}"
GEMINI_429_RETRY = (
    "429 RESOURCE_EXHAUSTED. {'error': {'code': 429, 'message': 'Quota exceeded. Please retry in 12.5s.', "
    "'status': 'RESOURCE_EXHAUSTED', 'details': [{'@type': 'type.googleapis.com/google.rpc.QuotaFailure', "
    "'violations': [{'quotaId': 'GenerateRequestsPerMinutePerProjectPerModel-FreeTier'}]}, "
    "{'@type': 'type.googleapis.com/google.rpc.RetryInfo', 'retryDelay': '12s'}]}}"
)
GEMINI_429_DAILY = (
    "429 RESOURCE_EXHAUSTED. {'error': {'code': 429, 'status': 'RESOURCE_EXHAUSTED', 'details': [{'violations': "
    "[{'quotaId': 'GenerateRequestsPerDayPerProjectPerModel-FreeTier'}]}, {'retryDelay': '30s'}]}}"
)
DEEPSEEK_402 = "Error code: 402 - {'error': {'message': 'Insufficient Balance', 'code': 'invalid_request_error'}}"


class FakeClock:
    """Sahte saat: `sleep` zamanı ilerletir ve beklemeleri kaydeder."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(round(seconds, 6))
        self.now += seconds


class FakeChat:
    """OpenAI uyumlu `client.chat.completions.create` sahtesi (Groq ve DeepSeek)."""

    def __init__(self, *results) -> None:
        self.results = list(results)  # son öğe tekrarlanır
        self.calls: list[str] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, *, model, messages, max_tokens, temperature):
        self.calls.append(model)
        result = self.results[min(len(self.calls), len(self.results)) - 1]
        if isinstance(result, Exception):
            raise result
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=result))])


class FakeGeminiModels:
    def __init__(self, behaviour: dict, clock: FakeClock | None = None) -> None:
        self.behaviour = behaviour  # model adı → yanıt | hata | [sırayla yanıtlar]
        self.calls: list[str] = []
        self.times: list[float] = []
        self.clock = clock

    def generate_content(self, *, model, contents, config):
        self.calls.append(model)
        if self.clock:
            self.times.append(self.clock.now)
        result = self.behaviour.get(model, "tamam")
        if isinstance(result, list):
            result = result.pop(0) if len(result) > 1 else result[0]
        if isinstance(result, Exception):
            raise result
        return SimpleNamespace(text=result)


class RateLimitWithHeader(Exception):
    """Groq SDK'sının 429 hatası gibi: `response.headers['retry-after']` taşır."""

    def __init__(self, retry_after: str) -> None:
        super().__init__("Error code: 429 - {'error': {'message': 'Rate limit reached', 'code': 'rate_limit_exceeded'}}")
        self.status_code = 429
        self.response = SimpleNamespace(headers={"retry-after": retry_after})


@pytest.fixture(autouse=True)
def _clean_gemini_state(monkeypatch):
    monkeypatch.setattr(client_mod, "_GEMINI_UNAVAILABLE_MODELS", set())
    monkeypatch.setattr(client_mod, "_GEMINI_NO_THINKING_CONFIG", set())
    monkeypatch.setattr(client_mod, "_GEMINI_BARE_CONFIG_ONLY", set())
    monkeypatch.setattr(client_mod, "_GEMINI_BARE_400_PROMPTS", {})
    monkeypatch.setattr(client_mod, "_gemini_exhausted_logged", False)


@pytest.fixture
def clock(monkeypatch) -> FakeClock:
    fake = FakeClock()
    monkeypatch.setattr(client_mod, "_clock", fake.time)
    monkeypatch.setattr(client_mod, "_sleep", fake.sleep)
    return fake


def _settings(monkeypatch, **changes):
    base = dict(
        gemini_api_key=None, groq_api_key=None, deepseek_api_key=None,
        gemini_fallback_models=(), llm_order=config.LLM_DEFAULT_ORDER, gemini_filter_model="ana",
        gemini_min_interval_seconds=0.0, llm_max_total_wait_seconds=360.0,
    )
    base.update(changes)
    new = dataclasses.replace(client_mod.settings, **base)
    monkeypatch.setattr(client_mod, "settings", new)
    return new


def _llm(monkeypatch, *, gemini=None, groq=None, groq_fast=None, deepseek=None, clock=None, **changes):
    """Sahte istemcili LlmClient. Verilen sağlayıcılar "anahtarı var" sayılır; sırada olmayan kurulmaz."""
    _settings(monkeypatch, **changes)
    llm = LlmClient("ana")
    fakes = SimpleNamespace(gemini=None, groq=groq, groq_fast=groq_fast, deepseek=deepseek)
    if gemini is not None and isinstance(llm._gemini, _GeminiBackend):
        fakes.gemini = FakeGeminiModels(gemini, clock)
        llm._gemini._client = SimpleNamespace(models=fakes.gemini)
    if groq is not None and isinstance(llm._groq_default, _GroqBackend):
        llm._groq_default._client = groq
    if groq_fast is not None and isinstance(llm._groq_fast, _GroqBackend):
        llm._groq_fast._client = groq_fast
    if deepseek is not None and isinstance(llm._deepseek, _DeepSeekBackend):
        llm._deepseek._client = deepseek
    return llm, fakes


def _records(caplog, level: int) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelno == level]


# ── ESHAM_LLM_ORDER ayrıştırma ───────────────────────────────────────────────

def test_default_order_is_free_first_and_has_no_deepseek():
    assert config.LLM_DEFAULT_ORDER == ("gemini", "groq")
    assert "deepseek" not in config.LLM_DEFAULT_ORDER


@pytest.mark.parametrize("raw, expected", [
    (None, ("gemini", "groq")),
    ("", ("gemini", "groq")),
    ("  ", ("gemini", "groq")),
    (" , ,", ("gemini", "groq")),
    ("groq,gemini", ("groq", "gemini")),
    (" Groq , GEMINI ", ("groq", "gemini")),
    ("gemini", ("gemini",)),
    ("deepseek,gemini,groq", ("deepseek", "gemini", "groq")),
    ("gemini,gemini,groq", ("gemini", "groq")),
    ("openai", ("gemini", "groq")),                 # bilinmeyen ad → varsayılan
    ("deepseek,gemni", ("gemini", "groq")),         # yazım hatası sırayı ücretliye bırakmaz
    ("gemini;groq", ("gemini", "groq")),
])
def test_parse_llm_order(raw, expected):
    assert config.parse_llm_order(raw) == expected


def test_settings_read_order_and_pacing_from_env(monkeypatch):
    monkeypatch.setenv("ESHAM_LLM_ORDER", "groq,deepseek")
    monkeypatch.setenv("ESHAM_GEMINI_MIN_INTERVAL_SECONDS", "4,5")
    monkeypatch.setenv("ESHAM_LLM_MAX_WAIT_SECONDS", "bozuk")
    s = config.Settings()
    assert s.llm_order == ("groq", "deepseek")
    assert s.gemini_min_interval_seconds == 4.5
    assert s.llm_max_total_wait_seconds == config.LLM_MAX_TOTAL_WAIT_SECONDS_DEFAULT
    monkeypatch.setenv("ESHAM_LLM_ORDER", "bilinmeyen")
    monkeypatch.setenv("ESHAM_GEMINI_MIN_INTERVAL_SECONDS", "-3")
    s = config.Settings()
    assert s.llm_order == config.LLM_DEFAULT_ORDER
    assert s.gemini_min_interval_seconds == config.GEMINI_MIN_INTERVAL_SECONDS_DEFAULT


def test_default_wait_budget_fits_inside_the_scheduled_job_step():
    """Zamanlanmış iş adımı 22 dk ile sınırlı; bekleme bütçesi onun yarısını geçmemeli."""
    assert config.LLM_MAX_TOTAL_WAIT_SECONDS_DEFAULT <= 11 * 60
    assert config.LLM_MAX_SINGLE_WAIT_SECONDS <= config.LLM_MAX_TOTAL_WAIT_SECONDS_DEFAULT


# ── Sıra ────────────────────────────────────────────────────────────────────

def test_default_order_gemini_first_groq_untouched_on_success(monkeypatch):
    groq = FakeChat("groq yanıtı")
    llm, fakes = _llm(monkeypatch, gemini={}, groq=groq)
    assert llm.order == ("gemini", "groq")
    assert llm.generate("soru", task_type="analysis") == "tamam"
    assert fakes.gemini.calls == ["ana"] and groq.calls == []


def test_gemini_failure_falls_back_to_groq(monkeypatch):
    groq = FakeChat("groq yanıtı")
    llm, fakes = _llm(monkeypatch, gemini={"ana": RuntimeError("500 INTERNAL")}, groq=groq)
    assert llm.generate("soru", task_type="analysis") == "groq yanıtı"
    assert fakes.gemini.calls == ["ana"] and len(groq.calls) == 1


def test_filter_task_uses_fast_groq_model_after_gemini(monkeypatch):
    groq, fast = FakeChat("varsayılan"), FakeChat("hızlı")
    llm, _ = _llm(monkeypatch, gemini={"ana": RuntimeError("500 INTERNAL")}, groq=groq, groq_fast=fast)
    assert llm.generate("soru", task_type="filter") == "hızlı"
    assert llm.generate("soru", task_type="analysis") == "varsayılan"


def test_deepseek_is_never_built_or_called_in_default_order_even_with_key(monkeypatch):
    deepseek = FakeChat("deepseek yanıtı")
    llm, fakes = _llm(
        monkeypatch, gemini={"ana": RuntimeError("500 INTERNAL")}, groq=FakeChat(RuntimeError("boom")),
        deepseek=deepseek, deepseek_api_key="tanimli-ama-kullanilmaz",
    )
    assert not isinstance(llm._deepseek, _DeepSeekBackend)
    assert llm.generate("soru") is None
    assert llm.generate_json("soru") is None
    assert deepseek.calls == []


def test_only_deepseek_key_means_ai_disabled_by_default(monkeypatch):
    llm, _ = _llm(monkeypatch, deepseek_api_key="tanimli")
    assert llm.enabled is False
    assert llm.generate("soru") is None


def test_deepseek_used_only_when_explicitly_ordered(monkeypatch):
    deepseek, groq = FakeChat("deepseek yanıtı"), FakeChat("groq yanıtı")
    llm, fakes = _llm(monkeypatch, gemini={}, groq=groq, deepseek=deepseek,
                      llm_order=("deepseek", "gemini", "groq"))
    assert llm.generate("soru") == "deepseek yanıtı"
    assert fakes.gemini.calls == [] and groq.calls == []


def test_deepseek_402_still_disables_deepseek_and_falls_through(monkeypatch):
    deepseek = FakeChat(RuntimeError(DEEPSEEK_402))
    llm, fakes = _llm(monkeypatch, gemini={}, deepseek=deepseek, llm_order=("deepseek", "gemini"))
    assert llm.generate("soru") == "tamam"
    assert llm.generate("soru") == "tamam"
    assert len(deepseek.calls) == 1
    assert fakes.gemini.calls == ["ana", "ana"]


def test_provider_outside_order_is_not_used(monkeypatch):
    groq = FakeChat("groq yanıtı")
    llm, _ = _llm(monkeypatch, gemini={"ana": RuntimeError("500 INTERNAL")}, groq=groq, llm_order=("gemini",))
    assert llm.generate("soru") is None
    assert groq.calls == []


def test_generate_json_follows_order_gemini_native_then_groq_text(monkeypatch):
    groq = FakeChat('```json\n{"b": 2}\n```')
    llm, fakes = _llm(monkeypatch, gemini={"ana": '{"a": 1}'}, groq=groq)
    assert llm.generate_json("soru") == {"a": 1}
    assert groq.calls == []
    fakes.gemini.behaviour["ana"] = "json değil"
    assert llm.generate_json("soru") == {"b": 2}
    assert len(groq.calls) == 1


def test_no_provider_answers_returns_none(monkeypatch):
    llm, _ = _llm(monkeypatch, gemini={"ana": RuntimeError("500 INTERNAL")}, groq=FakeChat(RuntimeError("boom")))
    assert llm.enabled is True
    assert llm.generate("soru", task_type="filter") is None
    assert llm.generate_json("soru") is None


# ── Geçersiz anahtar: bir kez denenir, tek ERROR ─────────────────────────────

def test_invalid_groq_key_is_tried_once_per_process_with_single_error(monkeypatch, caplog):
    groq, fast = FakeChat(RuntimeError(GROQ_401)), FakeChat(RuntimeError(GROQ_401))
    llm, _ = _llm(monkeypatch, gemini={"ana": RuntimeError("500 INTERNAL")}, groq=groq, groq_fast=fast)
    with caplog.at_level(logging.DEBUG):
        for _ in range(69):
            assert llm.generate("soru", task_type="filter") is None
        assert llm.generate("soru", task_type="analysis") is None
    assert len(fast.calls) + len(groq.calls) == 1  # hızlı ve varsayılan model aynı anahtarı paylaşır
    errors = _records(caplog, logging.ERROR)
    assert len(errors) == 1 and "Groq" in errors[0] and "bir daha denenmeyecek" in errors[0]


def test_invalid_key_memory_is_shared_across_client_instances(monkeypatch):
    first = FakeChat(RuntimeError(GROQ_401))
    llm, _ = _llm(monkeypatch, groq=first)
    assert llm.generate("soru") is None
    second = FakeChat("yanıt")
    other, _ = _llm(monkeypatch, groq=second)
    assert other.enabled is False
    assert other.generate("soru") is None
    assert len(first.calls) == 1 and second.calls == []


@pytest.mark.parametrize("message", [GEMINI_BAD_KEY, GEMINI_403])
def test_invalid_gemini_key_is_tried_once_and_other_models_are_skipped(monkeypatch, caplog, message):
    groq = FakeChat("groq yanıtı")
    llm, fakes = _llm(monkeypatch, gemini={"ana": RuntimeError(message)}, groq=groq,
                      gemini_fallback_models=("yedek-a", "yedek-b"))
    with caplog.at_level(logging.DEBUG):
        assert llm.generate("soru") == "groq yanıtı"
        assert llm.generate("soru") == "groq yanıtı"
        assert llm.generate_json("soru") is None  # Groq metni JSON değil; Gemini'ye yine gidilmez
    assert fakes.gemini.calls == ["ana"]
    assert len(_records(caplog, logging.ERROR)) == 1


def test_auth_error_detected_from_status_code_attribute(monkeypatch):
    exc = RuntimeError("Unauthorized")
    exc.status_code = 401
    groq = FakeChat(exc)
    llm, _ = _llm(monkeypatch, groq=groq)
    assert llm.generate("soru") is None and llm.generate("soru") is None
    assert len(groq.calls) == 1


def test_rate_limit_and_plain_errors_are_not_treated_as_invalid_key(monkeypatch):
    groq = FakeChat(RuntimeError("Error code: 429 - rate_limit_exceeded"), RuntimeError("Error code: 500"), "yanıt")
    llm, _ = _llm(monkeypatch, groq=groq)
    assert llm.generate("soru") is None
    assert llm.generate("soru") is None
    assert llm.generate("soru") == "yanıt"
    assert len(groq.calls) == 3


# ── Hız düzenleyici ──────────────────────────────────────────────────────────

def test_gemini_requests_are_spaced_by_min_interval(monkeypatch, clock):
    llm, fakes = _llm(monkeypatch, gemini={}, clock=clock, gemini_min_interval_seconds=6.0)
    for _ in range(4):
        assert llm.generate("soru", task_type="filter") == "tamam"
    assert fakes.gemini.times == [1000.0, 1006.0, 1012.0, 1018.0]
    assert clock.sleeps == [6.0, 6.0, 6.0]  # ilk istek beklemez


def test_pacer_only_waits_for_the_remaining_part_of_the_interval(monkeypatch, clock):
    llm, fakes = _llm(monkeypatch, gemini={}, clock=clock, gemini_min_interval_seconds=6.0)
    llm.generate("soru")
    clock.now += 2.5          # araya başka iş girdi
    llm.generate("soru")
    clock.now += 60.0         # aralık çoktan geçti
    llm.generate("soru")
    assert clock.sleeps == [3.5]


def test_pacer_is_shared_across_clients_and_counts_fallback_models(monkeypatch, clock):
    llm, fakes = _llm(monkeypatch, gemini={"ana": RuntimeError("500 INTERNAL")}, clock=clock,
                      gemini_min_interval_seconds=6.0, gemini_fallback_models=("yedek-a",))
    assert llm.generate("soru") == "tamam"      # ana (hata) → 6 sn → yedek-a
    other = LlmClient("ana")
    other._gemini._client = SimpleNamespace(models=fakes.gemini)
    assert other.generate("soru") == "tamam"
    assert fakes.gemini.times == [1000.0, 1006.0, 1012.0, 1018.0]


def test_zero_interval_disables_pacer_and_groq_is_not_paced(monkeypatch, clock):
    llm, fakes = _llm(monkeypatch, gemini={}, clock=clock, gemini_min_interval_seconds=0.0)
    for _ in range(3):
        llm.generate("soru")
    groq_llm, _ = _llm(monkeypatch, groq=FakeChat("yanıt"), gemini_min_interval_seconds=6.0)
    for _ in range(3):
        groq_llm.generate("soru")
    assert clock.sleeps == []


def test_pacing_stops_waiting_when_wait_budget_is_spent(monkeypatch, clock, caplog):
    llm, fakes = _llm(monkeypatch, gemini={}, clock=clock,
                      gemini_min_interval_seconds=6.0, llm_max_total_wait_seconds=15.0)
    with caplog.at_level(logging.DEBUG):
        for _ in range(69):
            assert llm.generate("soru", task_type="filter") == "tamam"
    assert clock.sleeps == [6.0, 6.0]            # 12 sn; üçüncü bekleme 15 sn bütçeyi aşardı
    assert sum(clock.sleeps) <= 15.0
    assert len(fakes.gemini.calls) == 69          # bütçe bitince istekler beklemeden gider
    budget_warnings = [m for m in _records(caplog, logging.WARNING) if "bekleme bütçesi" in m]
    assert len(budget_warnings) == 1


# ── 429: sunucunun önerdiği bekleme ve üst sınırlar ───────────────────────────

def test_gemini_429_with_server_delay_waits_and_retries_same_model_once(monkeypatch, clock):
    llm, fakes = _llm(monkeypatch, gemini={"ana": [RuntimeError(GEMINI_429_RETRY), "tamam"]}, clock=clock)
    assert llm.generate("soru") == "tamam"
    assert fakes.gemini.calls == ["ana", "ana"]
    assert clock.sleeps == [12.0]


def test_gemini_429_twice_moves_to_next_model_without_second_wait(monkeypatch, clock):
    llm, fakes = _llm(monkeypatch, gemini={"ana": RuntimeError(GEMINI_429_RETRY)}, clock=clock,
                      gemini_fallback_models=("yedek-a",))
    assert llm.generate("soru") == "tamam"
    assert fakes.gemini.calls == ["ana", "ana", "yedek-a"]
    assert clock.sleeps == [12.0]


def test_gemini_429_without_server_delay_does_not_wait(monkeypatch, clock):
    groq = FakeChat("groq yanıtı")
    llm, fakes = _llm(monkeypatch, gemini={"ana": RuntimeError(GEMINI_429)}, groq=groq, clock=clock)
    assert llm.generate("soru") == "groq yanıtı"
    assert fakes.gemini.calls == ["ana"] and clock.sleeps == []


def test_429_delay_longer_than_single_cap_is_not_waited(monkeypatch, clock):
    long_delay = GEMINI_429_RETRY.replace("'12s'", "'900s'")
    groq = FakeChat("groq yanıtı")
    llm, fakes = _llm(monkeypatch, gemini={"ana": RuntimeError(long_delay)}, groq=groq, clock=clock)
    assert llm.generate("soru") == "groq yanıtı"
    assert fakes.gemini.calls == ["ana"] and clock.sleeps == []


def test_total_429_wait_is_capped_by_process_budget(monkeypatch, clock):
    """Her çağrı 429 + 12 sn öneri verse bile toplam bekleme bütçeyi (30 sn) aşamaz."""
    groq = FakeChat("groq yanıtı")
    llm, fakes = _llm(monkeypatch, gemini={"ana": RuntimeError(GEMINI_429_RETRY)}, groq=groq, clock=clock,
                      llm_max_total_wait_seconds=30.0)
    for _ in range(69):
        assert llm.generate("soru", task_type="filter") == "groq yanıtı"
    assert clock.sleeps == [12.0, 12.0]
    assert clock.now - 1000.0 <= 30.0
    assert len(fakes.gemini.calls) == 2 * 2 + 67  # iki çağrıda bekleyip yeniden denedi, sonra tek deneme


def test_pacing_and_429_waits_share_one_budget(monkeypatch, clock):
    llm, fakes = _llm(monkeypatch, gemini={"ana": [RuntimeError(GEMINI_429_RETRY), "tamam"]}, clock=clock,
                      gemini_min_interval_seconds=6.0, llm_max_total_wait_seconds=20.0)
    assert llm.generate("soru") == "tamam"       # 12 sn (429) beklendi; yeniden denemede aralık zaten geçmiş
    assert llm.generate("soru") == "tamam"       # 6 sn (hız düzeni) → toplam 18
    assert llm.generate("soru") == "tamam"       # 6 sn daha 20'yi aşar → beklenmez
    assert clock.sleeps == [12.0, 6.0]


def test_gemini_daily_quota_marks_model_exhausted_without_waiting(monkeypatch, clock, caplog):
    llm, fakes = _llm(monkeypatch, gemini={"ana": RuntimeError(GEMINI_429_DAILY)}, clock=clock,
                      gemini_fallback_models=("yedek-a",))
    with caplog.at_level(logging.DEBUG):
        for _ in range(5):
            assert llm.generate("soru") == "tamam"
    assert fakes.gemini.calls == ["ana"] + ["yedek-a"] * 5
    assert clock.sleeps == []
    assert len([m for m in _records(caplog, logging.WARNING) if "günlük ücretsiz kotası" in m]) == 1
    assert _records(caplog, logging.ERROR) == []


def test_groq_429_honours_retry_after_header_once(monkeypatch, clock):
    groq = FakeChat(RateLimitWithHeader("7"), "yanıt")
    llm, _ = _llm(monkeypatch, groq=groq, clock=clock)
    assert llm.generate("soru") == "yanıt"
    assert len(groq.calls) == 2 and clock.sleeps == [7.0]


def test_groq_429_with_long_retry_after_falls_through_without_waiting(monkeypatch, clock):
    groq = FakeChat(RateLimitWithHeader("3600"))
    llm, _ = _llm(monkeypatch, groq=groq, clock=clock)
    assert llm.generate("soru") is None
    assert len(groq.calls) == 1 and clock.sleeps == []


@pytest.mark.parametrize("message, expected", [
    (GEMINI_429_RETRY, 12.0),
    ("429 RESOURCE_EXHAUSTED. Please retry in 34.25s.", 34.25),
    ("Rate limit reached ... Please try again in 7.66s.", 7.66),
    ("Rate limit reached ... Please try again in 2m59.5s.", 179.5),
    (GEMINI_429, None),
])
def test_retry_after_parsing(message, expected):
    assert client_mod._retry_after_seconds(RuntimeError(message)) == expected


def test_worst_case_run_fits_in_job_time_with_defaults(monkeypatch, clock):
    """1 Ocak koşusu kadar (69 süzgeç çağrısı) istek, varsayılan ayarlarla bekleme bütçesini aşmaz."""
    llm, fakes = _llm(
        monkeypatch, gemini={}, clock=clock,
        gemini_min_interval_seconds=config.GEMINI_MIN_INTERVAL_SECONDS_DEFAULT,
        llm_max_total_wait_seconds=config.LLM_MAX_TOTAL_WAIT_SECONDS_DEFAULT,
    )
    for _ in range(69):
        assert llm.generate("soru", task_type="filter") == "tamam"
    assert len(fakes.gemini.calls) == 69
    assert sum(clock.sleeps) <= config.LLM_MAX_TOTAL_WAIT_SECONDS_DEFAULT < 22 * 60


# ── Süzgeç görevi ayrı Gemini modelinde ──────────────────────────────────────

NOT_FOUND = "404 NOT_FOUND. {'error': {'code': 404, 'message': 'models/suzgec is not found for API version v1beta', 'status': 'NOT_FOUND'}}"


def test_filter_model_default_is_the_cheap_model_defined_once():
    assert config.GEMINI_FILTER_DEFAULT_MODEL == config.GEMINI_TWEET_DEFAULT_MODEL == "gemini-3.5-flash-lite"
    assert config.GEMINI_FILTER_DEFAULT_MODEL != config.GEMINI_DEFAULT_MODEL
    assert config.GEMINI_DEFAULT_MODEL in config.GEMINI_FALLBACK_MODELS  # süzgeç modeli düşerse analiz modeli sırada


def test_filter_model_env_parsing(monkeypatch):
    monkeypatch.delenv("ESHAM_GEMINI_FILTER_MODEL", raising=False)
    assert config.Settings().gemini_filter_model == config.GEMINI_FILTER_DEFAULT_MODEL
    monkeypatch.setenv("ESHAM_GEMINI_FILTER_MODEL", "")
    assert config.Settings().gemini_filter_model == config.GEMINI_FILTER_DEFAULT_MODEL
    monkeypatch.setenv("ESHAM_GEMINI_FILTER_MODEL", "   ")
    assert config.Settings().gemini_filter_model == config.GEMINI_FILTER_DEFAULT_MODEL
    monkeypatch.setenv("ESHAM_GEMINI_FILTER_MODEL", "  ozel-suzgec ")
    assert config.Settings().gemini_filter_model == "ozel-suzgec"
    # tweet modelini değiştirmek süzgeç modelini değiştirmez
    monkeypatch.delenv("ESHAM_GEMINI_FILTER_MODEL")
    monkeypatch.setenv("ESHAM_TWEET_MODEL", "ozel-tweet")
    assert config.Settings().gemini_filter_model == config.GEMINI_FILTER_DEFAULT_MODEL


def test_filter_task_uses_filter_model_and_other_tasks_use_configured_model(monkeypatch):
    llm, fakes = _llm(monkeypatch, gemini={}, gemini_filter_model="suzgec",
                      gemini_fallback_models=("ana", "yedek-a"))
    assert llm.generate("soru", disable_thinking=True, task_type="filter") == "tamam"
    assert llm.generate("soru", task_type="analysis") == "tamam"
    assert llm.generate("soru") == "tamam"
    assert llm.generate_json("soru") is None  # "tamam" JSON değil; yalnız hangi modele gittiğine bakılıyor
    assert fakes.gemini.calls == ["suzgec", "ana", "ana", "ana"]


def test_real_default_names_filter_goes_to_flash_lite_analysis_to_flash(monkeypatch):
    _settings(monkeypatch, gemini_filter_model=config.GEMINI_FILTER_DEFAULT_MODEL,
              gemini_fallback_models=config.GEMINI_FALLBACK_MODELS)
    llm = LlmClient(config.GEMINI_DEFAULT_MODEL)  # analizci böyle kurar
    fake = FakeGeminiModels({})
    llm._gemini._client = SimpleNamespace(models=fake)
    llm.generate("soru", task_type="filter")
    llm.generate("soru", task_type="analysis")
    assert fake.calls == ["gemini-3.5-flash-lite", "gemini-3.8-flash"]


def test_missing_filter_model_falls_back_to_configured_model_then_fallbacks_once(monkeypatch, caplog):
    llm, fakes = _llm(monkeypatch, gemini={"suzgec": RuntimeError(NOT_FOUND)}, gemini_filter_model="suzgec",
                      gemini_fallback_models=("yedek-a",))
    with caplog.at_level(logging.DEBUG):
        for _ in range(3):
            assert llm.generate("soru", task_type="filter") == "tamam"
    assert fakes.gemini.calls == ["suzgec", "ana", "ana", "ana"]  # 404 bir kez denenir
    assert len(_records(caplog, logging.ERROR)) == 1


def test_filter_fallback_order_is_filter_model_configured_model_then_fallback_list(monkeypatch):
    boom = RuntimeError("500 INTERNAL")
    llm, fakes = _llm(monkeypatch, gemini={"suzgec": boom, "ana": boom, "yedek-a": boom},
                      gemini_filter_model="suzgec", gemini_fallback_models=("yedek-a", "suzgec", "yedek-b"))
    assert llm.generate("soru", task_type="filter") == "tamam"
    assert fakes.gemini.calls == ["suzgec", "ana", "yedek-a", "yedek-b"]


def test_filter_model_daily_quota_falls_back_and_is_skipped_afterwards(monkeypatch, clock):
    llm, fakes = _llm(monkeypatch, gemini={"suzgec": RuntimeError(GEMINI_429_DAILY)}, clock=clock,
                      gemini_filter_model="suzgec")
    for _ in range(3):
        assert llm.generate("soru", task_type="filter") == "tamam"
    assert fakes.gemini.calls == ["suzgec", "ana", "ana", "ana"]
    assert clock.sleeps == []


def test_filter_model_shares_pacer_and_invalid_key_memory(monkeypatch, clock, caplog):
    llm, fakes = _llm(monkeypatch, gemini={}, clock=clock, gemini_filter_model="suzgec",
                      gemini_min_interval_seconds=6.0)
    llm.generate("soru", task_type="filter")
    llm.generate("soru", task_type="analysis")
    llm.generate("soru", task_type="filter")
    assert fakes.gemini.times == [1000.0, 1006.0, 1012.0]  # hız düzeni modelden bağımsız, ortak
    fakes.gemini.behaviour["suzgec"] = RuntimeError(GEMINI_BAD_KEY)
    assert llm.generate("soru", task_type="filter") is None
    assert llm.generate("soru", task_type="analysis") is None  # anahtar geçersiz: hiçbir modele gidilmez
    assert fakes.gemini.calls.count("suzgec") == 3 and fakes.gemini.calls.count("ana") == 1


def test_filter_model_when_gemini_fails_still_reaches_fast_groq(monkeypatch):
    fast = FakeChat("hızlı")
    boom = RuntimeError("500 INTERNAL")
    llm, fakes = _llm(monkeypatch, gemini={"suzgec": boom, "ana": boom}, groq=FakeChat("varsayılan"),
                      groq_fast=fast, gemini_filter_model="suzgec")
    assert llm.generate("soru", task_type="filter") == "hızlı"
    assert fakes.gemini.calls == ["suzgec", "ana"]
