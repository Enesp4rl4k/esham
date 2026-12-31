"""BIST günlük değişim tabanı: teşhis logu ve botun kendi kapanış bülteniyle sağlama (ağ yok).

23.12.2026 olayı: gerçek önceki kapanış 22.12 = 10.929,59 (+%0,18); yayınlanan -%1,34 (21.12 = 11.098,00'e göre).
Yahoo'nun o an ne döndürdüğü bilinmiyor; üç olası biçimin her biri ayrı testtir.
"""
from __future__ import annotations

import json
import logging
from datetime import date, datetime

import pytest

from esham.formatting import TR_TZ
from esham.sources import bist as bist_mod
from esham.sources import bist_quant
from esham.sources.bist import BistSource
from esham.sources.own_close import last_published_close

T = lambda *a: datetime(*a, tzinfo=TR_TZ)  # noqa: E731
D21, D22, D23 = (2026, 12, 21), (2026, 12, 22), (2026, 12, 23)
REAL, WRONG = 0.18, -1.34


def _payload(bars, price=10949.43, last_trade=(2026, 12, 23, 18, 10), symbol="XU100.IS") -> dict:
    return {"chart": {"result": [{
        "meta": {"symbol": symbol, "regularMarketPrice": price, "gmtoffset": 10800,
                 "regularMarketTime": int(T(*last_trade).timestamp())},
        "timestamp": [int(T(*day, 10, 0).timestamp()) for day, _c in bars],
        "indicators": {"quote": [{"close": [c for _d, c in bars], "open": [c for _d, c in bars],
                                  "high": [c for _d, c in bars], "low": [c for _d, c in bars]}]},
    }]}}


S1 = [(D21, 11098.00), (D22, 10929.59), (D23, None)]   # 1: bugünün barı var, kapanışı boş
S2 = [(D21, 11098.00), (D22, None), (D23, 10949.43)]   # 2: dünün barı zaman damgalı ama boş
S3 = [(D21, 11098.00), (D23, 10949.43)]                # 3: dünün barı seride hiç yok


def _own(monkeypatch, day=date(2026, 12, 22), close=10929.59):
    monkeypatch.setattr(bist_mod, "last_published_close", lambda index, before: (day, close) if day < before else None)


def _pct(bars, **kw):
    return BistSource()._parse_yahoo(_payload(bars, **kw)).change_pct


def test_scenario_1_null_close_on_todays_bar_is_right_without_help(caplog, capsys):
    with caplog.at_level(logging.INFO):
        assert _pct(S1) == pytest.approx(REAL, abs=0.005)
    assert "::warning" not in capsys.readouterr().out
    (line,) = [r.getMessage() for r in caplog.records if "taban teşhisi" in r.getMessage()]
    assert "son işlem 23.12.2026 18:10" in line and "21.12=11098.00, 22.12=10929.59, 23.12=null" in line
    assert "Yahoo tabanı 22.12.2026=10929.59" in line and "kullanılan: 22.12.2026=10929.59 (Yahoo)" in line


def test_scenario_2_null_previous_bar_without_a_bulletin_stays_unknown_and_warns(caplog, capsys):
    assert _pct(S2) is None
    out = capsys.readouterr().out
    assert "::warning title=BIST değişim tabanı (XU100)::önceki seans kapanışı bilinmiyor" in out
    assert "22.12=null" in out and "bilinmiyor" in caplog.text


def test_scenario_2_null_previous_bar_is_rescued_by_the_published_close(monkeypatch, capsys):
    _own(monkeypatch)
    assert _pct(S2) == pytest.approx(REAL, abs=0.005)
    assert "Yahoo serisinde 22.12.2026 seansının kapanışı yok ya da boş" in capsys.readouterr().out


def test_scenario_3_missing_previous_bar_without_a_bulletin_is_at_least_visible(capsys):
    """İkinci kaynak yoksa tatilden ayırt edilemez: Yahoo tabanı kalır ama uyarı yazılır."""
    assert _pct(S3) == pytest.approx(WRONG, abs=0.005)
    out = capsys.readouterr().out
    assert "taban günü 21.12.2026, bir önceki hafta içi günü (22.12.2026) değil" in out


def test_scenario_3_missing_previous_bar_uses_the_published_close(monkeypatch, caplog, capsys):
    _own(monkeypatch)
    with caplog.at_level(logging.INFO):
        s = BistSource()._parse_yahoo(_payload(S3))
    assert s.change_pct == pytest.approx(REAL, abs=0.005) and s.change == "+%0,18"
    out = capsys.readouterr().out
    assert "taban yayınlanan kapanış bülteninden alındı" in out and "Yahoo tabanı: 21.12.2026=11098.00" in out
    assert "kullanılan: 22.12.2026=10929.59 (yayınlanan kapanış bülteni)" in caplog.text


def test_real_holiday_keeps_the_yahoo_base(monkeypatch, capsys):
    """Bülten Yahoo tabanından yeni değilse araya giren gün gerçekten tatildir (ya da bülten yok): Yahoo geçerli."""
    _own(monkeypatch, day=date(2026, 12, 21), close=11098.00)
    assert _pct(S3) == pytest.approx(WRONG, abs=0.005)
    assert "değil: tatil ya da seride eksik seans" in capsys.readouterr().out  # yine de görünür


def test_monday_after_a_weekend_is_not_a_warning(capsys):
    bars = [((2026, 12, 24), 100.0), ((2026, 12, 25), 200.0), ((2026, 12, 28), 202.0)]
    assert _pct(bars, price=202.0, last_trade=(2026, 12, 28, 18, 10)) == pytest.approx(1.0)
    assert "::warning" not in capsys.readouterr().out


@pytest.mark.parametrize("published,warns", [(10929.59 * 1.0004, False), (10929.59 * 1.001, True)])
def test_same_day_disagreement_keeps_the_yahoo_close_and_only_warns(monkeypatch, capsys, published, warns):
    """Yahoo'nun kapanmış barı resmî kapanıştır; bülten müzayede öncesi fiyat taşıyabilir (29.12: 11.461,89 ↔ 11.475,90)."""
    _own(monkeypatch, close=published)
    assert _pct(S1) == pytest.approx(REAL, abs=0.005)
    out = capsys.readouterr().out
    assert ("iki kaynakta ayrışıyor" in out and "Yahoo kapanışı kullanıldı" in out) is warns


def test_real_29_december_bulletin_does_not_override_the_official_close(monkeypatch):
    _own(monkeypatch, day=date(2026, 12, 29), close=11461.89)
    bars = [((2026, 12, 28), 11043.34), ((2026, 12, 29), 11475.90), ((2026, 12, 30), 11516.90)]
    pct = _pct(bars, price=11516.90, last_trade=(2026, 12, 30, 18, 10))
    assert pct == pytest.approx((11516.90 - 11475.90) / 11475.90 * 100)


def test_older_bulletin_is_not_a_base_when_a_session_may_lie_between(monkeypatch, capsys):
    """Bülten 21.12, Yahoo tabanı 18.12, son işlem 23.12: 22.12 seansının bülteni çıkmamış olabilir → Yahoo + uyarı."""
    _own(monkeypatch, day=date(2026, 12, 21), close=11098.00)
    bars = [((2026, 12, 18), 11000.00), (D23, 10949.43)]
    assert _pct(bars) == pytest.approx((10949.43 - 11000.00) / 11000.00 * 100)
    out = capsys.readouterr().out
    assert "bülten taban alınmadı" in out and "taban günü 18.12.2026" in out


def test_older_bulletin_and_no_yahoo_base_stays_unknown(monkeypatch, capsys):
    _own(monkeypatch, day=date(2026, 12, 21), close=11098.00)
    assert _pct([(D22, None), (D23, 10949.43)]) is None
    out = capsys.readouterr().out
    assert "bülten taban alınmadı" in out and "önceki seans kapanışı bilinmiyor" in out


def test_other_symbols_log_but_do_not_annotate_the_workflow(caplog, capsys):
    assert BistSource(symbol="XGIDA.IS")._parse_yahoo(_payload(S2, symbol="XGIDA.IS")).change_pct is None
    assert "::warning" not in capsys.readouterr().out and "BIST tabanı XGIDA" in caplog.text


def test_unreadable_second_source_does_not_stop_the_quote(monkeypatch):
    monkeypatch.setattr(bist_mod, "last_published_close", lambda *a: (_ for _ in ()).throw(OSError("disk")))
    assert _pct(S1) == pytest.approx(REAL, abs=0.005)


# ---------------------------------------------------------------- yayınlanan bültenin okunması
def _bulletin(directory, day: date, value: str, index="XU100"):
    directory.mkdir(exist_ok=True)
    name = f"{day:%Y-%m-%d}-kapanis-bulteni-{day:%d-%m-%Y}-bist-{index.lower()}-0-10.json"
    summary = f"BIST {index} endeksi {day:%d.%m.%Y} seansını {value} puandan kapattı; önceki kapanışa göre değişim +%0,10."
    (directory / name).write_text(json.dumps({"summary": summary}, ensure_ascii=False), encoding="utf-8")


def test_published_close_reader(tmp_path):
    reports = tmp_path / "reports"
    assert last_published_close("XU100", date(2026, 12, 23), reports) is None  # klasör yok
    _bulletin(reports, date(2026, 12, 21), "11.098,00")
    _bulletin(reports, date(2026, 12, 22), "10.929,59")
    _bulletin(reports, date(2026, 12, 23), "10.949,43")
    (reports / "2026-11-27-kapanis-bulteni-bist-2-18.json").write_text("{}", encoding="utf-8")  # eski, tarihsiz ad
    (reports / "2026-12-22-kapanis-bulteni-22-12-2026-bozuk.json").write_text("{", encoding="utf-8")
    assert last_published_close("XU100", date(2026, 12, 23), reports) == (date(2026, 12, 22), 10929.59)
    assert last_published_close("XU100", date(2026, 12, 24), reports) == (date(2026, 12, 23), 10949.43)
    assert last_published_close("XU030", date(2026, 12, 23), reports) is None      # başka endeksin tabanı olmaz
    assert last_published_close("XU100", date(2027, 1, 20), reports) is None       # çok eski bülten taban olmaz


def test_market_summary_reads_the_published_close_from_the_content_dir(monkeypatch, tmp_path):
    from dataclasses import replace

    from esham.sources import own_close

    _bulletin(tmp_path / "reports", date(2026, 12, 22), "10.929,59")
    monkeypatch.setattr(own_close, "settings", replace(own_close.settings, content_dir=tmp_path / "reports"))
    monkeypatch.setattr(bist_mod, "last_published_close", own_close.last_published_close)
    monkeypatch.setattr(BistSource, "_yahoo_chart", lambda self, *a, **k: _payload(S3))
    s = BistSource().market_summary()
    assert s.change == "+%0,18" and s.as_of == T(2026, 12, 23, 18, 10)


# ---------------------------------------------------------------- MCP teknik seviyeler (bist_quant.get_key_levels)
def _key_levels(monkeypatch, bars, price):
    filler = [((2026, 11, d), 100.0) for d in range(2, 28) if date(2026, 11, d).weekday() < 5]
    payload = _payload(filler + bars, price=price, symbol="THYAO.IS")
    resp = type("R", (), {"raise_for_status": lambda self: None, "json": lambda self: payload})()
    monkeypatch.setattr(bist_quant, "retry_get", lambda *a, **k: resp)
    return bist_quant.BistQuantAnalyzer().get_key_levels("THYAO")


def test_key_levels_daily_change_is_not_yesterdays_when_todays_bar_is_missing(monkeypatch):
    """Seride 23.12 barı yokken closes[-1]/closes[-2] 22.12'nin değişimini (-%10) "günlük" diye veriyordu."""
    res = _key_levels(monkeypatch, [(D21, 100.0), (D22, 90.0)], price=99.0)
    assert res.last_price == 99.0 and res.change_pct == 10.0


def test_key_levels_unknown_base_is_none_not_zero(monkeypatch):
    res = _key_levels(monkeypatch, [(D21, 100.0), (D22, None), (D23, 99.0)], price=99.0)
    assert res.change_pct is None and res.to_dict()["gunluk_degisim_yuzde"] is None
    assert "Seans Değişimi: bilinmiyor" in res.format_table()
