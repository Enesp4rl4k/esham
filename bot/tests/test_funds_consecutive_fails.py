"""Fon ayrıntı döngüsü: TEFAS üst üste yanıt vermezse döngü durur, süre bütçesi zaman aşımlarına harcanmaz (ağsız)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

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


# ------------------------------------------------------------------ susan TEFAS, fonun hatası değildir
SERIES = [(f"2026-12-{d:02d}", 1.0 + d / 100) for d in range(1, 17)]


def _stamped(tmp_path):
    import json

    rows = json.loads((tmp_path / "universe-funds.json").read_text(encoding="utf-8"))["funds"]
    return sorted(r["code"] for r in rows if r.get("last_fail"))


def test_outage_after_answers_does_not_back_off_the_funds_next_in_line(monkeypatch, tmp_path):
    """TEFAS önce yanıt verip sonra susarsa sıradaki (en yaşlı) fonlar geri çekilmeye alınmaz: sonraki koşu onlardan başlar.

    24 Aralık 2026: 81 fondan sonra TEFAS sustu, sıradaki 5 fon (169 sa) iki gün bekletildi, hafta sonuyla 244 saate çıktı."""
    monkeypatch.setattr(T, "fetch_fund_info", lambda c, code: None)
    calls = []

    def dies_after_four(client, code):
        calls.append(code)
        if len(calls) > 4:
            raise T.TefasError("zaman aşımı")
        return SERIES

    assert _run(monkeypatch, tmp_path, dies_after_four) == 10
    r = pf.last_report
    assert r.refreshed == ["A0", "A1", "A2", "A3"] and r.failed == ["A4", "A5", "A6"] and r.blocked
    assert _stamped(tmp_path) == []
    monkeypatch.setattr(T, "fetch_prices", lambda c, code: SERIES)
    pf.run_funds(limit=3, client=object(), data_dir=tmp_path, now=NOW + timedelta(days=1), top_n=10)
    assert pf.last_report.cooling == [] and pf.last_report.refreshed == ["A4", "A5", "A6"]


def test_fund_that_fails_while_tefas_keeps_answering_still_backs_off(monkeypatch, tmp_path):
    """Hata fonun kendisindeyse (ondan sonra başka fon yanıt aldıysa) ya da hiçbir fon yanıt almadıysa geri çekilme kalır."""
    monkeypatch.setattr(T, "fetch_fund_info", lambda c, code: None)

    def only_a1_fails(client, code):
        if code == "A1":
            raise T.TefasError("zaman aşımı")
        return SERIES

    assert _run(monkeypatch, tmp_path, only_a1_fails) == 10
    assert _stamped(tmp_path) == ["A1"] and len(pf.last_report.refreshed) == 9

    def timeout_then_empty_series(client, code):  # A1 zaman aşımı, A2 boş seri (TEFAS yanıt verdi), sonrası zaman aşımı
        if code == "A0":
            return SERIES
        if code == "A2":
            return []
        raise T.TefasError("zaman aşımı")

    other = tmp_path / "b"
    assert _run(monkeypatch, other, timeout_then_empty_series) == 10
    assert pf.last_report.failed == ["A1", "A2", "A3", "A4"]  # kesici: A1, A3, A4 (boş seri sayacı sıfırlamaz)
    assert _stamped(other) == ["A1", "A2"]  # A3, A4: TEFAS'ın son yanıtından sonra → geri çekilme yok

    def never_answers(client, code):
        raise T.TefasError("zaman aşımı")

    third = tmp_path / "c"
    assert _run(monkeypatch, third, never_answers) == 10
    assert _stamped(third) == ["A0", "A1", "A2"]  # ayırt edilemez: hep alınamayan fonlar sırayı kilitlemesin
