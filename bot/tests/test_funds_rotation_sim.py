"""Fon ayrıntı dönüşü: yenileme kuralı sağlık sınırını (240 sa) tutuyor mu? Ağsız, sabit tohumlu simülasyon.

Soru: ``publish_funds`` koşu başına en çok ``limit`` fonun ayrıntısını yeniler; en yaşlı ayrıntı ``CATCHUP_AFTER_HOURS``'u
aşınca sınır ``CATCHUP_FACTOR`` katına çıkar. Bu kural, kaçan koşular ve TEFAS'ın yarıda sustuğu günlerle birlikte
``FUND_DETAIL_STALE_HOURS``'un altında kalıyor mu?

Model koddan ALINANLAR (kopyalanmaz, içe aktarılır): sıralama + geri çekilme (``order_for_detail``), günde tek koşu
(``last_expected_run``: hafta içi 16:30 UTC), sınır/eşik/kat, üst üste hata kesicisi, iki süre bütçesi (asıl koşu 840 sn,
``catchup.py`` yolu 420 sn). ``test_model_matches_real_run_funds`` modeli gerçek ``run_funds`` ile adım adım karşılaştırır.

Ölçümden gelenler (depo geçmişi + Actions günlükleri, 8-30 Aralık 2026, 17 fon koşusu; ayrıntı PR açıklamasında):
  * sağlıklı koşu: fon başına 0,82 sn (200 fon 165 sn, 400 fon 325 sn);
  * 17 koşunun 5'inde TEFAS fon-başı uçları koşunun ortasında sustu: 0/81/98/137/145 fon yenilendi, gerisi zaman aşımı
    (hatalı fon başına ~185 sn). Susma noktası planlanan sayıdan bağımsız (400 planlı koşuda 81) → modelde mutlak sayı;
  * 18 planlı günün 1'i hiç koşmadı; ``catchup.py`` öncesi gecikme 4,2-20,5 sa, sonrası (2 gözlem) 0,1 ve 1,0 sa.

Varsayımlar (ölçülmedi): yavaş gün (fon başına 1,5-4 sn) hiç gözlenmedi, düşük olasılıkla eklendi; ilk N'in bileşimi
sabit sayıldı (fon giriş/çıkışı yok); ``catchup.py`` sonrası gecikme dağılımı iki gözleme dayanıyor.
"""
from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from esham.catchup import FUNDS_BUDGET_SECONDS, FUNDS_RUN_UTC
from esham.freshness import FUND_DETAIL_STALE_HOURS
from esham.jobs import publish_funds as P
from esham.jobs.publish_macro import last_expected_run
from esham.sources import tefas as T

OK_SECONDS = 0.82  # ölçüm: 401 istek 165 sn, 801 istek 325 sn
FAIL_SECONDS = 185.0  # ölçüm: 5 hatalı fon ~850-990 sn (3 deneme x 60 sn zaman aşımı + bekleme)
OVERHEAD_SECONDS = 3.0  # toplu çağrılar
#: ``catchup.py`` öncesi fon cron'unun ölçülen gecikmeleri (sa), 7-28 Aralık 2026.
LATE_DELAYS_H = (12.8, 9.5, 13.9, 15.7, 20.5, 15.25, 6.7, 4.2, 4.2, 6.7, 5.1, 4.95, 4.9, 4.97, 8.2)
HOUR = timedelta(hours=1)


@dataclass(frozen=True)
class Rule:
    limit: int
    after_hours: float
    factor: int
    backoff_days: float = P.FAIL_BACKOFF_DAYS
    spare_outage: bool = True  # koşunun sonundaki hata dizisi (TEFAS sustu) fona geri çekilme yazmaz


@dataclass(frozen=True)
class World:
    """Bir senaryo ailesi. Olasılıklar planlı gün başınadır."""

    p_miss: float  # o günün koşusu hiç gelmez
    p_bad_after_good: float  # TEFAS koşunun ortasında susar (önceki gün iyiyse)
    p_bad_after_bad: float  # ... önceki gün de kötüyse (10-11 Aralık art arda)
    p_slow: float  # TEFAS yanıt verir ama yavaştır (varsayım)
    p_fast: float  # catchup.py: 16:30'dan sonraki ilk koşu 0-2 sa içinde gelir (420 sn bütçe)
    dies_after_max: int = 200  # kötü günde susmadan önce yenilenen fon sayısı ~ U[0, bu]


SHIPPED = Rule(P.DEFAULT_MAX_DETAIL, P.CATCHUP_AFTER_HOURS, P.CATCHUP_FACTOR, P.FAIL_BACKOFF_DAYS)
#: Bu ölçümden önceki kural (master 25e8a53a): karşılaştırma için.
OLD = Rule(200, 168, 2, 2, spare_outage=False)
#: Gözlenen Aralık 2026 koşulları, catchup.py (#80) devrede. Durağan kötü gün oranı 0,25/(0,25+0,60) = %29 (ölçüm 5/17).
OBSERVED = World(p_miss=0.02, p_bad_after_good=0.25, p_bad_after_bad=0.40, p_slow=0.03, p_fast=0.8)
#: Aynı TEFAS davranışı, catchup.py öncesi zamanlama (uzun gecikme, 18 günde 1 kaçan koşu).
PRE_CATCHUP = World(p_miss=1 / 18, p_bad_after_good=0.25, p_bad_after_bad=0.40, p_slow=0.03, p_fast=0.0)
CALM = World(p_miss=0.0, p_bad_after_good=0.05, p_bad_after_bad=0.05, p_slow=0.0, p_fast=0.8)
HARSH = World(p_miss=0.08, p_bad_after_good=0.35, p_bad_after_bad=0.50, p_slow=0.10, p_fast=0.8)


@dataclass
class State:
    top: list[str]
    at: dict[str, datetime]  # son başarılı ayrıntı zamanı
    last_fail: dict[str, str] = field(default_factory=dict)
    iso: dict[str, str] = field(default_factory=dict)  # ``at``'in satırdaki yazımı (``detail_at``)

    def __post_init__(self) -> None:
        self.iso = {c: d.isoformat(timespec="seconds") for c, d in self.at.items()}

    def oldest(self) -> datetime:
        return min(self.at.values())


def model_run(state: State, rule: Rule, now: datetime, *, dies_after: int | None = None, per_fund_s: float = OK_SECONDS,
              budget_s: float = P.DEFAULT_BUDGET_SECONDS) -> tuple[list[str], list[str], bool]:
    """Bir fon koşusunun ayrıntı döngüsü (``run_funds`` 3. bölüm). Dönüş: (yenilenen, başarısız, yakalama mı)."""
    now_iso = now.isoformat(timespec="seconds")
    kept, P.FAIL_BACKOFF_DAYS = P.FAIL_BACKOFF_DAYS, rule.backoff_days  # kural adayı; gerçek sıralama işlevi kullanılır
    try:
        todo, _cooling = P.order_for_detail(state.top, state.iso, {c: {"last_fail": v} for c, v in state.last_fail.items()}, now)
    finally:
        P.FAIL_BACKOFF_DAYS = kept
    catchup = bool(state.at) and (now - state.oldest()).total_seconds() / 3600 > rule.after_hours
    todo = todo[: rule.limit * (rule.factor if catchup else 1)]
    refreshed: list[str] = []
    failed: list[str] = []
    elapsed, consecutive = OVERHEAD_SECONDS, 0
    for code in todo:
        if elapsed >= budget_s:
            break
        if dies_after is not None and len(refreshed) >= dies_after:
            elapsed += FAIL_SECONDS
            failed.append(code)
            state.last_fail[code] = now_iso
            consecutive += 1
            if consecutive >= P.MAX_CONSECUTIVE_FAILS:
                break
            continue
        elapsed += per_fund_s
        consecutive = 0
        refreshed.append(code)
        state.at[code], state.iso[code] = now, now_iso
        state.last_fail.pop(code, None)
    if rule.spare_outage and refreshed:  # modelde hatalar hep koşunun sonundadır (TEFAS sustuktan sonra kimse yanıt almaz)
        for code in failed:
            state.last_fail.pop(code, None)
    return refreshed, failed, catchup


@dataclass
class Result:
    ages: list[float] = field(default_factory=list)  # saat başı örnek: en yaşlı ayrıntının yaşı (sağlık kapısının baktığı)
    fund_stale_hours: float = 0.0  # fon x saat: ayrıntısı 240 sa'ten eski olarak sitede durduğu süre
    fund_hours: float = 0.0
    refreshed: int = 0
    failed: int = 0
    runs: int = 0
    weeks: int = 0

    @property
    def stale_hours(self) -> int:
        return sum(1 for a in self.ages if a > FUND_DETAIL_STALE_HOURS)

    @property
    def requests_per_week(self) -> float:
        """Fon-başı TEFAS isteği: yenilenen fon başına 2, susan fon başına 3 deneme, koşu başına 1 kıyas."""
        return (2 * self.refreshed + 3 * self.failed + self.runs) / self.weeks


def simulate(rule: Rule, world: World, seed: int, weeks: int = 8, warmup_weeks: int = 3, n_funds: int | None = None) -> Result:
    rng = random.Random(seed)
    n = n_funds or P.DETAIL_TOP_N
    start = datetime(2027, 1, 4, FUNDS_RUN_UTC[0], FUNDS_RUN_UTC[1], tzinfo=timezone.utc)  # Pazartesi
    top = [f"F{i:04d}" for i in range(n)]
    # başlangıç: beş eşit öbek, önceki haftanın beş koşusunda yenilenmiş (ısınma haftaları ölçüme girmez)
    state = State(top, {c: start - timedelta(days=7 - (i * 5 // n), hours=-5) for i, c in enumerate(top)})
    measure_from = start + timedelta(weeks=warmup_weeks)
    end = measure_from + timedelta(weeks=weeks)
    stale = timedelta(hours=FUND_DETAIL_STALE_HOURS)
    res = Result(weeks=weeks, fund_hours=n * weeks * 168.0)
    cursor = measure_from

    def sample_until(t: datetime) -> None:
        nonlocal cursor
        oldest = state.oldest()
        while cursor < min(t, end):
            res.ages.append((cursor - oldest).total_seconds() / 3600)
            cursor += HOUR

    def stale_span(prev: datetime, until: datetime) -> float:
        a, b = max(prev + stale, measure_from), min(until, end)
        return max(0.0, (b - a).total_seconds() / 3600)

    bad = False
    slot = start
    while slot < end:
        assert last_expected_run(slot + HOUR, FUNDS_RUN_UTC) == slot  # model takvimi = kodun "günde tek koşu" kuralı
        bad = rng.random() < (world.p_bad_after_bad if bad else world.p_bad_after_good)
        slow = rng.random() < world.p_slow
        missed = rng.random() < world.p_miss
        fast = rng.random() < world.p_fast
        delay = rng.uniform(0.05, 2.0) if fast else rng.choice(LATE_DELAYS_H)
        dies_after = rng.randint(0, world.dies_after_max)
        per_fund = rng.uniform(1.5, 4.0)
        if not missed:
            now = slot + timedelta(hours=delay)
            sample_until(now)
            before = dict(state.at)
            refreshed, failed, _ = model_run(
                state, rule, now, dies_after=dies_after if bad else None, per_fund_s=per_fund if slow else OK_SECONDS,
                budget_s=FUNDS_BUDGET_SECONDS if fast else P.DEFAULT_BUDGET_SECONDS)
            if measure_from <= now < end:
                res.refreshed += len(refreshed)
                res.failed += len(failed)
                res.runs += 1
            res.fund_stale_hours += sum(stale_span(before[c], now) for c in refreshed)
        slot += timedelta(days=3 if slot.weekday() == 4 else 1)
    sample_until(end)
    res.fund_stale_hours += sum(stale_span(at, end) for at in state.at.values())
    return res


@dataclass(frozen=True)
class Summary:
    median: float
    p95: float
    worst: float
    stale_hour_share: float  # sağlık kapısının kırmızı olacağı saatlerin payı
    clean_scenarios: int  # hiç 240 sa'i aşmayan senaryo sayısı
    scenarios: int
    fund_stale_share: float  # fon x saat payı: bir ziyaretçinin rastgele bir fon sayfasında 240 sa'ten eski ayrıntı görme olasılığı
    requests_per_week: float


def summarize(rule: Rule, world: World, seeds: range, **kw) -> Summary:
    runs = [simulate(rule, world, s, **kw) for s in seeds]
    ages = sorted(a for r in runs for a in r.ages)
    return Summary(
        median=ages[len(ages) // 2], p95=ages[int(len(ages) * 0.95)], worst=ages[-1],
        stale_hour_share=sum(r.stale_hours for r in runs) / len(ages),
        clean_scenarios=sum(1 for r in runs if r.stale_hours == 0), scenarios=len(runs),
        fund_stale_share=sum(r.fund_stale_hours for r in runs) / sum(r.fund_hours for r in runs),
        requests_per_week=sum(r.requests_per_week for r in runs) / len(runs),
    )


SEEDS = range(12)  # 12 tohum x 8 hafta (+3 hafta ısınma); tam ölçüm (200 tohum, dört senaryo ailesi) PR açıklamasında


# ------------------------------------------------------------------ ölçüm
def test_rotation_stays_under_health_limit_in_observed_conditions():
    """Gözlenen Aralık 2026 koşullarında (koşuların ~%29'unda TEFAS yarıda susuyor) en yaşlı ayrıntının yaşı.

    12 tohumda ölçülen: önceki kural ortanca 150 / %95 253 / en kötü 430 sa, saatlerin %7,3'ünde sınır aşımı;
    yürürlükteki kural 146 / 221 / 403 sa, %2,4. Kalan aşımlar TEFAS'ın art arda sustuğu günlerden gelir: o günlerde
    sınır ne olursa olsun susma noktasına kadar fon yenilenir, bunu parametre çözmez."""
    old = summarize(OLD, OBSERVED, SEEDS)
    new = summarize(SHIPPED, OBSERVED, SEEDS)
    assert new.median < 168 and new.p95 < FUND_DETAIL_STALE_HOURS
    assert new.stale_hour_share < 0.035
    # önceki kuralın neden yetmediği: susma anında sıradaki (en yaşlı) fonlar iki gün geri çekilmeye alınıyordu
    assert old.p95 > FUND_DETAIL_STALE_HOURS and old.stale_hour_share > 2 * new.stale_hour_share
    # ziyaretçi açısından: rastgele bir fon sayfasında 240 saatten eski ayrıntı görme olasılığı binde 5'in altında
    assert new.fund_stale_share < 0.005
    # düzeltme TEFAS'a ek yük bindirmez (haftalık fon-başı istek sayısı)
    assert new.requests_per_week <= old.requests_per_week * 1.02


def test_rotation_is_clean_when_tefas_rarely_fails():
    """TEFAS koşuların %5'inde susarsa: sınır aşımı saatlerin binde 2'sinin altında (önceki kuralda binde 8)."""
    calm = summarize(SHIPPED, CALM, SEEDS)
    assert calm.p95 < 200 and calm.stale_hour_share < 0.002


def test_simulation_is_reproducible():
    a, b = simulate(SHIPPED, OBSERVED, 5, weeks=2, warmup_weeks=1), simulate(SHIPPED, OBSERVED, 5, weeks=2, warmup_weeks=1)
    assert a.ages == b.ages and a.refreshed == b.refreshed and len(a.ages) == 2 * 168


def _universe(tmp_path) -> list[dict]:
    return json.loads((tmp_path / "universe-funds.json").read_text(encoding="utf-8"))["funds"]


# ------------------------------------------------------------------ model = gerçek kod mu?
def test_model_matches_real_run_funds(monkeypatch, tmp_path):
    """Küçük evrende 30 planlı gün: model ile gerçek ``run_funds`` her koşuda AYNI fonları yeniler/başarısız sayar."""
    n, rule = 30, Rule(4, P.CATCHUP_AFTER_HOURS, P.CATCHUP_FACTOR, P.FAIL_BACKOFF_DAYS)
    codes = [f"F{i:04d}" for i in range(n)]
    rows = [{"code": c, "name": c, "category": "c", "risk": 3, "returns": {"1y": 1.0}, "tefas_open": True} for c in codes]
    prices = [(f"2026-12-{d:02d}", 1.0 + d / 100) for d in range(1, 21)]
    served = {"ok": 0, "dies_after": None}

    def fetch_prices(_client, _code):
        if served["dies_after"] is not None and served["ok"] >= served["dies_after"]:
            raise T.TefasError("zaman aşımı")
        served["ok"] += 1
        return prices

    monkeypatch.setattr(T, "fetch_return_table", lambda c, t: rows if t == "YAT" else [])
    monkeypatch.setattr(T, "fetch_sizes", lambda c, t: {code: {"aum": 1000.0 - i, "units": 1.0} for i, code in enumerate(codes)})
    monkeypatch.setattr(T, "fetch_fees", lambda c, t: {})
    monkeypatch.setattr(T, "fetch_benchmarks", lambda c, code: {"cpi": 1.0})
    monkeypatch.setattr(T, "fetch_prices", fetch_prices)
    monkeypatch.setattr(T, "fetch_fund_info", lambda c, code: None)
    monkeypatch.setattr(P.fund_series, "refresh_series", lambda *a, **k: {"funds": 0, "with_flow": 0, "requests": 0})

    rng = random.Random(7)
    state = State(codes, {})
    slot = datetime(2027, 1, 4, FUNDS_RUN_UTC[0], FUNDS_RUN_UTC[1], tzinfo=timezone.utc)
    seen = {"catchup": 0, "bad": 0, "cooling": 0, "missed": 0, "spared": 0}
    for _day in range(30):
        missed, bad = rng.random() < 0.15, rng.random() < 0.3
        now = slot + timedelta(hours=rng.choice(LATE_DELAYS_H))
        slot += timedelta(days=3 if slot.weekday() == 4 else 1)
        if missed:
            seen["missed"] += 1
            continue
        dies_after = rng.choice((0, 0, 1, 3)) if bad else None  # 0: hiç yanıt yok → geri çekilme kalır
        served.update(ok=0, dies_after=dies_after)
        assert P.run_funds(limit=rule.limit, client=object(), data_dir=tmp_path, now=now, top_n=n) == n
        refreshed, failed, catchup = model_run(state, rule, now, dies_after=dies_after, budget_s=float("inf"))
        r = P.last_report
        assert (r.refreshed, r.failed, r.catchup) == (refreshed, failed, catchup)
        seen["catchup"] += catchup
        seen["bad"] += bool(failed)
        seen["cooling"] += bool(r.cooling)
        seen["spared"] += bool(failed and refreshed)
        stamped = {c for c, row in ((x["code"], x) for x in _universe(tmp_path)) if row.get("last_fail")}
        assert stamped == set(state.last_fail)
    assert all(seen.values()), seen  # senaryo her dalı gerçekten gezdi
