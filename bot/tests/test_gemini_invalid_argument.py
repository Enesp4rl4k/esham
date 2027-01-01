"""Gemini 400 INVALID_ARGUMENT davranışı — ağsız, sahte istemciyle.

Arka plan: 1 Ocak 2027 21:28Z zamanlanmış koşusunda ucuz modele (Flash-Lite) giden 63 isteğin 63'ü
400 INVALID_ARGUMENT döndü; her seferinde büyük modellere düşüldü ve onların günlük kotası boşa yandı.
"""
from __future__ import annotations

import dataclasses
import logging
from types import SimpleNamespace

import pytest

from esham.ai import client as client_mod
from esham.ai.client import LlmClient, _GeminiBackend, _gemini_rejects_zero_thinking_budget

LITE = "gemini-3.5-flash-lite"
BIG = "gemini-3.8-flash"
INVALID = (
    "400 INVALID_ARGUMENT. {'error': {'code': 400, 'message': 'Request contains an invalid argument.', "
    "'status': 'INVALID_ARGUMENT'}}"
)
BAD_KEY = (
    "400 INVALID_ARGUMENT. {'error': {'code': 400, 'message': 'API key not valid. Please pass a valid "
    "API key.', 'status': 'INVALID_ARGUMENT'}}"
)


class FakeModels:
    def __init__(self, behaviour: dict):
        self.behaviour = behaviour
        self.calls: list[str] = []
        self.configs: list = []

    def generate_content(self, *, model, contents, config):
        self.calls.append(model)
        self.configs.append(config)
        result = self.behaviour.get(model, "tamam")
        if callable(result):
            result = result(config, contents)
        if isinstance(result, Exception):
            raise result
        return SimpleNamespace(text=result)


@pytest.fixture(autouse=True)
def _clean_process_state(monkeypatch):
    for name in ("_GEMINI_UNAVAILABLE_MODELS", "_GEMINI_NO_THINKING_CONFIG", "_GEMINI_BARE_CONFIG_ONLY",
                 "_GEMINI_DAILY_EXHAUSTED", "_AUTH_FAILED"):
        monkeypatch.setattr(client_mod, name, set())
    monkeypatch.setattr(client_mod, "_GEMINI_BARE_400_PROMPTS", {})
    monkeypatch.setattr(client_mod, "_gemini_exhausted_logged", False)
    monkeypatch.setattr(client_mod, "_gemini_pace", lambda: None)


def _backend(monkeypatch, model: str, behaviour: dict, fallbacks=("yedek-a",)):
    new = dataclasses.replace(client_mod.settings, gemini_api_key=None, gemini_fallback_models=fallbacks)
    monkeypatch.setattr(client_mod, "settings", new)
    backend = _GeminiBackend(model)
    fake = FakeModels(behaviour)
    backend._client = SimpleNamespace(models=fake)
    return backend, fake


def _records(caplog, level) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelno == level]


def _rejects_config(cfg, _prompt):
    return RuntimeError(INVALID) if cfg is not None else "yalın tamam"


# ── Düzeltme A: Flash-Lite'a thinking_budget=0 gitmez ────────────────────────

@pytest.mark.parametrize("model, expected", [
    ("gemini-3.5-flash-lite", True),
    ("gemini-3.1-flash-lite", True),
    ("gemini-4-flash-lite", True),
    ("gemini-2.5-flash-lite", False),
    ("gemini-3.8-flash", False),
    ("gemini-3.6-flash", False),
    ("ana", False),
    ("", False),
])
def test_which_models_get_no_zero_thinking_budget(model, expected):
    assert _gemini_rejects_zero_thinking_budget(model) is expected


def test_lite_model_gets_no_thinking_config_but_keeps_the_rest(monkeypatch):
    backend, fake = _backend(monkeypatch, LITE, {})
    assert backend.generate("soru", disable_thinking=True) == "tamam"
    (cfg,) = fake.configs
    assert fake.calls == [LITE]
    assert cfg.thinking_config is None
    assert cfg.max_output_tokens == 8192 and cfg.temperature == 0.4


def test_big_model_still_gets_zero_thinking_budget(monkeypatch):
    backend, fake = _backend(monkeypatch, BIG, {})
    assert backend.generate("soru", disable_thinking=True) == "tamam"
    assert backend.generate("soru") == "tamam"
    with_thinking, without = fake.configs
    assert fake.calls == [BIG, BIG]
    assert with_thinking.thinking_config.thinking_budget == 0
    assert with_thinking.max_output_tokens == 8192 and with_thinking.temperature == 0.4
    assert without.thinking_config is None


# ── Düzeltme B: 400 → yalın yeniden deneme ───────────────────────────────────

def test_400_is_retried_bare_and_model_stays_bare(monkeypatch, caplog):
    backend, fake = _backend(monkeypatch, LITE, {LITE: _rejects_config})
    with caplog.at_level(logging.DEBUG):
        assert backend.generate("soru 1", disable_thinking=True) == "yalın tamam"
        assert backend.generate("soru 2", disable_thinking=True) == "yalın tamam"
        assert backend.generate("soru 3", as_json=True) == "yalın tamam"
    # ilk çağrı: ret + yalın; sonrakiler doğrudan yalın; yedek modele hiç düşülmez
    assert fake.calls == [LITE] * 4
    assert [c is None for c in fake.configs] == [False, True, True, True]
    assert not _records(caplog, logging.ERROR)
    warnings = _records(caplog, logging.WARNING)
    assert len(warnings) == 1 and "yalın" in warnings[0]
    assert not client_mod._GEMINI_UNAVAILABLE_MODELS


def test_400_twice_on_different_prompts_marks_model_unavailable(monkeypatch, caplog):
    backend, fake = _backend(monkeypatch, LITE, {LITE: RuntimeError(INVALID)})
    with caplog.at_level(logging.DEBUG):
        for i in range(5):
            assert backend.generate(f"soru {i}", disable_thinking=True) == "tamam"
    # 1. istek: olağan + yalın; 2. istek: olağan + yalın → işaretlenir; sonra hiç denenmez
    assert fake.calls.count(LITE) == 4
    assert fake.calls == [LITE, LITE, "yedek-a", LITE, LITE, "yedek-a", "yedek-a", "yedek-a", "yedek-a"]
    assert LITE in client_mod._GEMINI_UNAVAILABLE_MODELS
    errors = _records(caplog, logging.ERROR)
    assert len(errors) == 1 and LITE in errors[0] and "INVALID_ARGUMENT" in errors[0]
    assert LITE not in backend.models_to_try()


def test_same_bad_prompt_repeated_does_not_mark_model(monkeypatch, caplog):
    backend, fake = _backend(monkeypatch, "ana", {"ana": RuntimeError(INVALID)})
    with caplog.at_level(logging.DEBUG):
        for _ in range(3):
            assert backend.generate("bozuk istem") == "tamam"
    assert not client_mod._GEMINI_UNAVAILABLE_MODELS
    assert not _records(caplog, logging.ERROR)
    assert fake.calls.count("ana") == 6


def test_single_content_400_is_forgotten_after_a_success(monkeypatch, caplog):
    def only_bad_prompts_fail(_cfg, prompt):
        return RuntimeError(INVALID) if prompt.startswith("bozuk") else "tamam"

    backend, fake = _backend(monkeypatch, "ana", {"ana": only_bad_prompts_fail})
    with caplog.at_level(logging.DEBUG):
        assert backend.generate("bozuk 1") == "tamam"      # ana: olağan 400 + yalın 400 → yedek
        assert backend.generate("iyi") == "tamam"          # ana başarılı → sayaç sıfırlanır
        assert backend.generate("bozuk 2") == "tamam"      # yine tek vuruş
        assert backend.generate("iyi 2") == "tamam"
    assert not client_mod._GEMINI_UNAVAILABLE_MODELS
    assert not client_mod._GEMINI_BARE_CONFIG_ONLY
    assert not _records(caplog, logging.ERROR)
    assert fake.calls == ["ana", "ana", "yedek-a", "ana", "ana", "ana", "yedek-a", "ana"]


def test_bare_only_model_that_starts_failing_is_marked(monkeypatch, caplog):
    state = {"ok": True}

    def flaky(cfg, _prompt):
        if cfg is not None or not state["ok"]:
            return RuntimeError(INVALID)
        return "yalın tamam"

    backend, fake = _backend(monkeypatch, LITE, {LITE: flaky})
    assert backend.generate("soru 1") == "yalın tamam"
    state["ok"] = False
    with caplog.at_level(logging.DEBUG):
        assert backend.generate("soru 2") == "tamam"
        assert backend.generate("soru 3") == "tamam"
        assert backend.generate("soru 4") == "tamam"
    assert fake.calls == [LITE, LITE, LITE, "yedek-a", LITE, "yedek-a", "yedek-a"]
    assert len(_records(caplog, logging.ERROR)) == 1


def test_invalid_api_key_400_is_auth_failure_not_bare_retry(monkeypatch, caplog):
    backend, fake = _backend(monkeypatch, LITE, {LITE: RuntimeError(BAD_KEY)})
    with caplog.at_level(logging.DEBUG):
        assert backend.generate("soru") is None
        assert backend.generate("soru 2") is None
    assert fake.calls == [LITE]
    assert "Gemini" in client_mod._AUTH_FAILED
    assert not client_mod._GEMINI_UNAVAILABLE_MODELS


def test_non_400_errors_are_not_retried_bare(monkeypatch):
    backend, fake = _backend(monkeypatch, "ana", {"ana": RuntimeError("503 UNAVAILABLE. overloaded")})
    assert backend.generate("soru") == "tamam"
    assert fake.calls == ["ana", "yedek-a"]
    assert all(c is not None for c in fake.configs)


# ── LlmClient üzerinden: süzgeç görevi (canlıdaki yol) ───────────────────────

def test_filter_task_on_lite_no_longer_burns_big_model_requests(monkeypatch):
    new = dataclasses.replace(
        client_mod.settings, gemini_api_key=None, deepseek_api_key=None, groq_api_key=None,
        gemini_filter_model=LITE, gemini_fallback_models=(BIG, "gemini-3.6-flash", LITE),
        llm_order=("gemini",),
    )
    monkeypatch.setattr(client_mod, "settings", new)
    llm = LlmClient(BIG)

    def lite_like_live(cfg, _prompt):  # canlıdaki varsayım: thinking_config giderse 400
        return RuntimeError(INVALID) if cfg is not None and cfg.thinking_config is not None else "EVET"

    fake = FakeModels({LITE: lite_like_live})
    llm._gemini._client = SimpleNamespace(models=fake)
    for i in range(10):
        assert llm.generate(f"haber {i}", disable_thinking=True, task_type="filter") == "EVET"
    assert fake.calls == [LITE] * 10
