"""Yakalama: planlı saati geçmiş kapanış/makro/fon işi, başlayan ilk koşuda bir kez yapılır (ağsız, sabit saat)."""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from esham import catchup, main, pipeline
from esham.jobs import publish_funds, publish_macro

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"
U = lambda *a: datetime(*a, tzinfo=timezone.utc)  # noqa: E731


@pytest.mark.parametrize("now,due", [
    (U(2026, 12, 28, 15, 14), False),  # Pazartesi kapanışı henüz planlı değil; Cuma'nınki için geç
    (U(2026, 12, 28, 15, 55), True),   # 28 Aralık: planlı saatten sonraki ilk koşu
    (U(2026, 12, 28, 21, 40), True),   # 00:40 TSİ, ertesi takvim günü
    (U(2026, 12, 29, 6, 29), True),
    (U(2026, 12, 29, 6, 30), False),   # 09:30 TSİ: yeni seans
    (U(2026, 12, 26, 1, 0), True),     # Cuma kapanışı, Cumartesi
    (U(2026, 12, 27, 1, 0), False),    # Pazar
])
def test_closing_due_window(tmp_path, now, due):
    assert catchup.closing_due(now, tmp_path) is due


def test_closing_not_due_once_that_trade_day_is_published(tmp_path):
    now = U(2026, 12, 28, 17, 0)
    (tmp_path / "2026-12-25-kapanis-bulteni-25-12-2026-bist-xu100-0-19.json").write_text("{}", encoding="utf-8")
    assert catchup.closing_due(now, tmp_path) is True  # başka günün bülteni sayılmaz
    (tmp_path / "2026-12-28-kapanis-bulteni-28-12-2026-bist-xu100-0-10.json").write_text("{}", encoding="utf-8")
    assert catchup.closing_due(now, tmp_path) is False


@pytest.mark.parametrize("updated,now,due", [
    ("2026-12-26T00:28:00+03:00", U(2026, 12, 28, 16, 29), False),  # Cuma koşusu yapıldı, Pazartesi'ninki planlı değil
    ("2026-12-26T00:28:00+03:00", U(2026, 12, 28, 17, 5), True),    # 28 Aralık'ta kaçan koşu
    ("2026-12-28T17:10:00+00:00", U(2026, 12, 28, 21, 30), False),  # yakalama yaptı, geciken cron tekrarlamaz
    ("2026-12-28T17:10:00+00:00", U(2026, 12, 29, 5, 0), False),
    ("2026-12-28T17:10:00+00:00", U(2026, 12, 29, 16, 30), True),
    ("bozuk", U(2026, 12, 28, 17, 0), True),
])
def test_funds_due(tmp_path, updated, now, due):
    (tmp_path / "universe-funds.json").write_text(json.dumps({"updated_at": updated}), encoding="utf-8")
    assert catchup.funds_due(now, tmp_path) is due


def test_funds_due_without_file(tmp_path):
    assert catchup.funds_due(U(2026, 12, 28, 17, 0), tmp_path) is True


@pytest.fixture
def calls(monkeypatch):
    done: list[str] = []
    monkeypatch.setattr(pipeline, "run_closing_report", lambda **kw: done.append("closing"))
    monkeypatch.setattr(catchup, "run_macro_if_due", lambda now: done.append("macro"))
    monkeypatch.setattr(publish_funds, "run_funds", lambda **kw: done.append(f"funds:{kw['budget_seconds']:.0f}") or 1)
    monkeypatch.setattr(catchup, "closing_due", lambda now: True)
    monkeypatch.setattr(catchup, "funds_due", lambda now: True)
    return done


def test_runs_due_jobs_shortest_first(calls):
    catchup.run_catch_up(U(2026, 12, 28, 17, 5))
    assert calls == ["closing", "macro", "funds:420"]


def test_skips_jobs_that_are_not_due(calls, monkeypatch):
    monkeypatch.setattr(catchup, "closing_due", lambda now: False)
    monkeypatch.setattr(catchup, "funds_due", lambda now: False)
    catchup.run_catch_up(U(2026, 12, 28, 17, 5))
    assert calls == ["macro"]  # makro kendi kararını kendi verir


def test_one_failing_job_does_not_stop_the_others(calls, monkeypatch, capsys):
    def boom(**kw):
        raise RuntimeError("kaynak yok")

    monkeypatch.setattr(pipeline, "run_closing_report", boom)
    catchup.run_catch_up(U(2026, 12, 28, 17, 5))
    assert calls == ["macro", "funds:420"]
    assert "::warning title=Kapanış yakalama başarısız::RuntimeError: kaynak yok" in capsys.readouterr().out


@pytest.mark.parametrize("argv,due,runs", [
    (["funds", "--if-due"], False, 0),
    (["funds", "--if-due"], True, 1),
    (["funds"], False, 1),  # elle çalıştırma her zaman koşar
])
def test_late_funds_cron_does_not_repeat_catch_up(monkeypatch, argv, due, runs):
    done = []
    monkeypatch.setattr(catchup, "funds_due", lambda now: due)
    monkeypatch.setattr(publish_funds, "run_funds", lambda **kw: done.append(1) or 5)
    monkeypatch.setattr(sys, "argv", ["esham", *argv])
    main.main()
    assert len(done) == runs


def test_slots_and_queue_match_the_workflows():
    text = (WORKFLOWS / "esham-schedule.yml").read_text(encoding="utf-8")
    for (hour, minute), command in ((catchup.CLOSING_RUN_UTC, "closing"), (publish_macro.MACRO_RUN_UTC, "macro"),
                                    (catchup.FUNDS_RUN_UTC, "funds --limit 200 --if-due")):
        cron = f'"{minute} {hour} * * 1-5"'
        assert f"- cron: {cron}" in text
        assert re.search(re.escape(cron) + r'\)\s+CMD="' + re.escape(command) + '"', text)
    for name in ("esham-schedule.yml", "deploy.yml"):  # aynı grup: biri `single` kalırsa bekleyen koşuyu iptal eder
        body = (WORKFLOWS / name).read_text(encoding="utf-8")
        assert re.search(r"group: esham-publish\n\s+cancel-in-progress: false\n\s+queue: max", body)
