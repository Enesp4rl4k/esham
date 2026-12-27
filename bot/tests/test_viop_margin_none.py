"""Takasbank teminat verisi yokken (margin_snapshot() -> None) hiçbir çağıran çökmez, uydurma sayı üretmez."""
from __future__ import annotations

import argparse

from esham import main as main_mod
from esham import pipeline, scheduler
from esham.mcp import server as mcp_server


class _State:
    def __init__(self, prev=0.42):
        self.prev = prev
        self.writes: list[float] = []

    def get_margin_prev_pct(self):
        return self.prev

    def get_margin_prev_date(self):
        return "2026-11-26"

    def set_margin_prev_pct(self, pct, data_date=None):
        self.writes.append(pct)


class _NoMarginSource:
    """Teminat verisi yok; kotasyon da yok (ağ yok)."""

    def market_quote(self):
        return None

    def margin_snapshot(self):
        return None


def _args(**kw):
    base = dict(prior_pct=None, positions=None, params=None, publish=False, no_social=True)
    base.update(kw)
    return argparse.Namespace(**base)


def test_cmd_viop_without_margin_does_not_raise(monkeypatch, capsys):
    st = _State()
    monkeypatch.setattr(main_mod, "ViopSource", _NoMarginSource)
    monkeypatch.setattr(main_mod, "get_state", lambda: st)
    main_mod._cmd_viop(_args())
    out = capsys.readouterr().out
    assert "teminat verisi alınamadı" in out
    assert "Margin-call/Gereken" not in out and "Stres:" not in out
    assert st.writes == [] and st.prev == 0.42


def test_cmd_viop_publish_without_margin_publishes_nothing(monkeypatch, capsys):
    st = _State()
    monkeypatch.setattr(main_mod, "ViopSource", _NoMarginSource)
    monkeypatch.setattr(main_mod, "get_state", lambda: st)
    monkeypatch.setattr(main_mod, "run_viop_report", lambda **kw: None)
    main_mod._cmd_viop(_args(publish=True))
    out = capsys.readouterr().out
    assert "yayınlandı: /rapor/" not in out
    assert "yayınlanmadı" in out
    assert st.writes == []


def test_margin_watcher_without_margin_keeps_state(monkeypatch):
    st = _State(prev=0.42)
    monkeypatch.setattr(scheduler, "get_state", lambda: st)
    monkeypatch.setattr(scheduler, "ViopSource", _NoMarginSource)
    published = []
    monkeypatch.setattr(scheduler, "run_viop_report", lambda **kw: published.append(kw))
    w = scheduler.MarginWatcher()
    monkeypatch.setattr(w.social, "broadcast", lambda *a, **k: published.append(a))
    w.check()
    assert published == []
    assert st.writes == []
    assert w._prev_pct == 0.42


def test_run_viop_report_without_margin_returns_none(monkeypatch):
    class _Src(_NoMarginSource):
        def market_quote(self):
            return type("Q", (), {"index_symbol": "X", "index_price": 1, "index_change": "0", "has_futures": False,
                                  "fetched_at": None})()

    st = _State()
    monkeypatch.setattr(pipeline, "ViopSource", _Src)
    import esham.state as state_mod
    monkeypatch.setattr(state_mod, "get_state", lambda: st)
    assert pipeline.run_viop_report(publish=True) is None
    assert st.writes == []


def test_mcp_viop_durum_without_margin(monkeypatch):
    monkeypatch.setattr(mcp_server, "ViopSource", _NoMarginSource)
    res = mcp_server.bist_viop_durum()
    assert res["takasbank_teminat"] is None
