"""Yakalama: planlı saati geçmiş ama henüz yapılmamış işleri, başlayan İLK zamanlanmış koşuda yapar.

GitHub zamanlanmış olayları saatlerce geciktiriyor (14-28 Aralık 2026: ortanca 7,3 saat; tek cron'lu health.yml de
aynı ölçüde geç). Kapanış cron'u gelene dek 15:15 UTC'den sonra başka işlerin geciken koşuları zaten başlıyor; bu modül
o koşulardan yararlanır. Yalnız TEKRARI ZARARSIZ işler buradadır:

  * kapanış bülteni: ``run_closing_report`` verinin işlem gününü kendisi doğrular, ``ContentStore`` aynı işlem gününü
    ikinci kez yayınlamaz (geciken cron sonradan gelirse mükerrer sayılır);
  * makro göstergeler ve TEFAS fonları: veri dosyasını tazeler, gönderi üretmez.

``python -m esham.main catch-up`` iş akışında asıl komuttan SONRA koşar. Bir işin hatası ötekini durdurmaz.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .config import get_logger, settings
from .formatting import to_tr
from .freshness import DATA, _parse_ts
from .jobs.publish_macro import last_expected_run, run_macro_if_due
from .market_text import NEXT_SESSION_CUTOFF

log = get_logger(__name__)

#: esham-schedule.yml cron'ları (UTC, hafta içi): "15 15 * * 1-5" ve "30 16 * * 1-5" (eşitliği test denetler).
CLOSING_RUN_UTC = (15, 15)
FUNDS_RUN_UTC = (16, 30)
#: Yakalamada fon ayrıntı bütçesi (sn): asıl iş + yakalama, iş akışı adımının 22 dakikasına sığmalı.
FUNDS_BUDGET_SECONDS = 420.0


def closing_due(now: datetime, reports_dir: Path | None = None) -> bool:
    """Son planlı kapanışın bülteni yayınlanmamışsa ve hâlâ yayınlanabilirse (ertesi gün yeni seans saatine dek) True."""
    day = to_tr(last_expected_run(now, CLOSING_RUN_UTC)).date()
    local = to_tr(now)
    if local.date() != day and not (local.date() == day + timedelta(days=1) and local.time() < NEXT_SESSION_CUTOFF):
        return False
    return not any((reports_dir or settings.content_dir).glob(f"*-kapanis-bulteni-{day:%d-%m-%Y}-*.json"))


def funds_due(now: datetime, data_dir: Path | None = None) -> bool:
    """Son planlı fon koşusundan (16:30 UTC) sonra fon listesi yazılmadıysa True."""
    try:
        doc = json.loads(((data_dir or DATA) / "universe-funds.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return True
    updated = _parse_ts(doc.get("updated_at")) if isinstance(doc, dict) else None
    return updated is None or updated < last_expected_run(now, FUNDS_RUN_UTC)


def _closing(now: datetime) -> None:
    if closing_due(now):
        from .pipeline import run_closing_report

        print("::notice title=Kapanış yakalama::Planlı kapanış koşusu henüz gelmedi; bülten şimdi deneniyor.")
        run_closing_report(now=now)


def _macro(now: datetime) -> None:
    run_macro_if_due(now)


def _funds(now: datetime) -> None:
    if funds_due(now):
        from .jobs.publish_funds import run_funds

        print("::notice title=Fon yakalama::Planlı fon koşusu henüz gelmedi; TEFAS verisi şimdi çekiliyor.")
        if not run_funds(budget_seconds=FUNDS_BUDGET_SECONDS):
            print("::warning title=Fon yakalama başarısız::TEFAS listesi alınamadı; sonraki koşu yeniden dener.")


#: Kısa ve kullanıcıya görünen iş önce; en uzun iş (fonlar) sonda: süre biterse yalnız o yarım kalır.
JOBS: tuple[tuple[str, Callable[[datetime], None]], ...] = (("Kapanış", _closing), ("Makro", _macro), ("Fon", _funds))


def run_catch_up(now: datetime | None = None) -> None:
    now = now or datetime.now(timezone.utc)
    for name, job in JOBS:
        try:
            job(now)
        except Exception as exc:  # noqa: BLE001 — asıl işin yayını durmasın, sebep görünür kalsın
            log.exception("%s yakalaması başarısız", name)
            print(f"::warning title={name} yakalama başarısız::{type(exc).__name__}: {exc}")
