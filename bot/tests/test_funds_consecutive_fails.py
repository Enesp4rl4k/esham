"""Fon ayrıntı döngüsü: TEFAS üst üste yanıt vermezse döngü durur, süre bütçesi zaman aşımlarına harcanmaz (ağsız)."""
from __future__ import annotations

from datetime import datetime, timezone

from esham.jobs import publish_funds as pf
from esham.sources import tefas as T

NOW = datetime(2026, 12, 17, tzinfo=timezone.utc)
ROWS = [{"code": f"A{i}", "name": "x", "category": "c", "risk": 3, "returns": {"1y": 1.0}, "tefas_open": True} for i in range(10)]
SIZES = {r["code"]: {"aum": 1000.0 - i, "units": 1.0} for i, r in enumerate(ROWS)}
PRICES = [{"date": f"2026-12-{d:02d}", "price": 1.0 + d / 100} for d in range(1, 17)]


def _run(monkeypatch, tmp_path, fetch_prices):
    monkeypatch.setattr(T, "fetch_return_table", lambda c, t: ROWS if t == "YAT" else [])
    monkeypatch.setattr(T, "fetch_sizes", lambda c, t: SIZES)
    monkeypatch.setattr(T, "fetch_fees", lambda c, t: {})
    monkeypatch.setattr(T, "fetch_benchmarks", lambda c, code: {"cpi": 1.0})
    monkeypatch.setattr(T, "fetch_prices", fetch_prices)
    monkeypatch.setattr(pf.fund_series, "refresh_series", lambda *a, **k: {"funds": 0, "with_flow": 0, "requests": 0})
    return pf.run_funds(limit=10, client=object(), data_dir=tmp_path, now=NOW, top_n=10)


def test_consecutive_failures_stop_loop(monkeypatch, tmp_path, capsys):
    """Üst üste 3 fon yanıt vermezse döngü durur (2026-12-15: 5 x ~193 sn = tüm bütçe)."""
    calls = []

    def fake_prices(client, code):
        calls.append(code)
        raise T.TefasError("zaman aşımı")

    assert _run(monkeypatch, tmp_path, fake_prices) == 10  # liste satırları yine yazıldı
    assert len(calls) == pf.MAX_CONSECUTIVE_FAILS
    r = pf.last_report
    assert r.blocked and "üst üste" in r.blocked
    assert len(r.failed) == pf.MAX_CONSECUTIVE_FAILS and len(r.skipped) == 10 - pf.MAX_CONSECUTIVE_FAILS
    # yapılamayan fonlar Actions özetinde uyarı olarak görünür (sessiz kalmaz)
    assert "::warning title=Fon ayrıntı yenilemesi eksik kaldı::" in capsys.readouterr().out


def test_scattered_failures_do_not_stop_loop(monkeypatch, tmp_path):
    """Ardışık olmayan hatalar döngüyü durdurmaz: her hatadan sonra gelen fon denenir."""
    calls = []

    def fake_prices(client, code):
        calls.append(code)
        raise T.TefasError("zaman aşımı")

    monkeypatch.setattr(pf, "MAX_CONSECUTIVE_FAILS", 99)
    assert _run(monkeypatch, tmp_path, fake_prices) == 10
    assert len(calls) == 10 and pf.last_report.blocked is None
