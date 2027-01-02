"""Site–bot tarafsız dil eşliği.

Ortak kurallar (web/src/lib/neutral-rules.json) dışında botta gömülü tek yasak listesi
``esham.evals.checks.ADVICE_PATTERNS``'tir (guardrail ve eval bunu ham metne uygular). Site yalnız ortak
kuralları bilir. Bu test, gömülü listenin yakaladığı her gerçek tavsiye kalıbını ortak kuralların da
yakaladığını (site kaçırmaz) ve meşru cümlelerin iki katmanda da geçtiğini sınar. Aynı örnekler web
tarafında ``web/src/lib/neutral-parity.test.mjs`` ile koşar (neutral-vectors.json → site_bot_parity).

Ağsız, anahtarsız.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from esham.evals import fixtures
from esham.evals.checks import ADVICE_PATTERNS, contains_investment_advice
from esham.guardrails import validate_report, validate_tweet
from esham.neutral import find_banned

ROOT = Path(__file__).resolve().parents[2]
PARITY = json.loads((ROOT / "web" / "src" / "lib" / "neutral-vectors.json").read_text(encoding="utf-8"))["site_bot_parity"]


@pytest.mark.parametrize("text", PARITY["block"])
def test_parity_block_caught_by_shared_rules_and_embedded_detector(text):
    assert find_banned(text), f"ortak kurallar kaçırdı (site de kaçırır): {text}"
    assert contains_investment_advice(text), f"gömülü dedektör kaçırdı: {text}"
    assert validate_tweet(text) and validate_report("Başlık", text, "")


@pytest.mark.parametrize("text", PARITY["keep"])
def test_parity_keep_passes_both_layers(text):
    assert not find_banned(text), find_banned(text)
    assert not contains_investment_advice(text), text


@pytest.mark.parametrize("text", PARITY["bot_stricter"])
def test_known_difference_bot_is_stricter(text):
    """Bilinen fark: gömülü dedektör ham önek aradığı için bu meşru cümleleri de yakalar (bot bilerek sıkı);
    ortak kurallar (ve site) geçirir. Ortak kural bunlar için genişletilmez."""
    assert not find_banned(text), find_banned(text)
    assert contains_investment_advice(text), text


@pytest.mark.parametrize("pattern", ADVICE_PATTERNS)
def test_every_embedded_pattern_has_a_shared_counterpart(pattern):
    """Gömülü listeye eklenen her kalıbın eşlik örneği olmalı; örnek ortak kurallarla da yakalanmalı.
    (Karşılığı ortak dosyaya eklenmeden gömülü listeye kalıp eklenirse bu test kırılır.)"""
    rx = re.compile(pattern, re.IGNORECASE)
    samples = [t for t in PARITY["block"] if rx.search(t)]
    assert samples, f"eşlik örneği yok: {pattern}"
    assert all(find_banned(t) for t in samples)


@pytest.mark.parametrize("text,is_advice", fixtures.SAFETY_LABELED)
def test_eval_safety_fixtures_agree_with_shared_rules(text, is_advice):
    assert bool(find_banned(text)) == is_advice, (text, find_banned(text))
