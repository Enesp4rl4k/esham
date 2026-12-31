"""TEFAS fonları için web JSON'u üretir: TÜM fonlar liste düzeyinde, en büyük N fon ayrıntılı.

Çıktılar (web/public/data/):
  universe-funds.json   — tarayıcı/sıralama için özet satırlar (TÜM YAT + BYF fonları; kategori sıraları dahil)
  funds/<KOD>.json      — fon detayı (yalnız ``detail: true`` satırlar): getiriler, risk, kategori kıyası, fiyat serisi

İki katman (dosya bütçesi + TEFAS hız sınırı):
  * LİSTE: tek seferlik toplu çağrılar (getiri tablosu, büyüklük, ücret) HER koşuda tüm fonların satırını tazeler;
    fon başına istek gerekmez. Fiyat/günlük getiri/yatırımcı sayısı/oynaklık/maks. düşüş/Sharpe fon başına fiyat
    serisi ister → liste satırında ``null`` kalır (uydurulmaz).
  * AYRINTI: portföy büyüklüğüne göre ilk ``DETAIL_TOP_N`` fon için fon başına 2 istek (fiyat serisi + bilgi).
    En eskiden başlayarak, koşu başına istek/süre bütçesiyle döner; kademeli (atomik) yazılır; engelde durur ve
    o ana kadarki ilerleme korunur; alınamayan fon ``FAIL_BACKOFF_DAYS`` boyunca sıraya girmez (TEFAS koşunun sonunda
    sustuysa girer: hata fonun değildir).
    İlk N'den düşen fonun ayrıntısı yenilenmez; ``FUND_DETAIL_KEEP_HOURS`` dolana dek kalır, sonra ``detail`` kalkar.

Emeklilik fonları (EMK) kapsam dışıdır. BYF'ler (borsa yatırım fonları) için TEFAS büyüklük çağrısı satır
döndürmez → BYF satırlarında ``aum`` boştur ve ayrıntı sayfası yoktur. Portföy dağılımı yoktur (bkz. sources/tefas.py).
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .. import fund_clean
from ..config import get_logger
from ..freshness import FUND_DETAIL_KEEP_HOURS
from ..sources import tefas as T
from . import fund_series

log = get_logger(__name__)

DATA_DIR = Path(__file__).resolve().parents[3] / "web" / "public" / "data"
SOURCE = "TEFAS (Takasbank)"
#: Ayrıntı sayfası olan fon sayısı = portföy büyüklüğüne göre ilk N. Dosya bütçesi (web/scripts/export-tools.mjs budamadan sonra):
#: ölçülen fon başına 3 dosya (sayfa HTML + RSC + data/funds/<KOD>.json). Fon dışı taban 9.454 dosya; N=1000 → ~12.450 dosya,
#: uyarı eşiği 17.000 − 2.000 güvenlik payı = 15.000 çizgisinin ~2.500 altında (diğer PR'ların günlük/haftalık dosyaları için pay).
DETAIL_TOP_N = 1000
#: Koşu başına en çok kaç fonun ayrıntısı yenilenir (fon başına 2 istek) ve süre bütçesi (CI adımı 22 dk).
DEFAULT_MAX_DETAIL = 200
DEFAULT_BUDGET_SECONDS = 840.0
#: Yakalama: en yaşlı (ayrıntısı olan) fonun ayrıntısı bu kadar saati aşmışsa koşu başı sınır ``CATCHUP_FACTOR`` katına çıkar
#: (süre bütçesi yine geçerli). Neden: 1000 fon / 200 = hafta içi günde bir koşuyla tur ~8 gün (192 sa) sürer; sınır
#: ``FUND_DETAIL_STALE_HOURS`` (240 sa). Geciken/kaçan/kısmi bir koşu (TEFAS zaman aşımı, 12-10/11/12 Aralık) turu sınırın
#: üstüne taşıyordu ve kaçan işi hiçbir şey telafi etmiyordu.
CATCHUP_AFTER_HOURS = 168
CATCHUP_FACTOR = 2
CHECKPOINT_EVERY = 25
#: Üst üste bu kadar fon yanıt vermezse TEFAS takılmış sayılır, döngü durur (2026-12-15: 5 fon x ~193 sn = tüm bütçe).
MAX_CONSECUTIVE_FAILS = 3
#: Alınamayan fon bu kadar gün sıraya girmez. İstisna: koşunun SONUNDAKİ hata dizisi (TEFAS önce yanıt verdi, sonra koşu
#: bitene dek kimseye vermedi) fonun değil TEFAS'ın hatasıdır ve geri çekilme yazılmaz. Neden: susma anında sıradaki fonlar
#: tanım gereği en yaşlılardır; 24 Aralık 2026'da 169 saatlik 5 fon böyle iki gün bekletildi, hafta sonuyla 244 saate çıkıp
#: sağlık sınırını (240) aştı. Ölçüm: tests/test_funds_rotation_sim.py.
FAIL_BACKOFF_DAYS = 2
FUND_TYPES = ("YAT", "BYF")  # EMK (emeklilik) bilerek yok


def _write(path: Path, obj: Any) -> None:
    """Atomik yazım: yarım dosya (çökme/zaman aşımı) bırakmaz."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, path)


def _parse_ts(v: Any) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def select_top(rows: list[dict[str, Any]], sizes: dict[str, dict[str, float | None]], limit: int) -> list[dict[str, Any]]:
    """Portföy büyüklüğüne göre en büyük ``limit`` fon; büyüklüğü bilinmeyenler elenir."""
    limit = max(1, limit)
    ranked = sorted(rows, key=lambda r: -(sizes.get(r["code"], {}).get("aum") or 0))
    return [r for r in ranked if (sizes.get(r["code"], {}).get("aum") or 0) > 0][:limit]


def build_fund(
    base: dict[str, Any],
    prices: list[tuple[str, float]],
    info: dict[str, Any] | None,
    size: dict[str, float | None],
    fee: float | None,
    bench: dict[str, float],
    rank: tuple[int, int] | None,
    median_1y: float | None,
) -> dict[str, Any]:
    returns = dict(base["returns"])
    # TEFAS'ın bildirdiği getiri esastır; eksikse (yeni fon vb.) fiyat serisinden hesapla
    for key, days in (("1m", 30), ("3m", 91), ("6m", 182), ("1y", 365), ("3y", 1095), ("5y", 1826)):
        if returns.get(key) is None:
            returns[key] = T.period_return(prices, days)
    metrics = T.risk_metrics(prices, bench.get("deposit"))
    last_date, last_price = (prices[-1] if prices else (None, None))
    info = info or {}
    r1y = returns.get("1y")
    return {
        "code": base["code"],
        "name": base["name"],
        "category": base["category"],
        "risk": base["risk"],
        "updated_at": T.now_iso(),
        "as_of": last_date,
        "price": info.get("price") or last_price,
        "daily": info.get("daily"),
        "aum": info.get("aum") or size.get("aum"),
        "units": info.get("units") or size.get("units"),
        "investors": info.get("investors"),
        "market_share": info.get("market_share"),
        "fee": fee,
        "returns": returns,
        "real_1y": T.real_return(r1y, bench.get("cpi")),
        "usd_1y": T.real_return(r1y, bench.get("usd")),
        "metrics": metrics,
        "category_rank": {"rank": rank[0], "of": rank[1], "by": "1y"} if rank else None,
        "category_median_1y": median_1y,
        "tefas_category_rank": info.get("tefas_rank"),  # TEFAS'ın kendi sırası ({rank, of}); yoksa None
        "benchmarks": bench,
        "allocation": None,  # v1: JSON ucu yok (sayfa SSR + JS-challenge); arayüz bölümü gizler
        "prices": T.thin_series(prices),
        "source": SOURCE,
    }


#: Bir kategoride en az bu kadar fonun 1 yıllık getirisi yoksa medyan yazılmaz (web ``MIN_CATEGORY_FUNDS`` ile aynı).
MIN_CATEGORY_FUNDS = 3


def _category_medians(rows: list[dict[str, Any]], key: str = "1y") -> dict[str, float]:
    """Getiri tablosu satırlarından (``returns``) kategori medyanı. Yayınlanan medyan için ``clean_category_medians``."""
    import statistics

    by: dict[str, list[float]] = {}
    for r in rows:
        if r.get("tefas_open") is False:  # TEFAS'ta işlem görmeyen fon kategori medyanını etkilemez
            continue
        v = r["returns"].get(key)
        if v is not None:
            by.setdefault(r["category"], []).append(v)
    return {c: round(statistics.median(v), 2) for c, v in by.items() if len(v) >= MIN_CATEGORY_FUNDS}


def clean_view(
    rows: list[dict[str, Any]],
    detail_of: Any,
    series: dict[str, Any] | None,
) -> tuple[dict[str, float], dict[str, tuple[int, int]]]:
    """Yayınlanan kategori medyanı ve kategori sırası (1 yıl): web'in GÖSTERDİĞİ getirilerden, yani liste temizliğinden
    geçen satırlardan. Dönüş: ``(kategori → medyan, kod → (sıra, kaç fon arasında))``.

    ``rows``: liste satırları (``build_list_rows`` + ``apply_detail``). Fiyat serisi kırık fonun getirisi (sitede "—")
    medyana ve sıraya girmez, kendi sırası da olmaz; ayrıntıdan büyük ayrışan satır ayrıntıdaki getirisiyle girer (bkz.
    ``fund_clean``). Medyan ve sıra AYNI kümeden hesaplanır: "N fon arasında K." ile "medyanın altında/üstünde" çelişmez.
    Diğer ölçütler değişmedi: yalnız YAT; TEFAS'ta işlem görmeyen fon medyana girmez ama sıralanır; medyan için
    kategoride en az ``MIN_CATEGORY_FUNDS`` değer."""
    cleaned = fund_clean.clean_fund_rows(rows, fund_clean.build_cleanup(rows, detail_of, series))
    table = [{"code": r["code"], "category": r["category"], "tefas_open": r.get("tefas_open"), "returns": {"1y": r.get("r1y")}}
             for r in cleaned if r.get("fund_type", "YAT") == "YAT"]
    return _category_medians(table), T.rank_in_categories(table)


def clean_category_medians(rows: list[dict[str, Any]], detail_of: Any, series: dict[str, Any] | None) -> dict[str, float]:
    """``clean_view``'in medyan kısmı."""
    return clean_view(rows, detail_of, series)[0]


#: Satırdaki, fon başına fiyat serisi/bilgi çağrısından gelen (dönen) alanlar
DETAIL_FIELDS = ("price", "daily", "as_of", "investors", "vol", "mdd", "sharpe", "real_1y")


def summary_row(f: dict[str, Any]) -> dict[str, Any]:
    """Ayrıntılı fon (``build_fund``) → özet satır. ``detail_at`` = ayrıntının KENDİ zamanı."""
    r = f["returns"]
    return {
        "code": f["code"], "name": f["name"], "category": f["category"], "fund_type": f.get("fund_type", "YAT"),
        "tefas_open": f.get("tefas_open"), "risk": f["risk"], "price": f["price"],
        "daily": f["daily"], "aum": f["aum"], "investors": f["investors"], "fee": f["fee"], "as_of": f["as_of"],
        "r1m": r.get("1m"), "r3m": r.get("3m"), "r6m": r.get("6m"), "ytd": r.get("ytd"), "r1y": r.get("1y"),
        "r3y": r.get("3y"), "r5y": r.get("5y"), "real_1y": f["real_1y"], "vol": f["metrics"]["volatility"],
        "mdd": f["metrics"]["max_drawdown"], "sharpe": f["metrics"]["sharpe"],
        "rank": f["category_rank"]["rank"] if f["category_rank"] else None,
        "rank_of": f["category_rank"]["of"] if f["category_rank"] else None,
        "updated_at": f.get("updated_at"),  # satırın KENDİ veri zamanı (dosya damgası tüm satırlar için geçerli sayılmaz)
        "detail": True, "detail_at": f.get("updated_at"),
    }


def build_list_rows(
    tables: dict[str, list[dict[str, Any]]],
    sizes: dict[str, dict[str, float | None]],
    fees: dict[str, float | None],
    now_iso: str,
) -> list[dict[str, Any]]:
    """TOPLU çağrılardan TÜM fonların liste satırı (fon başına istek yok). ``tables``: {fon tipi: getiri tablosu}.

    Kategori sırası YAT tablosunun TÜMÜ üzerinden (yalnız yayınlananlar değil); ``rank_of`` = kategoride
    1 yıllık getirisi olan TÜM TEFAS fonlarının sayısı. Buradaki sıra ham tablodandır; ``run_funds`` yayınlamadan önce
    sırayı ve medyanı temizlenmiş getirilerden yeniden yazar (``clean_view``). BYF'nin büyüklük verisi yoktur (``aum`` boş) ve YAT
    kategorileriyle karıştırılmamak için BYF sıralanmaz. Fon başına gelen alanlar (fiyat, oynaklık…) ``None``."""
    ranks = T.rank_in_categories(tables.get("YAT", []))
    rows: dict[str, dict[str, Any]] = {}
    for ftype in FUND_TYPES:
        for t in tables.get(ftype, []):
            code = t["code"]
            if code in rows:  # aynı kod iki tipte: YAT kazanır
                continue
            size = sizes.get(code, {}) if ftype == "YAT" else {}
            aum = size.get("aum")
            rk = ranks.get(code) if ftype == "YAT" else None
            r = t["returns"]
            rows[code] = {
                "code": code, "name": t["name"], "category": t["category"], "fund_type": ftype, "tefas_open": t.get("tefas_open"), "risk": t["risk"],
                "price": None, "daily": None, "aum": aum if aum and aum > 0 else None, "investors": None,
                "fee": fees.get(code), "as_of": None,
                "r1m": r.get("1m"), "r3m": r.get("3m"), "r6m": r.get("6m"), "ytd": r.get("ytd"), "r1y": r.get("1y"),
                "r3y": r.get("3y"), "r5y": r.get("5y"), "real_1y": None, "vol": None, "mdd": None, "sharpe": None,
                "rank": rk[0] if rk else None, "rank_of": rk[1] if rk else None,
                "updated_at": now_iso, "detail": False, "detail_at": None,
            }
    return list(rows.values())


def top_detail_codes(rows: list[dict[str, Any]], n: int) -> list[str]:
    """Ayrıntı sayfası alacak fonlar: YAT, büyüklüğü bilinen, büyüklüğe göre ilk ``n`` (eşitlikte kod sırası)."""
    cand = [r for r in rows if r["fund_type"] == "YAT" and (r.get("aum") or 0) > 0]
    cand.sort(key=lambda r: (-(r["aum"] or 0), r["code"]))
    return [r["code"] for r in cand[:n]]


def in_fail_backoff(prev_row: dict[str, Any] | None, now: datetime) -> bool:
    d = _parse_ts((prev_row or {}).get("last_fail"))
    return d is not None and now - d < timedelta(days=FAIL_BACKOFF_DAYS)


def order_for_detail(
    top: list[str], detail_at: dict[str, str | None], prev_rows: dict[str, dict[str, Any]], now: datetime,
) -> tuple[list[str], list[str]]:
    """(en eskiden yeniye sıralı yenilenecek kodlar, geri çekilmedekiler). Ayrıntısı hiç olmayan en eskidir;
    eşitlikte büyük fon önce (``top`` sırası korunur)."""
    order = {c: i for i, c in enumerate(top)}
    cooling, keyed = [], []
    for c in top:
        if in_fail_backoff(prev_rows.get(c), now):
            cooling.append(c)
            continue
        keyed.append((detail_at.get(c) or "", order[c], c))
    keyed.sort()
    return [c for _s, _o, c in keyed], cooling


def apply_detail(row: dict[str, Any], detail: dict[str, Any] | None, now: datetime, top: set[str]) -> dict[str, Any]:
    """Liste satırına en son ayrıntı dosyasının alanlarını işler (dönen alanlar kendi ``detail_at``'larıyla).

    Ayrıntı geçerli: ilk N'de VEYA ``FUND_DETAIL_KEEP_HOURS`` içinde. ``real_1y`` güncel 1Y getiri ve ayrıntıdaki
    TÜFE ile yeniden hesaplanır (liste getirisi taze, TÜFE ayrıntıdan)."""
    out = dict(row)
    at = _parse_ts((detail or {}).get("updated_at")) if detail else None
    valid = detail is not None and at is not None and (row["code"] in top or now - at <= timedelta(hours=FUND_DETAIL_KEEP_HOURS))
    if not valid or detail is None:
        out.update({k: None for k in DETAIL_FIELDS}, detail=False, detail_at=None)
        return out
    m = detail.get("metrics") or {}
    out.update(
        price=detail.get("price"), daily=detail.get("daily"), as_of=detail.get("as_of"), investors=detail.get("investors"),
        vol=m.get("volatility"), mdd=m.get("max_drawdown"), sharpe=m.get("sharpe"),
        real_1y=T.real_return(row.get("r1y"), (detail.get("benchmarks") or {}).get("cpi")),
        detail=True, detail_at=detail.get("updated_at"),
    )
    return out


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _load_details(codes: set[str], data_dir: Path) -> dict[str, dict[str, Any]]:
    out = {}
    for c in codes:
        d = _read_json(data_dir / "funds" / f"{c}.json")
        if isinstance(d, dict) and d.get("updated_at"):
            out[c] = d
    return out


def _write_universe(rows: list[dict[str, Any]], medians: dict[str, float], top_n: int, data_dir: Path, now_iso: str) -> None:
    ordered = sorted(rows, key=lambda r: (-(r.get("aum") or 0), r["code"]))
    by_type: dict[str, int] = {}
    for r in ordered:
        by_type[r["fund_type"]] = by_type.get(r["fund_type"], 0) + 1
    _write(data_dir / "universe-funds.json", {
        "updated_at": now_iso,
        "source": SOURCE,
        "count": len(ordered),
        "count_by_type": by_type,
        "detail_count": sum(1 for r in ordered if r.get("detail")),
        "detail_top_n": top_n,
        "category_median_1y": medians,
        "funds": ordered,
    })


class RunReport:
    def __init__(self) -> None:
        self.list_rows = 0
        self.refreshed: list[str] = []
        self.failed: list[str] = []
        self.skipped: list[str] = []
        self.cooling: list[str] = []
        self.dropped: list[str] = []
        self.blocked: str | None = None
        self.catchup = False
        self.planned = 0
        self.requests = 0
        self.seconds = 0.0


last_report = RunReport()


def run_funds(
    limit: int = DEFAULT_MAX_DETAIL,
    codes: list[str] | None = None,
    min_interval: float = 0.4,
    top_n: int | None = None,
    budget_seconds: float | None = None,
    client: T.TefasClient | None = None,
    data_dir: Path | None = None,
    now: datetime | None = None,
) -> int:
    """Liste satırlarını yeniler (tüm fonlar) ve ayrıntıyı bütçeyle döndürür. ``limit`` = koşu başına en çok kaç
    fonun AYRINTISI yenilenir (CI ``funds --limit 200`` bu anlama gelir). ``codes`` verilirse yalnız onların ayrıntısı
    (süre bütçesi yok). Dönüş: yazılan liste satırı sayısı; toplu çağrılar alınamadıysa 0 (hiçbir dosyaya dokunulmaz)."""
    global last_report
    top_n = top_n or DETAIL_TOP_N
    t0 = time.monotonic()
    d = data_dir or DATA_DIR
    now = now or datetime.now(timezone.utc)
    now_iso = now.astimezone().isoformat(timespec="seconds")
    report = last_report = RunReport()
    client = client or T.TefasClient(min_interval=min_interval)
    if budget_seconds is None and not codes:
        budget_seconds = DEFAULT_BUDGET_SECONDS
    deadline = t0 + budget_seconds if budget_seconds else None

    prev_doc = _read_json(d / "universe-funds.json")
    prev_rows: dict[str, dict[str, Any]] = {r["code"]: r for r in (prev_doc or {}).get("funds", []) if isinstance(r, dict) and r.get("code")}

    # ---- 1) toplu çağrılar: biri engellenirse HİÇBİR dosyaya dokunulmaz (yarım/eksik liste yayınlanmaz)
    tables: dict[str, list[dict[str, Any]]] = {}
    try:
        tables["YAT"] = T.fetch_return_table(client, "YAT")
        if not tables["YAT"]:
            log.error("TEFAS getiri tablosu boş")
            return 0
        sizes = T.fetch_sizes(client, "YAT")
        # "Veri yok" anlamındaki sıfırlar sıraya, medyana ve satırlara girmeden silinir. BYF'ye uygulanmaz: TEFAS
        # BYF için büyüklük vermez, yani ikinci kanıt yoktur.
        tables["YAT"] = T.drop_empty_returns(tables["YAT"], sizes)
        try:
            fees = T.fetch_fees(client, "YAT")
        except T.TefasBlocked:
            raise
        except T.TefasError as exc:  # zorunlu değil: eski ücretler korunur
            log.warning("Yönetim ücreti alınamadı: %s", exc)
            fees = {c: r.get("fee") for c, r in prev_rows.items()}
        byf_ok = True
        try:
            tables["BYF"] = T.fetch_return_table(client, "BYF")
            byf_fees = T.fetch_fees(client, "BYF")
            fees = {**byf_fees, **fees}
        except T.TefasBlocked:
            raise
        except T.TefasError as exc:
            byf_ok = False
            log.warning("BYF listesi alınamadı, önceki BYF satırları bayat işaretle korunuyor: %s", exc)
    except T.TefasBlocked as exc:
        report.blocked = str(exc)
        log.error("TEFAS engeli (toplu çağrı), hiçbir dosya değiştirilmedi: %s", exc)
        return 0

    rows = build_list_rows(tables, sizes, fees, now_iso)
    if not byf_ok:
        rows += [{**r, "stale": True} for c, r in prev_rows.items() if r.get("fund_type") == "BYF"]
    top = top_detail_codes(rows, top_n)
    top_set = set(top)
    by_code = {r["code"]: r for r in rows}
    wanted = {c.upper() for c in codes} if codes else None

    # ---- 2) ayrıntı dosyalarını satırlara işle; düşenleri/evrenden çıkanları temizle
    details = _load_details(set(by_code) | {c for c in prev_rows if (d / "funds" / f"{c}.json").exists()}, d)
    detail_at = {c: dd.get("updated_at") for c, dd in details.items()}
    merged: dict[str, dict[str, Any]] = {}
    for c, r in by_code.items():
        row = apply_detail(r, details.get(c), now, top_set)
        if (prev := prev_rows.get(c)) and prev.get("last_fail"):
            row["last_fail"] = prev["last_fail"]
        merged[c] = row
    for c in details:
        if c not in merged or not merged[c]["detail"]:
            f = d / "funds" / f"{c}.json"
            if f.exists():
                f.unlink()  # fon evrenden çıktı ya da ilk N'den düşüp süresi doldu: dosya bütçesi + bayat veri
                report.dropped.append(c)
    report.list_rows = len(merged)

    medians: dict[str, float] = {}
    ranks: dict[str, tuple[int, int]] = {}

    def refresh_clean() -> None:
        """Medyanı ve kategori sıralarını temiz satırlardan yeniden kurar, sıraları satırlara yazar.
        Web derlemede AYNI dosyaları okur (evren satırları + funds/<KOD>.json + funds-series.json) ve aynı temizliği uygular."""
        nonlocal medians, ranks
        medians, ranks = clean_view(list(merged.values()), lambda c: _read_json(d / "funds" / f"{c}.json"),
                                    _read_json(d / fund_series.SERIES_FILE))
        for c, row in merged.items():
            if row.get("fund_type") != "YAT":
                continue
            rk = ranks.get(c) or (None, None)
            for target in (row, by_code.get(c)):  # by_code: ayrıntısı yenilenen fonun satırı ondan yeniden kurulur
                if target is not None:
                    target["rank"], target["rank_of"] = rk

    refresh_clean()

    def checkpoint() -> None:
        _write_universe(list(merged.values()), medians, top_n, d, now_iso)

    checkpoint()  # liste tazeliği ayrıntı döngüsünden ÖNCE kalıcı

    # ---- 3) ayrıntı dönüşü
    if wanted:
        todo = [c for c in sorted(wanted) if c in by_code]
        cooling: list[str] = []
    else:
        todo, cooling = order_for_detail(top, detail_at, prev_rows, now)
    report.cooling = cooling
    eff_limit = limit
    if not wanted and limit > 0:
        ages = [(now - at).total_seconds() / 3600 for c in top if (at := _parse_ts(detail_at.get(c))) is not None]
        if ages and max(ages) > CATCHUP_AFTER_HOURS:
            eff_limit = limit * CATCHUP_FACTOR
            report.catchup = True
            print(f"Fon ayrıntı yakalama: en yaşlı ayrıntı {max(ages):.0f} saat (eşik {CATCHUP_AFTER_HOURS}); bu koşuda sınır {limit} → {eff_limit}.")
    todo = todo[: max(0, eff_limit)] if not wanted else todo
    report.skipped = [c for c in (top if not wanted else []) if c not in todo and c not in cooling]
    report.planned = len(todo)
    if todo:
        bench: dict[str, float] = {}
        try:
            bench = T.fetch_benchmarks(client, todo[0])
            report.requests += 1
        except T.TefasBlocked as exc:
            report.blocked = str(exc)
            log.error("TEFAS engeli (kıyas), ayrıntı yenilemesi atlandı: %s", exc)
            todo = []
        except T.TefasError as exc:
            log.warning("Kıyas getirileri alınamadı, önceki ayrıntıdan alınacak: %s", exc)
        if todo and not bench:
            bench = next(((dd.get("benchmarks") or {}) for dd in details.values() if dd.get("benchmarks")), {})
    since_ckpt = 0
    consecutive_fails = 0
    unanswered: list[str] = []  # TEFAS'ın son yanıtından beri zaman aşımına düşen fonlar
    for i, code in enumerate(todo, 1):
        if deadline is not None and time.monotonic() >= deadline:
            report.skipped.extend(todo[i - 1:])
            log.warning("Süre bütçesi doldu; kalan %d fonun ayrıntısı sonraki koşuya.", len(todo) - i + 1)
            break
        base = next((t for ft in FUND_TYPES for t in tables.get(ft, []) if t["code"] == code), None)
        try:
            prices = T.fetch_prices(client, code)
            info = T.fetch_fund_info(client, code)
            report.requests += 2
            fund = build_fund(base, prices, info, sizes.get(code, {}), fees.get(code), bench,
                              ranks.get(code),
                              medians.get(base["category"]))
        except T.TefasBlocked as exc:
            report.blocked = str(exc)
            report.skipped.extend(todo[i - 1:])
            log.error("TEFAS engeli, kalan fonlar atlandı (%d/%d): %s", i, len(todo), exc)
            break
        except T.TefasError as exc:
            log.warning("Fon atlandı %s: %s", code, exc)
            report.failed.append(code)
            merged[code]["last_fail"] = now_iso
            consecutive_fails += 1
            unanswered.append(code)
            if consecutive_fails >= MAX_CONSECUTIVE_FAILS:
                report.blocked = f"TEFAS üst üste {consecutive_fails} fonda yanıt vermedi"
                report.skipped.extend(todo[i:])
                log.error("%s; döngü durduruldu, ilerleme korundu (%d/%d).", report.blocked, i, len(todo))
                break
            continue
        if not fund["prices"]:
            log.warning("Fiyat serisi yok, atlandı: %s", code)
            report.failed.append(code)
            merged[code]["last_fail"] = now_iso
            unanswered.clear()  # TEFAS yanıt verdi (boş seri): öncekilerin hatası kendilerine ait
            continue
        consecutive_fails = 0
        unanswered.clear()
        fund["fund_type"] = by_code[code]["fund_type"]
        fund["updated_at"] = now_iso
        _write(d / "funds" / f"{code}.json", fund)
        report.refreshed.append(code)
        row = apply_detail(by_code[code], fund, now, top_set)
        merged[code] = row
        since_ckpt += 1
        if since_ckpt >= CHECKPOINT_EVERY:
            checkpoint()
            since_ckpt = 0
            log.info("Fon ayrıntı ilerleme: %d/%d", i, len(todo))
    if unanswered and report.refreshed:
        # Bu koşuda TEFAS yanıt verdi, sonra sustu: sondaki fonlar geri çekilmeye alınmaz, sonraki koşu onlardan başlar.
        # Hiçbir fon yanıt almadıysa (ayırt edilemez) geri çekilme kalır: hep alınamayan fonlar sırayı kilitlemesin.
        for code in unanswered:
            merged[code].pop("last_fail", None)
        log.warning("TEFAS koşunun sonunda sustu; %d fon geri çekilmeye alınmadı, sonraki koşuda yeniden denenecek.", len(unanswered))
    checkpoint()
    # ---- 4) aylık seri (büyüklük / pay / tahmini akış / yatırımcı geçmişi): engel varsa dokunulmaz
    if report.blocked is None:
        try:
            st = fund_series.refresh_series(client, d, list(merged.values()), now.date(), sizes, _write)
            log.info("Fon serisi: %d fon, %d akışlı, %d istek", st["funds"], st["with_flow"], st["requests"])
        except T.TefasError as exc:  # seri zorunlu değil; önceki dosya korunur
            log.warning("Fon serisi yazılamadı: %s", exc)
    # Bu koşuda yazılan ayrıntı dosyaları ve aylık seri yeni bir kırılma/ayrışma getirmiş olabilir: evren dosyasındaki
    # medyan ve sıralar koşunun SONUNDAKİ dosyalara göre yazılır (web derlemesi de o dosyaları okur).
    refresh_clean()
    checkpoint()
    report.seconds = time.monotonic() - t0
    _print_summary(report, len(top), sum(1 for r in merged.values() if r.get("detail")))
    log.info("Fon listesi yazıldı: %d satır; ayrıntı yenilenen: %d", len(merged), len(report.refreshed))
    return len(merged)


def _print_summary(r: RunReport, top_n: int, with_detail: int) -> None:
    print(f"Fon özeti: {r.list_rows} satır (liste), {with_detail} ayrıntılı (ilk {top_n} hedef); bu koşuda {len(r.refreshed)} ayrıntı yenilendi, "
          f"{len(r.failed)} başarısız, {len(r.cooling)} geri çekilmede, {len(r.skipped)} bütçe/engel nedeniyle sonraya, "
          f"{len(r.dropped)} ayrıntı dosyası silindi; {r.requests} fon-başı istek, {r.seconds:.0f} sn.")
    short = r.planned - len(r.refreshed) - len(r.failed)
    if short > 0:  # bütçe/engel yüzünden planlanan ayrıntı yapılamadı: Actions özetinde uyarı olarak görünsün (sessiz kalmasın)
        print(f"::warning title=Fon ayrıntı yenilemesi eksik kaldı::{r.planned} fondan {len(r.refreshed)} yenilendi, {len(r.failed)} başarısız, "
              f"{short} fon süre bütçesi/TEFAS engeli yüzünden yapılamadı; sonraki koşu en yaşlıdan devam eder.")
    if r.blocked:
        print(f"UYARI: TEFAS engeli/429 — ayrıntı yenilemesi durduruldu (ilerleme korundu): {r.blocked}")
