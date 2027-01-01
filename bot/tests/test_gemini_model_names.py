"""Gemini model adları ve "model yok" (404) davranışı — ağsız, sahte istemciyle.

Arka plan: 31 Aralık 2026 / 1 Ocak 2027 yayın koşularında Gemini her çağrıda 404 verdi
(`gemini-2.0-flash` kapatılmış, `gemini-1.5-flash` yok); koşu başına 69 çağrı × 2 boş istek.
"""
from __future__ import annotations

import dataclasses
import logging
from types import SimpleNamespace

import pytest

from esham import config
from esham.ai import client as client_mod
from esham.ai.client import LlmClient, _GeminiBackend

RETIRED = ("gemini-1.5-flash", "gemini-2.0-flash", "gemini-2.0-flash-lite", "gemini-2.5-flash")

NOT_FOUND_RETIRED = (
    "404 NOT_FOUND. {'error': {'code': 404, 'message': 'This model models/gemini-2.0-flash is no longer "
    "available. Please update your code to use models/gemini-3.8-flash', 'status': 'NOT_FOUND'}}"
)
NOT_FOUND_UNKNOWN = (
    "404 NOT_FOUND. {'error': {'code': 404, 'message': 'models/gemini-1.5-flash is not found for API version "
    "v1beta, or is not supported for generateContent', 'status': 'NOT_FOUND'}}"
)
RATE_LIMIT = "429 RESOURCE_EXHAUSTED. {'error': {'code': 429, 'status': 'RESOURCE_EXHAUSTED'}}"
THINKING_REJECTED = (
    "400 INVALID_ARGUMENT. {'error': {'code': 400, 'message': 'thinking_budget is not supported for this "
    "model', 'status': 'INVALID_ARGUMENT'}}"
)


class FakeModels:
    """`client.models.generate_content` sahtesi: model adına göre yanıt ya da hata."""

    def __init__(self, behaviour: dict):
        self.behaviour = behaviour
        self.calls: list[str] = []
        self.configs: list = []

    def generate_content(self, *, model, contents, config):
        self.calls.append(model)
        self.configs.append(config)
        result = self.behaviour.get(model, "tamam")
        if callable(result):
            result = result(config)
        if isinstance(result, Exception):
            raise result
        return SimpleNamespace(text=result)


@pytest.fixture(autouse=True)
def _clean_process_state(monkeypatch):
    monkeypatch.setattr(client_mod, "_GEMINI_UNAVAILABLE_MODELS", set())
    monkeypatch.setattr(client_mod, "_GEMINI_NO_THINKING_CONFIG", set())
    monkeypatch.setattr(client_mod, "_GEMINI_BARE_CONFIG_ONLY", set())
    monkeypatch.setattr(client_mod, "_GEMINI_BARE_400_PROMPTS", {})
    monkeypatch.setattr(client_mod, "_gemini_exhausted_logged", False)


def _settings(monkeypatch, **changes):
    changes.setdefault("gemini_fallback_models", ("yedek-a", "yedek-b"))
    new = dataclasses.replace(client_mod.settings, **changes)
    monkeypatch.setattr(client_mod, "settings", new)
    return new


def _backend(monkeypatch, model: str, behaviour: dict, **changes) -> tuple[_GeminiBackend, FakeModels]:
    _settings(monkeypatch, gemini_api_key=None, **changes)
    backend = _GeminiBackend(model)
    fake = FakeModels(behaviour)
    backend._client = SimpleNamespace(models=fake)
    return backend, fake


def _errors(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]


# ── Model adları tek yerde ve emekli ad yok ──────────────────────────────────

def test_defaults_and_fallbacks_contain_no_retired_model():
    names = (config.GEMINI_DEFAULT_MODEL, config.GEMINI_TWEET_DEFAULT_MODEL, *config.GEMINI_FALLBACK_MODELS)
    assert not set(names) & set(RETIRED)
    assert config.GEMINI_DEFAULT_MODEL == "gemini-3.8-flash"
    assert config.GEMINI_TWEET_DEFAULT_MODEL == "gemini-3.5-flash-lite"
    assert config.GEMINI_DEFAULT_MODEL in config.GEMINI_FALLBACK_MODELS


def test_client_has_no_hardcoded_gemini_model_name():
    import inspect
    import re

    assert not re.search(r"gemini-\d", inspect.getsource(client_mod))


def test_env_overrides_and_empty_env_falls_back_to_default(monkeypatch):
    monkeypatch.setenv("ESHAM_GEMINI_MODEL", "")
    monkeypatch.setenv("ESHAM_TWEET_MODEL", "ozel-tweet")
    monkeypatch.setenv("ESHAM_GEMINI_FALLBACK_MODELS", " a , b ,, ")
    s = config.Settings()
    assert s.gemini_model == config.GEMINI_DEFAULT_MODEL
    assert s.tweet_model == "ozel-tweet"
    assert s.gemini_fallback_models == ("a", "b")
    monkeypatch.delenv("ESHAM_GEMINI_FALLBACK_MODELS")
    assert config.Settings().gemini_fallback_models == config.GEMINI_FALLBACK_MODELS


# ── Yedek sırası ─────────────────────────────────────────────────────────────

def test_fallback_order_configured_model_first_then_config_list(monkeypatch):
    backend, fake = _backend(monkeypatch, "ana", {"ana": "", "yedek-a": RuntimeError("503 UNAVAILABLE")})
    assert backend.generate("soru") == "tamam"
    assert fake.calls == ["ana", "yedek-a", "yedek-b"]


def test_configured_model_is_not_tried_twice_when_also_in_fallbacks(monkeypatch):
    backend, fake = _backend(monkeypatch, "yedek-b", {"yedek-b": "", "yedek-a": ""})
    assert backend.generate("soru") is None
    assert fake.calls == ["yedek-b", "yedek-a"]


def test_first_success_stops_the_chain(monkeypatch):
    backend, fake = _backend(monkeypatch, "ana", {})
    assert backend.generate("soru") == "tamam"
    assert fake.calls == ["ana"]


# ── "Model yok": bir kez denenir, tek ERROR satırı ───────────────────────────

def test_not_found_model_is_tried_once_per_process_with_single_error(monkeypatch, caplog):
    backend, fake = _backend(monkeypatch, "ana", {"ana": RuntimeError(NOT_FOUND_RETIRED)})
    with caplog.at_level(logging.DEBUG):
        for _ in range(5):
            assert backend.generate("soru") == "tamam"
    assert fake.calls.count("ana") == 1
    assert fake.calls == ["ana", "yedek-a", "yedek-a", "yedek-a", "yedek-a", "yedek-a"]
    errors = _errors(caplog)
    assert len(errors) == 1
    assert "'ana'" in errors[0] and "artık yok" in errors[0] and "güncelle" in errors[0]


def test_not_found_memory_is_shared_across_client_instances(monkeypatch, caplog):
    first, fake1 = _backend(monkeypatch, "ana", {"ana": RuntimeError(NOT_FOUND_UNKNOWN)})
    with caplog.at_level(logging.DEBUG):
        first.generate("soru")
        second = _GeminiBackend("ana")
        fake2 = FakeModels({"ana": RuntimeError(NOT_FOUND_UNKNOWN)})
        second._client = SimpleNamespace(models=fake2)
        assert second.generate("soru") == "tamam"
    assert fake2.calls == ["yedek-a"]
    assert len(_errors(caplog)) == 1


def test_all_models_not_found_stops_requests_entirely(monkeypatch, caplog):
    """Olayın kendisi: bütün adlar emekli. İlk çağrı her adı bir kez dener, sonrakiler istek atmaz."""
    gone = {m: RuntimeError(NOT_FOUND_RETIRED) for m in ("ana", "yedek-a", "yedek-b")}
    backend, fake = _backend(monkeypatch, "ana", gone)
    with caplog.at_level(logging.DEBUG):
        for _ in range(69):
            assert backend.generate("soru") is None
    assert fake.calls == ["ana", "yedek-a", "yedek-b"]
    errors = _errors(caplog)
    assert len([e for e in errors if "artık yok" in e]) == 3  # model başına tek satır
    assert len([e for e in errors if "denenebilecek model kalmadı" in e]) == 1
    assert len(errors) == 4


def test_not_found_detected_from_error_code_attribute(monkeypatch):
    class ApiError(Exception):
        code = 404

    backend, fake = _backend(monkeypatch, "ana", {"ana": ApiError("yok")})
    backend.generate("soru")
    backend.generate("soru")
    assert fake.calls.count("ana") == 1


# ── 429 ve geçici hatalar: davranış aynı ─────────────────────────────────────

def test_rate_limit_is_retried_on_every_call_and_logs_warning_not_error(monkeypatch, caplog):
    backend, fake = _backend(monkeypatch, "ana", {"ana": RuntimeError(RATE_LIMIT)})
    with caplog.at_level(logging.DEBUG):
        for _ in range(3):
            assert backend.generate("soru") == "tamam"
    assert fake.calls == ["ana", "yedek-a"] * 3
    assert not _errors(caplog)
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert warnings == ["Gemini (ana) rate-limit (429); sonraki model veya fallback deneniyor."] * 3
    assert not client_mod._GEMINI_UNAVAILABLE_MODELS


def test_transient_error_is_retried_on_every_call(monkeypatch, caplog):
    backend, fake = _backend(monkeypatch, "ana", {"ana": RuntimeError("503 UNAVAILABLE. overloaded")})
    with caplog.at_level(logging.DEBUG):
        for _ in range(3):
            assert backend.generate("soru") == "tamam"
    assert fake.calls == ["ana", "yedek-a"] * 3
    assert not _errors(caplog)
    assert not client_mod._GEMINI_UNAVAILABLE_MODELS


def test_rate_limit_mentioning_404_text_is_still_rate_limit(monkeypatch):
    backend, fake = _backend(monkeypatch, "ana", {"ana": RuntimeError(RATE_LIMIT + " NOT_FOUND")})
    backend.generate("soru")
    backend.generate("soru")
    assert fake.calls.count("ana") == 2


# ── Yapılandırma: thinking_config / JSON ─────────────────────────────────────

def test_disable_thinking_sends_zero_budget_and_json_sets_mime_type(monkeypatch):
    backend, fake = _backend(monkeypatch, "ana", {})
    backend.generate("soru", disable_thinking=True)
    backend.generate("soru", as_json=True, max_output_tokens=2048, temperature=0.1)
    plain, as_json = fake.configs
    assert plain.thinking_config.thinking_budget == 0
    assert plain.max_output_tokens == 8192 and plain.temperature == 0.4
    assert plain.response_mime_type is None
    assert as_json.response_mime_type == "application/json"
    assert as_json.thinking_config is None
    assert as_json.max_output_tokens == 2048 and as_json.temperature == 0.1


def test_model_rejecting_thinking_config_is_retried_without_it_and_remembered(monkeypatch, caplog):
    def picky(cfg):
        return RuntimeError(THINKING_REJECTED) if cfg.thinking_config is not None else "tamam"

    backend, fake = _backend(monkeypatch, "ana", {"ana": picky})
    with caplog.at_level(logging.DEBUG):
        assert backend.generate("soru", disable_thinking=True) == "tamam"
        assert backend.generate("soru", disable_thinking=True) == "tamam"
    assert fake.calls == ["ana", "ana", "ana"]  # ilk çağrı: ret + yeniden; ikinci çağrı: doğrudan ayarsız
    assert [c.thinking_config is not None for c in fake.configs] == [True, False, False]
    assert not _errors(caplog)


# ── LlmClient üzerinden ──────────────────────────────────────────────────────

def _llm_with_fake_gemini(monkeypatch, behaviour: dict) -> tuple[LlmClient, FakeModels]:
    _settings(monkeypatch, gemini_api_key=None, deepseek_api_key=None, groq_api_key=None)
    llm = LlmClient("ana")
    fake = FakeModels(behaviour)
    llm._gemini._client = SimpleNamespace(models=fake)
    return llm, fake


def test_llm_client_generate_uses_gemini_chain(monkeypatch):
    llm, fake = _llm_with_fake_gemini(monkeypatch, {"ana": RuntimeError(NOT_FOUND_RETIRED)})
    assert llm.generate("soru", disable_thinking=True) == "tamam"
    assert llm.generate("soru") == "tamam"
    assert fake.calls == ["ana", "yedek-a", "yedek-a"]


def test_llm_client_generate_json_skips_not_found_model(monkeypatch, caplog):
    llm, fake = _llm_with_fake_gemini(
        monkeypatch, {"ana": RuntimeError(NOT_FOUND_RETIRED), "yedek-a": '{"a": 1}'}
    )
    with caplog.at_level(logging.DEBUG):
        assert llm.generate_json("soru") == {"a": 1}
        assert llm.generate_json("soru") == {"a": 1}
    assert fake.calls == ["ana", "yedek-a", "yedek-a"]
    assert fake.configs[1].response_mime_type == "application/json"
    assert fake.configs[1].temperature == 0.1
    assert len(_errors(caplog)) == 1
