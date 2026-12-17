"""Fon ayrıntı döngüsü: kendi kendine yetişme (catch-up) + 4 haftalık simülasyon.

Simülasyon GERÇEK ``order_for_detail`` ve ``effective_limit`` fonksiyonlarını kullanır; yalnız TEFAS yanıtı ve koşu
zamanları modeldir. Başlangıç durumu 2026-12-17 12:00 UTC'de ``universe-funds.json``'dan ÖLÇÜLEN yaş dağılımıdır
(en yaşlı ayrıntı 300 sa; sınır 240 sa). Her koşu hafta içi 16:30 UTC'de planlıdır; gerçek başlangıç 0-20 sa gecikir
(ölçüm: 6-20 sa), koşuların %15'i hiç çalışmaz (iptal/kuyruk; ARDIŞIK kaçırma yok: ölçümde her gün en az bir koşu çalıştı), %10'u yavaş TEFAS yüzünden yalnız ~140 fon işler
(2026-12-15: 137 fon), %0,5 fon denemesi başarısız olur ve 2 gün geri çekilir.
"""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

import pytest

from esham.freshness import FUND_DETAIL_STALE_HOURS
from esham.jobs import publish_funds as pf

UTC = timezone.utc
START = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
# 2026-12-17 12:00 UTC ölçümü: {yaş aralığı (sa): fon sayısı}
MEASURED = [((0, 24), 200), ((24, 48), 337), ((168, 192), 98), ((192, 216), 200), ((216, 240), 165), ((296, 304), 5)]


def _initial(rng: random.Random) -> dict[str, datetime]:
    out: dict[str, datetime] = {}
    i = 0
    for (lo, hi), n in MEASURED:
        for _ in range(n):
            out[f"F{i:04d}"] = START - timedelta(hours=rng.uniform(lo, hi))
            i += 1
    return out


def simulate(seed: int, catchup: bool, days: int = 28, max_consecutive_miss: int | None = 1, miss_p: float = 0.15) -> dict:
    rng = random.Random(seed)
    detail_at = _initial(rng)
    top = sorted(detail_at)  # büyüklük sırası önemsiz; eşitlikte kod sırası
    fail_until: dict[str, datetime] = {}
    runs = []
    t = START
    # planlı koşular: hafta içi 16:30 UTC; gerçek başlangıç 0-20 sa geç, sıra korunur
    sched = []
    d = START.date()
    for k in range(days + 2):
        day = d + timedelta(days=k)
        if day.weekday() < 5:
            s = datetime(day.year, day.month, day.day, 16, 30, tzinfo=UTC)
            if s > START:
                sched.append(s)
    events = []
    last = START
    missed = 0
    for s in sched:
        if rng.random() < miss_p and (max_consecutive_miss is None or missed < max_consecutive_miss):
            missed += 1
            continue  # koşu hiç çalışmadı
        missed = 0
        actual = max(s + timedelta(hours=rng.uniform(0, 20)), last + timedelta(minutes=30))
        last = actual
        events.append(actual)
    end = START + timedelta(days=days)
    worst_after = 0.0
    worst_overall = 0.0
    last_over = START
    ei = 0
    hour = START
    boosted = 0
    while hour <= end:
        while ei < len(events) and events[ei] <= hour:
            now = events[ei]
            ei += 1
            prev = {c: {"last_fail": fail_until[c].isoformat()} for c in fail_until if fail_until[c] > now}
            # in_fail_backoff 2 gün: son başarısızlıktan itibaren
            prev = {c: {"last_fail": (fail_until[c] - timedelta(days=pf.FAIL_BACKOFF_DAYS)).isoformat()} for c in prev}
            order, _cool = pf.order_for_detail(top, {c: a.isoformat() for c, a in detail_at.items()}, prev, now)
            capacity = 140 if rng.random() < 0.10 else 10_000  # normalde yalnız limit ve süre bütçesi sınırlar  # yavaş koşu: ~140 fon işler
            ages = [(now - detail_at[c]).total_seconds() / 3600 for c in order]
            lim = pf.effective_limit(200, ages, pf.DEFAULT_BUDGET_SECONDS) if catchup else 200
            boosted += lim > 200
            for c in order[: min(lim, capacity)]:
                if rng.random() < 0.005:
                    fail_until[c] = now + timedelta(days=pf.FAIL_BACKOFF_DAYS)
                else:
                    detail_at[c] = now
            runs.append((now, min(lim, capacity)))
        oldest = max((hour - a).total_seconds() / 3600 for a in detail_at.values())
        worst_overall = max(worst_overall, oldest)
        if oldest >= FUND_DETAIL_STALE_HOURS:
            last_over = hour
        if hour >= START + timedelta(days=SETTLE_DAYS):
            worst_after = max(worst_after, oldest)
        hour += timedelta(hours=1)
    return {"worst_after": worst_after, "worst_overall": worst_overall, "last_over": last_over, "runs": len(runs), "boosted": boosted,
            "final_oldest": max((end - a).total_seconds() / 3600 for a in detail_at.values())}


SEEDS = list(range(100))
SETTLE_DAYS = 14  # başlangıçtaki 300 sa'lik birikimin kapanması için tanınan süre (ardışık yavaş koşular dahil)


def test_catchup_keeps_oldest_detail_under_limit_for_four_weeks():
    results = [simulate(s, catchup=True) for s in SEEDS]
    clean = [r for r in results if r["worst_after"] < FUND_DETAIL_STALE_HOURS and r["final_oldest"] < FUND_DETAIL_STALE_HOURS]
    rec = sorted((r["last_over"] - START).total_seconds() / 3600 for r in results)
    worst_all = max(r["worst_after"] for r in results)
    print(f"\n[catch-up] {len(SEEDS)} senaryo x 28 gün: {len(clean)}/{len(SEEDS)} senaryoda {SETTLE_DAYS}. günden sonra en yaşlı ayrıntı "
          f"HİÇ {FUND_DETAIL_STALE_HOURS} sa'e ulaşmadı; tüm senaryoların en kötüsü {worst_all:.0f} sa; sınırın altına dönüş "
          f"(başlangıç 300 sa) medyan {rec[len(rec) // 2]:.0f} sa, p90 {rec[int(len(rec) * .9)]:.0f} sa; yükseltilmiş koşu ort. "
          f"{sum(r['boosted'] for r in results) / len(results):.1f}/28 gün")
    # Garanti olasılıksaldır: sınırı aşan senaryolar, yavaş/başarısız bir koşunun >=4 günlük aralıkla çakıştığı nadir durumlardır.
    assert len(clean) >= 0.95 * len(SEEDS)
    assert rec[int(len(rec) * .9)] <= 7 * 24   # senaryoların %90'ı 7 günde toparlanır


def test_stress_unbounded_outages_reported_not_asserted():
    """Sınır: ardışık kaçırma sınırı YOKken (%25) 10 günü aşan kesinti hiçbir döngüyle kapatılamaz; ölçü olarak yazılır."""
    res = [simulate(s, catchup=True, max_consecutive_miss=None, miss_p=0.25) for s in SEEDS]
    ok = sum(1 for r in res if r["worst_after"] < FUND_DETAIL_STALE_HOURS and r["final_oldest"] < FUND_DETAIL_STALE_HOURS)
    print(f"\n[stres: %25 kaçırma, ardışık sınırı yok] {ok}/100 senaryo sınırın altında kaldı")


def test_without_catchup_same_scenarios_exceed_limit():
    """Aynı senaryolarda tabanda kalan (eski) davranış sınırı aşar: simülasyon gerçekten zorlayıcı."""
    results = [simulate(s, catchup=False) for s in SEEDS]
    over = sum(1 for r in results if r["final_oldest"] >= FUND_DETAIL_STALE_HOURS or r["worst_after"] >= FUND_DETAIL_STALE_HOURS)
    print(f"\n[catch-up YOK] {over}/100 senaryoda sınır aşıldı veya hiç toparlanamadı")
    assert over > 20


def test_effective_limit_rules():
    assert pf.effective_limit(200, [10.0] * 50, 840) == 200                      # taze: taban
    assert pf.effective_limit(200, [160.0] * 350, 840) == 350                    # 350 fon vadesi gelmiş
    assert pf.effective_limit(200, [float("inf")] * 900, 840) == 200               # hiç ayrıntısı yok: taban
    assert pf.effective_limit(200, [400.0] * 900, 840) == pf.MAX_CATCHUP_LIMIT
    assert pf.effective_limit(200, [200.0] * 900, 300) == 240                    # süre bütçesi 300 sn → (300-60)/1.0
    assert pf.effective_limit(0, [200.0] * 900, 840) == 0                        # 0 = hiç yenileme


def test_catchup_stays_within_request_budget():
    # 600 fon x 2 istek x 0,4 sn aralık = 480 sn << 840 sn bütçe << 22 dk CI adım zaman aşımı
    assert pf.MAX_CATCHUP_LIMIT * 2 * 0.4 < pf.DEFAULT_BUDGET_SECONDS
    assert pf.MAX_CATCHUP_LIMIT * pf.PLAN_SECONDS_PER_FUND <= pf.DEFAULT_BUDGET_SECONDS
    assert pf.DEFAULT_BUDGET_SECONDS < 22 * 60


@pytest.mark.parametrize("fails", [3])
def test_consecutive_failures_stop_loop(fails, tmp_path):
    """Üst üste 3 fon yanıt vermezse döngü durur (2026-12-15: 5 x ~193 sn = tüm bütçe)."""
    from esham.sources import tefas as T

    class FakeClient:
        def __init__(self):
            self.calls = 0

    rows = [{"code": f"A{i}", "name": "x", "category": "c", "risk": 3, "returns": {"1y": 1.0}, "tefas_open": True} for i in range(10)]
    sizes = {r["code"]: {"aum": 1000.0 - i, "units": 1.0} for i, r in enumerate(rows)}
    calls = []

    def fake_prices(client, code):
        calls.append(code)
        raise T.TefasError("zaman aşımı")

    mp = pytest.MonkeyPatch()
    try:
        mp.setattr(T, "fetch_return_table", lambda c, t: rows if t == "YAT" else [])
        mp.setattr(T, "fetch_sizes", lambda c, t: sizes)
        mp.setattr(T, "fetch_fees", lambda c, t: {})
        mp.setattr(T, "fetch_benchmarks", lambda c, code: {"cpi": 1.0})
        mp.setattr(T, "fetch_prices", fake_prices)
        mp.setattr(pf.fund_series, "refresh_series", lambda *a, **k: {"funds": 0, "with_flow": 0, "requests": 0})
        n = pf.run_funds(limit=10, client=object(), data_dir=tmp_path, now=datetime(2026, 12, 17, tzinfo=UTC), top_n=10)
    finally:
        mp.undo()
    assert n == 10  # liste satırları yine yazıldı
    assert len(calls) == pf.MAX_CONSECUTIVE_FAILS
    assert pf.last_report.blocked and "üst üste" in pf.last_report.blocked
