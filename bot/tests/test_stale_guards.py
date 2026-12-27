"""Eski ya da tarihi bilinmeyen veri taze sunulmaz: VİOP teminatı, piyasa bandı, e-posta bülteni (ağsız, sabit saat)."""
from __future__ import annotations

import argparse
import dataclasses
import email
import json
import smtplib
from datetime import datetime, timedelta

import pytest

from esham import main as main_mod
from esham import newsletter, pipeline, scheduler
from esham.formatting import TR_TZ
from esham.sources import MarketSnapshot
from esham.sources.global_macro import GlobalMacroSnapshot, MacroTicker
from esham.sources.viop import ViopMarginSnapshot, comparable_prior, margin_block_reason, parse_data_day
from esham.state import StateStore

import test_producers_neutral as P
from test_producers_neutral import fakes  # noqa: F401 — sahte kaynaklar (autouse)

T = lambda *a: datetime(*a, tzinfo=TR_TZ)  # noqa: E731
FRIDAY = T(2026, 12, 25, 9, 30)


def _snap(day: str | None, pct: float = 0.2) -> ViopMarginSnapshot:
    return ViopMarginSnapshot(day, 1000, 1_000_000.0, 1_000_000_000.0, pct)


# ---- VİOP teminatı: yaş ve kıyas kuralları -------------------------------------------------------

@pytest.mark.parametrize("day,now,blocked", [
    ("24.12.2026", FRIDAY, False),                        # olağan: önceki işlem günü
    ("25.12.2026", T(2026, 12, 28, 9, 30), False),        # cuma verisi, pazartesi koşusu
    ("25.12.2026", T(2026, 12, 29, 9, 30), False),        # hafta sonu + bir tatil
    ("25.12.2026", T(2026, 12, 30, 9, 30), True),         # sınır aşıldı
    ("26.12.2026", FRIDAY, True),                         # gelecekteki tarih
    ("2026-12-24T18:00:00", FRIDAY, False),
    (None, FRIDAY, True),
    ("dün", FRIDAY, True),
])
def test_margin_age_limit(day, now, blocked):
    assert (margin_block_reason(_snap(day), now) is not None) is blocked


@pytest.mark.parametrize("prior_date,current,expected", [
    ("2026-12-23", "24.12.2026", 0.5),
    ("2026-12-24", "24.12.2026", None),   # aynı veri: kendisiyle kıyaslanmaz
    ("2026-12-25", "24.12.2026", None),   # kaynak geriye gitti
    (None, "24.12.2026", None),           # tarihsiz eski kayıt
    ("2026-12-23", None, None),
])
def test_prior_is_compared_only_with_newer_data(prior_date, current, expected):
    assert comparable_prior(_snap(current), 0.5, prior_date) == expected


def test_parse_data_day_formats():
    assert parse_data_day("24.12.2026") == parse_data_day("2026-12-24") == T(2026, 12, 24).date()
    assert parse_data_day("") is parse_data_day(None) is parse_data_day("31.02.2026") is None


# ---- VİOP raporu ---------------------------------------------------------------------------------

@pytest.fixture
def state(monkeypatch, tmp_path):
    st = StateStore(tmp_path / "state.json")
    for target in ("esham.state.get_state", "esham.main.get_state", "esham.scheduler.get_state"):
        monkeypatch.setattr(target, lambda: st)
    monkeypatch.setattr(pipeline, "_now", lambda: FRIDAY)
    monkeypatch.setattr(scheduler, "tr_now", lambda: FRIDAY)
    return st


def _use(monkeypatch, snap):
    for mod in (pipeline, scheduler, main_mod):
        monkeypatch.setattr(mod, "ViopSource", P._Viop)
    monkeypatch.setattr(P._Viop, "margin_snapshot", lambda self: snap)


def _saved(st):
    return st.get_margin_prev_pct(), st.get_margin_prev_date()


def test_report_same_data_date_is_unknown_not_flat(monkeypatch, state):
    _use(monkeypatch, _snap("24.12.2026"))
    state.set_margin_prev_pct(0.2, "2026-12-24")
    assert pipeline.run_viop_report()
    (d,) = P._Store.drafts
    assert "Teminat Stresi: Bilinmiyor" in d.body and "Sabit" not in d.body + d.summary


def test_report_compares_with_earlier_day_and_saves_date(monkeypatch, state):
    _use(monkeypatch, _snap("24.12.2026"))
    state.set_margin_prev_pct(0.2, "2026-12-23")
    assert pipeline.run_viop_report()
    assert "Teminat Stresi: Sabit" in P._Store.drafts[0].body
    assert _saved(StateStore(state.path)) == (0.2, "2026-12-24")


def test_old_state_file_without_date_is_not_compared(monkeypatch, state):
    state.path.write_text(json.dumps({"margin_prev_pct": 0.2267}), encoding="utf-8")
    old = StateStore(state.path)
    monkeypatch.setattr("esham.state.get_state", lambda: old)
    _use(monkeypatch, _snap("24.12.2026"))
    assert _saved(old) == (0.2267, None)
    assert pipeline.run_viop_report()
    assert "Teminat Stresi: Bilinmiyor" in P._Store.drafts[0].body
    assert _saved(old) == (0.2, "2026-12-24")


def test_stale_margin_is_not_published(monkeypatch, state):
    _use(monkeypatch, _snap("18.12.2026"))
    state.set_margin_prev_pct(0.1, "2026-12-17")
    assert pipeline.run_viop_report() is None
    assert P._Store.drafts == [] and P._Social.posts == []
    assert _saved(state) == (0.1, "2026-12-17")


@pytest.mark.parametrize("publish", [True, False])
def test_prior_is_kept_when_nothing_is_published(monkeypatch, state, publish):
    _use(monkeypatch, _snap("24.12.2026"))
    monkeypatch.setattr(P._Store, "publish", lambda self, draft, prepared=False: None)
    state.set_margin_prev_pct(0.1, "2026-12-23")
    assert pipeline.run_viop_report(publish=publish) is None
    assert _saved(state) == (0.1, "2026-12-23")


def test_cli_does_not_bypass_the_date_rule(monkeypatch, state, capsys):
    _use(monkeypatch, _snap("24.12.2026"))
    state.set_margin_prev_pct(0.2, "2026-12-24")
    main_mod._cmd_viop(argparse.Namespace(prior_pct=None, positions=None, params=None, publish=True, no_social=True))
    assert "Stres: [Bilinmiyor]" in capsys.readouterr().out
    assert "Teminat Stresi: Bilinmiyor" in P._Store.drafts[0].body


def test_morning_report_drops_stale_margin(monkeypatch):
    seen = []
    monkeypatch.setattr(pipeline.MarketAIAnalyzer, "generate_morning_report_and_thread",
                        lambda self, snapshot, now=None: (seen.append(snapshot.viop_margin), ("Metin.", False, []))[1])
    for day in ("18.12.2026", "24.12.2026"):
        monkeypatch.setattr(pipeline, "gather_snapshot", lambda: MarketSnapshot(viop_margin=_snap(day)))
        pipeline.run_morning_report(publish_social=False, now=FRIDAY)
    assert seen[0] is None and seen[1].data_date == "24.12.2026"


# ---- teminat izleyici ----------------------------------------------------------------------------

def _watch(monkeypatch, state, snap):
    alerts, reports = [], []
    _use(monkeypatch, snap)
    monkeypatch.setattr(scheduler, "run_viop_report", lambda **k: reports.append(k))
    w = scheduler.MarginWatcher()
    w.social = type("S", (), {"broadcast": lambda s, m: alerts.append(m)})()
    w.check()
    w.check()
    return alerts, reports


def test_watcher_alerts_once_for_a_real_jump(monkeypatch, state):
    state.set_margin_prev_pct(0.1, "2026-12-23")
    alerts, reports = _watch(monkeypatch, state, _snap("24.12.2026", 0.4))
    assert len(alerts) == len(reports) == 1 and "veri tarihi: 24.12.2026" in alerts[0]
    assert reports[0]["prior_pct"] == 0.1
    assert _saved(state) == (0.4, "2026-12-24")  # yeniden başlatmada aynı uyarı tekrarlanmaz


@pytest.mark.parametrize("prior_date,day", [("2026-12-24", "24.12.2026"), ("2026-12-17", "18.12.2026"), (None, "24.12.2026")])
def test_watcher_is_silent_for_same_stale_or_undated(monkeypatch, state, prior_date, day):
    state.set_margin_prev_pct(0.1, prior_date)
    assert _watch(monkeypatch, state, _snap(day, 0.4)) == ([], [])
    assert _saved(state) == (0.1, prior_date)


def test_watcher_without_alert_leaves_the_daily_comparison_intact(monkeypatch, state):
    state.set_margin_prev_pct(0.2, "2026-12-23")
    assert _watch(monkeypatch, state, _snap("24.12.2026", 0.21)) == ([], [])
    assert _saved(state) == (0.2, "2026-12-23")


# ---- piyasa bandı --------------------------------------------------------------------------------

def test_ticker_band_drops_stale_macro(monkeypatch, tmp_path):
    from esham.publishing import ticker_data
    from esham.sources import calendar as cal
    from esham.sources import turib

    class _Down:
        def __getattr__(self, name):
            raise RuntimeError("down")

    now = datetime.now(TR_TZ)
    rows = [MacroTicker("USD/TRY", 40.0, 0.1, as_of=now - timedelta(days=1)),
            MacroTicker("ŞANGHAY", 3000.0, 0.1, as_of=now - timedelta(days=6))]
    monkeypatch.setattr(ticker_data, "TICKER_JSON", tmp_path / "market-ticker.json")
    monkeypatch.setattr(ticker_data, "BistSource", _Down)
    monkeypatch.setattr(ticker_data, "GlobalMacroSource",
                        lambda: type("G", (), {"snapshot": lambda s: GlobalMacroSnapshot(list(rows))})())
    monkeypatch.setattr(turib, "TuribSource", _Down)
    monkeypatch.setattr(cal.EconomicCalendarSource, "daily_events", lambda self, min_importance=0: [])
    monkeypatch.setattr(ticker_data, "WATCHLIST", [])
    assert ticker_data.update_ticker_data() is True
    doc = json.loads((tmp_path / "market-ticker.json").read_text(encoding="utf-8"))
    assert [r["label"] for r in doc["tickers"]] == ["USD/TRY"]


# ---- e-posta bülteni -----------------------------------------------------------------------------

RECIPIENTS = ["a@example.com", "b@example.com", "c@example.com"]


class _Smtp:
    """smtplib.SMTP / SMTP_SSL yerine: ağ yok, iletiler listede."""

    sent: list[tuple[list[str], email.message.Message]] = []
    fail: dict[str, Exception] = {}

    def __init__(self, *a, **k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def ehlo(self):
        pass

    def starttls(self, context=None):
        pass

    def login(self, user, password):
        pass

    def sendmail(self, sender, to, raw):
        if to[0] in _Smtp.fail:
            raise _Smtp.fail[to[0]]
        _Smtp.sent.append((to, email.message_from_string(raw)))


@pytest.fixture
def mail(monkeypatch, tmp_path):
    _Smtp.sent, _Smtp.fail = [], {}
    monkeypatch.setattr(newsletter.smtplib, "SMTP", _Smtp)
    monkeypatch.setattr(newsletter.smtplib, "SMTP_SSL", _Smtp)
    subs = tmp_path / "subs.json"
    subs.write_text(json.dumps(RECIPIENTS), encoding="utf-8")
    content = tmp_path / "reports"
    content.mkdir()
    base = dataclasses.replace(newsletter.settings, content_dir=content, subscriber_file=subs, newsletter_limit=6,
                               smtp_host="smtp.test", smtp_user="u", smtp_password="p", smtp_use_ssl=False)
    monkeypatch.setattr(newsletter, "settings", base)
    return content


def _report(content, name: str, published: str | None):
    doc = {"slug": name, "title": f"Rapor {name}", "summary": "Özet.", "category": "bist", "schemaVersion": 2}
    if published:
        doc["publishedAt"] = published
    (content / f"{name}.json").write_text(json.dumps(doc), encoding="utf-8")


@pytest.mark.parametrize("use_ssl", [False, True])
def test_each_recipient_gets_own_message(monkeypatch, mail, use_ssl):
    monkeypatch.setattr(newsletter, "settings", dataclasses.replace(newsletter.settings, smtp_use_ssl=use_ssl))
    assert newsletter.send_digest(RECIPIENTS, "Konu", "<p>x</p>", "x") == 3
    assert [to for to, _ in _Smtp.sent] == [[r] for r in RECIPIENTS]
    for to, msg in _Smtp.sent:
        assert msg.get_all("To") == to
        assert not [r for r in RECIPIENTS if r != to[0] and r in msg.as_string()]


def test_refused_recipient_does_not_stop_others_or_leak_to_log(mail, caplog):
    _Smtp.fail = {"b@example.com": smtplib.SMTPRecipientsRefused({"b@example.com": (550, b"no")})}
    assert newsletter.send_digest(RECIPIENTS, "Konu", "<p>x</p>", "x") == 2
    assert [to[0] for to, _ in _Smtp.sent] == ["a@example.com", "c@example.com"]
    assert "@example.com" not in caplog.text


def test_lost_connection_reports_real_sent_count(mail):
    _Smtp.fail = {"b@example.com": smtplib.SMTPServerDisconnected("gone")}
    assert newsletter.send_digest(RECIPIENTS, "Konu", "<p>x</p>", "x") == 1


def test_digest_contains_only_fresh_reports(mail):
    _report(mail, "2026-12-25-taze", "2026-12-25T05:00:00Z")
    _report(mail, "2026-12-25-tarihsiz", None)
    _report(mail, "2026-12-25-gelecek", "2026-12-25T23:00:00Z")
    _report(mail, "2026-12-23-eski", "2026-12-23T05:00:00Z")
    assert newsletter.run_newsletter(now=T(2026, 12, 25, 8, 40)) == 3
    msg = _Smtp.sent[0][1]
    text = msg.get_payload()[0].get_payload(decode=True).decode("utf-8")
    assert "2026-12-25-taze" in text
    assert not [s for s in ("tarihsiz", "gelecek", "eski") if s in text]
    subject = str(email.header.make_header(email.header.decode_header(msg["Subject"])))
    assert subject == "Esham Günlük Bülten — 25.12.2026 (1 rapor)"


@pytest.mark.parametrize("now,sent", [
    (T(2026, 12, 28, 8, 40), 3),   # pazartesi: cuma raporu hâlâ son yayın
    (T(2026, 12, 29, 8, 40), 0),   # salı: taze rapor yok → e-posta yok
])
def test_no_mail_when_nothing_is_fresh(mail, now, sent):
    _report(mail, "2026-12-25-cuma", "2026-12-25T15:20:00Z")
    assert newsletter.run_newsletter(now=now) == sent == len(_Smtp.sent)
