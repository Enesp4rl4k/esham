"""Haftalık ve aylık TEFAS fon raporları — içerik tamamen VERİDEN, kodla üretilir (LLM yok).

Veri: ``web/public/data/universe-funds.json`` + ``funds/<KOD>.json`` (fon işi, en büyük 200 fon) ve
``funds-history/<tarih>.json`` (pay adedi anlık görüntüleri). Kurallar:

- Getiri iki TARİHLİ fiyattan hesaplanır: dönemin son işlem günü fiyatı / dönemden önceki son işlem günü
  fiyatı. İşlem günleri satır sayısıyla değil TARİHLE bulunur (tatil, eksik gün). Başlangıç ya da bitiş
  fiyatı olmayan fon dışarıda bırakılır ve "verisi eksik" satırında sayılır.
- Veri dönemin sonuna ulaşmıyorsa (bayat) ya da fonların %60'ından azının iki fiyatı varsa rapor yazılmaz
  (``None``): yapay/eksik veriyle rapor basılmaz.
- Net giriş-çıkış ve yatırımcı değişimi yalnız dönem başı ve sonu için günlük anlık görüntü varsa yazılır.
- Aylık kıyas (mevduat, TÜFE, dolar, altın, BIST 100) bölümü yoktur: fon dosyalarındaki kıyas getirileri
  12 aylık dönem içindir, ay ile eşleşmez.
"""
from __future__ import annotations

import json
import statistics
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from ..config import get_logger, settings
from ..formatting import TR_TZ, is_number, tr_date, tr_money, tr_number, tr_pct
from .fund_history import load_snapshots

log = get_logger(__name__)

DATA_DIR = Path(__file__).resolve().parents[3] / "web" / "public" / "data"
SOURCE = "TEFAS (Takasbank)"
MIN_COVERAGE = 0.60  # iki fiyatı da olan fon payı bunun altındaysa rapor iptal
TRADING_DAY_SHARE = 0.50  # bir tarihin işlem günü sayılması için fiyat bildiren fon payı
MAX_DATA_AGE_DAYS = 7  # fon verisinin üretiminden bu yana en çok geçen gün (rapor anına göre)
MIN_CATEGORY_FUNDS = 3
TOP_N = 10
CATEGORY = "fon"
TAG_WEEKLY = "fon-haftalik"
TAG_MONTHLY = "fon-aylik"

_AYLAR = ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık")

DISCLAIMER = (
    "Geçmiş getiri gelecekteki getirinin garantisi değildir; fon birim değeri düşebilir. Bu rapor yalnızca "
    "genel bilgilendirme amaçlıdır, yatırım tavsiyesi değildir."
)


def long_date(d: date) -> str:
    return f"{d.day} {_AYLAR[d.month - 1]} {d.year}"


def _iso(d: str) -> date:
    return date.fromisoformat(d)


# ------------------------------------------------------------------ dönem
@dataclass(frozen=True)
class Period:
    kind: str  # weekly | monthly
    start: date  # dönemin ilk takvim günü
    end: date  # dönemin son takvim günü
    label: str  # "30 Kasım – 4 Aralık 2026 haftası" / "Kasım 2026"


def weekly_period(ref: date) -> Period:
    """``ref``'i içeren Pazartesi–Pazar haftası."""
    monday = ref - timedelta(days=ref.weekday())
    return Period("weekly", monday, monday + timedelta(days=6), "")


def monthly_period(year: int, month: int) -> Period:
    first = date(year, month, 1)
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    return Period("monthly", first, nxt - timedelta(days=1), f"{_AYLAR[month - 1]} {year}")


def default_weekly_ref(today: date) -> date:
    """Bugünden ÖNCEKİ son Cuma (Cumartesi koşusu → dünkü Cuma; Cuma koşusu → bir önceki hafta)."""
    delta = (today.weekday() - 4) % 7
    return today - timedelta(days=delta or 7)


def default_month(today: date) -> tuple[int, int]:
    first = today.replace(day=1)
    prev = first - timedelta(days=1)
    return prev.year, prev.month


# ------------------------------------------------------------------ veri
@dataclass
class FundData:
    updated_at: datetime | None
    funds: list[dict[str, Any]]  # universe-funds.json satırları
    prices: dict[str, dict[str, float]]  # kod -> {tarih: fiyat}


def load_fund_data(data_dir: Path) -> FundData | None:
    """Evren ve fon dosyaları; evren yoksa/boşsa None. Fon dosyası olmayan fonun fiyat serisi boştur."""
    try:
        uni = json.loads((data_dir / "universe-funds.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    funds = [f for f in uni.get("funds", []) if f.get("code")]
    if not funds:
        return None
    try:
        updated = datetime.fromisoformat(str(uni.get("updated_at")))
        if updated.tzinfo is None:
            updated = updated.replace(tzinfo=TR_TZ)
    except ValueError:
        updated = None
    prices: dict[str, dict[str, float]] = {}
    for f in funds:
        try:
            doc = json.loads((data_dir / "funds" / f"{f['code']}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        series = {str(d): float(p) for d, p in (doc.get("prices") or []) if is_number(p) and float(p) > 0}
        if series:
            prices[f["code"]] = series
    return FundData(updated, funds, prices)


def trading_dates(prices: dict[str, dict[str, float]], share: float = TRADING_DAY_SHARE) -> list[str]:
    """Fiyat serisi olan fonların en az ``share`` kadarının fiyat bildirdiği tarihler (sıralı)."""
    if not prices:
        return []
    count = Counter(d for series in prices.values() for d in series)
    need = share * len(prices)
    return sorted(d for d, n in count.items() if n >= need)


def resolve_dates(period: Period, tdates: list[str]) -> tuple[str, str] | None:
    """(başlangıç, bitiş) işlem günü: bitiş = dönem içindeki son işlem günü, başlangıç = dönemden ÖNCEKİ son
    işlem günü. Dönemde işlem günü yoksa ya da öncesi bilinmiyorsa None."""
    inside = [d for d in tdates if period.start.isoformat() <= d <= period.end.isoformat()]
    before = [d for d in tdates if d < period.start.isoformat()]
    if not inside or not before:
        return None
    return before[-1], inside[-1]


def _last_weekday(d: date) -> date:
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def is_fresh(period: Period, tdates: list[str], updated_at: datetime | None, now: datetime) -> bool:
    """Veri dönemin sonuna ulaşıyor mu? Son hafta içi gün için fiyat yoksa ancak veri o günden SONRA üretilmiş
    ve yine de yeni fiyat çıkmamışsa (resmî tatil) sayılır; aksi halde bayattır.

    Ayrıca veri üretimi rapor anından ``MAX_DATA_AGE_DAYS`` günden eskiyse bayattır."""
    if not tdates:
        return False
    if updated_at is not None and (now - updated_at) > timedelta(days=MAX_DATA_AGE_DAYS):
        return False
    expected = _last_weekday(period.end)
    if _iso(tdates[-1]) >= expected:
        return True
    return updated_at is not None and updated_at.astimezone(TR_TZ).date() > expected


# ------------------------------------------------------------------ hesap
@dataclass
class Row:
    code: str
    name: str
    category: str
    aum: float | None
    aum_as_of: str | None
    ret: float  # yüzde


@dataclass
class Flow:
    code: str
    name: str
    delta_units: float
    flow_tl: float
    delta_investors: int | None


def compute_returns(data: FundData, start: str, end: str) -> tuple[list[Row], list[str]]:
    """İki tarihli fiyattan getiri; ikisi de olmayan fon ``missing`` kodlarına gider."""
    rows: list[Row] = []
    missing: list[str] = []
    for f in data.funds:
        series = data.prices.get(f["code"], {})
        p0, p1 = series.get(start), series.get(end)
        if p0 is None or p1 is None:
            missing.append(f["code"])
            continue
        rows.append(Row(f["code"], str(f.get("name") or f["code"]).strip(), str(f.get("category") or "Diğer"),
                        f.get("aum") if is_number(f.get("aum")) else None, f.get("as_of"), (p1 / p0 - 1) * 100))
    return rows, sorted(missing)


def compute_flows(rows: list[Row], prices: dict[str, dict[str, float]], snaps: dict[tuple[str, str], dict[str, Any]],
                  start: str, end: str) -> list[Flow]:
    """Net giriş-çıkış = pay adedi değişimi × dönem sonu fiyatı; yalnız iki tarihli görüntü de varsa."""
    out: list[Flow] = []
    for r in rows:
        a, b = snaps.get((r.code, start)), snaps.get((r.code, end))
        price = prices.get(r.code, {}).get(end)
        if not a or not b or price is None or not is_number(a.get("units")) or not is_number(b.get("units")):
            continue
        d_units = float(b["units"]) - float(a["units"])
        d_inv = int(b["investors"]) - int(a["investors"]) if is_number(a.get("investors")) and is_number(b.get("investors")) else None
        out.append(Flow(r.code, r.name, d_units, d_units * price, d_inv))
    return out


# ------------------------------------------------------------------ biçim
def _cell(text: str) -> str:
    return str(text).replace("|", "/").replace("\n", " ").strip()


def _link(code: str) -> str:
    return f"[{code}](/fon/{code})"


def _table(header: list[str], body: list[list[str]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "| " + " | ".join("---" for _ in header) + " |"]
    lines += ["| " + " | ".join(_cell(c) if not c.startswith("[") else c for c in r) + " |" for r in body]
    return "\n".join(lines)


def _pct(v: float) -> str:
    return tr_pct(v)


def _signed_money(v: float) -> str:
    sign = "+" if v > 0 else ("-" if v < 0 else "")
    return sign + tr_money(abs(v))


def _signed_int(v: int) -> str:
    sign = "+" if v > 0 else ("-" if v < 0 else "")
    return sign + tr_number(abs(v), 0)


def _category_section(rows: list[Row]) -> str | None:
    by: dict[str, list[Row]] = {}
    for r in rows:
        by.setdefault(r.category, []).append(r)
    items = [(c, rs) for c, rs in by.items() if len(rs) >= MIN_CATEGORY_FUNDS]
    if not items:
        return None
    items.sort(key=lambda it: (-len(it[1]), it[0]))
    body = []
    for cat, rs in items:
        best = max(rs, key=lambda r: (r.ret, r.code))
        worst = min(rs, key=lambda r: (r.ret, r.code))
        body.append([
            cat, str(len(rs)), _pct(statistics.median(r.ret for r in rs)),
            f"{_link(best.code)} {_cell(best.name)} ({_pct(best.ret)})",
            f"{_link(worst.code)} {_cell(worst.name)} ({_pct(worst.ret)})",
        ])
    table = _table(["Kategori", "Fon sayısı", "Medyan getiri", "En yüksek getirili fon", "En düşük getirili fon"], body)
    return (
        "## Kategori özeti\n\n"
        f"Yalnızca getirisi hesaplanan en az {MIN_CATEGORY_FUNDS} fonlu kategoriler gösterilir; kategoriler fon sayısına göre sıralıdır.\n\n"
        + table
    )


def _ranking_section(rows: list[Row], aum_date: str | None) -> str | None:
    n = min(TOP_N, len(rows) // 2)
    if n < 1:
        return None
    ordered = sorted(rows, key=lambda r: (-r.ret, r.code))
    size_head = f"Büyüklük ({tr_date(_iso(aum_date))})" if aum_date else "Büyüklük"

    def block(items: list[Row]) -> str:
        body = [[str(i), _link(r.code), r.name, r.category, _pct(r.ret), tr_money(r.aum) if r.aum is not None else "veri yok"]
                for i, r in enumerate(items, 1)]
        return _table(["Sıra", "Fon", "Ad", "Kategori", "Dönem getirisi", size_head], body)

    return (
        f"## Dönem getirisi en yüksek {n} fon\n\n" + block(ordered[:n])
        + f"\n\n## Dönem getirisi en düşük {n} fon\n\n" + block(sorted(ordered[-n:], key=lambda r: (r.ret, r.code)))
    )


def _flow_section(flows: list[Flow], total: int, start: str, end: str, have_any: bool) -> tuple[str | None, str]:
    """(bölüm, notu). Bölüm yoksa not, bölümün neden olmadığını söyler."""
    if total == 0 or len(flows) / total < MIN_COVERAGE:
        why = (
            f"{tr_date(_iso(start))} ve {tr_date(_iso(end))} tarihli pay adedi kaydı bulunan fon sayısı {len(flows)}/{total}; "
            if have_any else "Pay adedi geçmişi henüz birikmedi; "
        )
        return None, f"Net giriş-çıkış ve yatırımcı değişimi bölümü bu raporda yok: {why}bölüm, iki tarih için de yeterli kayıt olduğunda yayınlanır."
    n = TOP_N
    ordered = sorted(flows, key=lambda f: (-f.flow_tl, f.code))
    inflows = [f for f in ordered if f.flow_tl > 0][:n]
    outflows = sorted((f for f in ordered if f.flow_tl < 0), key=lambda f: (f.flow_tl, f.code))[:n]

    def block(items: list[Flow]) -> str:
        body = [[_link(f.code), f.name, _signed_money(f.flow_tl), _signed_int(int(round(f.delta_units))),
                 _signed_int(f.delta_investors) if f.delta_investors is not None else "veri yok"] for f in items]
        return _table(["Fon", "Ad", "Net giriş-çıkış", "Pay adedi değişimi", "Yatırımcı sayısı değişimi"], body)

    text = (
        "## Net giriş ve çıkış\n\n"
        f"Net giriş-çıkış, pay adedinin {tr_date(_iso(start))} ile {tr_date(_iso(end))} arasındaki değişiminin "
        f"{tr_date(_iso(end))} birim fiyatıyla çarpımıdır; TEFAS'ın bildirdiği bir para akışı değil, pay adedinden "
        f"hesaplanan büyüklüktür. Hesaplanabilen fon sayısı: {len(flows)}/{total}.\n\n"
    )
    if inflows:
        text += f"### Net girişi en yüksek {len(inflows)} fon\n\n" + block(inflows) + "\n\n"
    if outflows:
        text += f"### Net çıkışı en yüksek {len(outflows)} fon\n\n" + block(outflows) + "\n\n"
    text = text.rstrip()
    return text, ""


# ------------------------------------------------------------------ rapor
@dataclass
class Report:
    kind: str
    title: str
    summary: str
    body: str
    slug_base: str
    tags: list[str]
    start: str
    end: str
    stats: dict[str, Any] = field(default_factory=dict)


def build_report(period: Period, data: FundData, snaps: dict[tuple[str, str], dict[str, Any]], now: datetime) -> Report | None:
    """Raporu üretir; veri bayat/eksikse None (neden loglanır)."""
    tdates = trading_dates(data.prices)
    dates = resolve_dates(period, tdates)
    if dates is None:
        log.error("Fon raporu: %s–%s döneminde işlem günü ya da önceki işlem günü yok; rapor iptal.", period.start, period.end)
        return None
    if not is_fresh(period, tdates, data.updated_at, now):
        log.error("Fon verisi dönem sonuna ulaşmıyor ya da eski (son tarih %s); rapor iptal.", tdates[-1] if tdates else None)
        return None
    start, end = dates
    rows, missing = compute_returns(data, start, end)
    total = len(data.funds)
    if total == 0 or len(rows) / total < MIN_COVERAGE:
        log.error("Fon raporu: iki fiyatı da olan fon %d/%d (< %%%d); rapor iptal.", len(rows), total, round(MIN_COVERAGE * 100))
        return None

    d0, d1 = _iso(start), _iso(end)
    first_in = next(d for d in tdates if d >= period.start.isoformat())
    if period.kind == "weekly":
        f_day = _iso(first_in)
        if f_day.year != d1.year:
            label = f"{long_date(f_day)} – {long_date(d1)} haftası"
        elif f_day.month != d1.month:
            label = f"{f_day.day} {_AYLAR[f_day.month - 1]} – {long_date(d1)} haftası"
        else:
            label = f"{f_day.day} – {long_date(d1)} haftası"
        title = f"Haftalık Fon Raporu — {label}"
        slug_base, tag = f"fon-haftalik-{end}", TAG_WEEKLY
    else:
        label = period.label
        title = f"Aylık Fon Raporu — {label}"
        slug_base, tag = f"fon-aylik-{period.start.year}-{period.start.month:02d}", TAG_MONTHLY

    ordered = sorted(rows, key=lambda r: (-r.ret, r.code))
    median_all = statistics.median(r.ret for r in rows)
    best, worst = ordered[0], ordered[-1]
    aum_dates = Counter(r.aum_as_of for r in rows if r.aum_as_of)
    aum_date = aum_dates.most_common(1)[0][0] if aum_dates else None

    summary = (
        f"{label}: TEFAS'taki en büyük {total} fondan {len(rows)}'inin dönem getirisi hesaplandı "
        f"({tr_date(d0)} - {tr_date(d1)} kapanış fiyatları); medyan getiri {_pct(median_all)}. "
        f"En yüksek getiri {best.code} ({_pct(best.ret)}), en düşük getiri {worst.code} ({_pct(worst.ret)})."
    )

    header = (
        f"## Dönem ve veri\n\n"
        f"- Dönem: {tr_date(period.start)} – {tr_date(period.end)}; dönemin ilk işlem günü {tr_date(_iso(first_in))}, son işlem günü {tr_date(d1)}.\n"
        f"- Getiri: {tr_date(d0)} (dönemden önceki son işlem günü) kapanış fiyatından {tr_date(d1)} kapanış fiyatına değişim.\n"
        f"- Veri tarihi: {tr_date(d1)}. Kaynak: {SOURCE}.\n"
        f"- Kapsam: portföy büyüklüğüne göre en büyük {total} fon; getirisi hesaplanan: {len(rows)}. "
        f"Tüm fonların medyan getirisi {_pct(median_all)} (kategoriler karışık).\n"
    )
    if missing:
        shown = f" ({', '.join(missing)})" if len(missing) <= 10 else ""
        header += f"- Verisi eksik: {len(missing)} fon{shown}; dönem başı ya da sonu fiyatı olmadığı için hesaba katılmadı.\n"

    sections = [header]
    for sec in (_category_section(rows), _ranking_section(rows, aum_date)):
        if sec:
            sections.append(sec)

    snap_dates = {d for (_, d) in snaps}
    flows = compute_flows(rows, data.prices, snaps, start, end)
    flow_md, flow_note = _flow_section(flows, len(rows), start, end, bool(snap_dates & {start, end}))
    if flow_md:
        sections.append(flow_md)

    method = [
        "## Yöntem ve sınırlar",
        "",
        f"- Getiri = dönem sonu birim fiyatı / dönem başı birim fiyatı - 1. İşlem günü, fonların en az yarısının fiyat bildirdiği tarihtir; "
        "tatil ve eksik günler tarihe göre belirlenir. Birim fiyat, yönetim ücreti ve fon giderleri düşüldükten sonra açıklandığından ücretler "
        "getiriye zaten yansımıştır; vergi ve stopaj hesaba katılmamıştır.",
        f"- Yalnızca portföy büyüklüğüne göre en büyük {total} fon kapsanır; TEFAS'taki tüm fonları temsil etmez. Kategoriler TEFAS fon türü tanımıdır.",
        f"- Büyüklük, fonun son veri tarihindeki ({tr_date(_iso(aum_date)) if aum_date else 'tarihi yok'}) portföy değeridir.",
    ]
    if period.kind == "monthly":
        method.append(
            "- Mevduat, TÜFE, dolar, altın ve BIST 100 kıyası bu raporda yok: fon dosyalarındaki kıyas getirileri 12 aylık dönem içindir, "
            "takvim ayıyla eşleşmediği için aylık kıyas yapılmadı."
        )
    if flow_note:
        method.append(f"- {flow_note}")
    method += ["", f"{DISCLAIMER} Veriler gecikmeli olabilir; resmî değerler için tefas.gov.tr esastır."]
    sections.append("\n".join(method))

    return Report(period.kind, title, summary, "\n\n".join(sections), slug_base, ["Fon Raporu", "TEFAS", tag], start, end,
                  {"covered": len(rows), "total": total, "missing": len(missing), "median": median_all,
                   "flows": len(flows), "aum_date": aum_date})


# ------------------------------------------------------------------ yayın
def _existing_period_report(content_dir: Path, slug_base: str) -> Path | None:
    for path in content_dir.glob(f"*-{slug_base}.json"):
        return path
    return None


def _card(report: Report, rows_label: str):
    try:
        from ..publishing.cards import CardGenerator, CardSpec
        from ..sentences import safe_truncate

        spec = CardSpec(category=CATEGORY, kicker=rows_label, headline=safe_truncate(report.summary, 120),
                        stat_value=tr_pct(report.stats["median"]), stat_change="", template="auto")
        return CardGenerator().render(spec)
    except Exception as exc:  # kart yayını durdurmaz
        log.warning("Fon raporu kartı üretilemedi (%s); görselsiz devam.", exc)
        return None


def _run(period: Period, publish_social: bool, dry_run: bool, out_dir: Path | None, data_dir: Path | None,
         now: datetime | None) -> str | None:
    from ..publishing.content_store import ContentStore, ReportDraft

    if dry_run and out_dir is None:
        raise ValueError("--dry-run için çıktı klasörü (--out-dir) gerekli")
    now = now or datetime.now(TR_TZ)
    data_dir = data_dir or DATA_DIR
    data = load_fund_data(data_dir)
    if data is None:
        log.error("Fon verisi yok (universe-funds.json); rapor iptal.")
        return None
    report = build_report(period, data, load_snapshots(data_dir), now)
    if report is None:
        return None

    content_dir = out_dir if dry_run else settings.content_dir
    if _existing_period_report(content_dir, report.slug_base):
        log.info("Bu dönemin fon raporu zaten var (%s); tekrar yazılmadı.", report.slug_base)
        return None
    draft = ReportDraft(
        title=report.title, category=CATEGORY, summary=report.summary, body=report.body, sources=[SOURCE],
        tags=report.tags, author="Esham", ai_generated=False, published_at=now, slug=report.slug_base,
    )
    if dry_run:
        assert out_dir is not None
        store = ContentStore(content_dir=out_dir, cards_dir=out_dir / "cards")
        if store.prepare(draft) != "ok":
            return None
        path = out_dir / draft.filename()
        path.write_text(json.dumps(draft.to_document(None), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        log.info("Fon raporu (dry-run) yazıldı: %s", path)
        return draft.resolved_slug()

    store = ContentStore()
    if store.prepare(draft) != "ok":
        return None
    card = _card(report, "Haftalık Fon Raporu" if period.kind == "weekly" else "Aylık Fon Raporu")
    draft.image_path = card
    if store.publish(draft, prepared=True) is None:
        return None
    slug = draft.resolved_slug()
    if publish_social:
        from ..publishing.social import SocialPublisher

        SocialPublisher().broadcast(
            f"{report.title}\n{report.summary}\n{settings.site_url}/rapor/{slug}",
            image_path=card, disclaimer=DISCLAIMER,
        )
    if card and card.exists():
        card.unlink()
    return slug


def run_fund_weekly_report(publish_social: bool = True, *, dry_run: bool = False, out_dir: Path | None = None,
                           week_of: date | None = None, data_dir: Path | None = None,
                           now: datetime | None = None) -> str | None:
    """Haftalık fon raporu; ``week_of`` verilmezse bugünden önceki son Cuma'nın haftası."""
    now = now or datetime.now(TR_TZ)
    period = weekly_period(week_of or default_weekly_ref(now.date()))
    return _run(period, publish_social, dry_run, out_dir, data_dir, now)


def run_fund_monthly_report(publish_social: bool = True, *, dry_run: bool = False, out_dir: Path | None = None,
                            month: tuple[int, int] | None = None, data_dir: Path | None = None,
                            now: datetime | None = None) -> str | None:
    """Aylık fon raporu; ``month`` (yıl, ay) verilmezse biten takvim ayı."""
    now = now or datetime.now(TR_TZ)
    y, m = month or default_month(now.date())
    return _run(monthly_period(y, m), publish_social, dry_run, out_dir, data_dir, now)
