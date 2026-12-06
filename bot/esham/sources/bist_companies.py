"""KAP "BIST Şirketleri" listesi → ticker / ünvan / resmî sektör / pazar (``bot/esham/data/bist_companies.json``).

Kaynak (kap.org.tr, ``kap_http`` ile — 1 istek/sn pacing + devre kesici; yalnızca 2 sayfa):
- ``/tr/Sektorler``: her şirket için ana sektör (``mainSectorName``) ve alt sektör (``sectorName``); RSC akışında gömülü.
- ``/tr/Pazarlar``: piyasa/pazar üyelikleri (``marketName`` + ``marketDetailContentList``: ``stockCode``, ``title``).

Kapsam: yalnızca PAY PİYASASI'nın hisse pazarları — Yıldız, Ana, Alt, Yakın İzleme, Piyasa Öncesi İşlem Platformu.
Fon/ETF, yapılandırılmış ürün (varant, sertifika), girişim sermayesi fonu, emtia ve borçlanma araçları pazarları
kapsam dışıdır. Aynı şirketin birden çok hisse kodu varsa (ISCTR/ISATR/ISBTR, KRDMA/B/D) en üst pazardaki kod
ana koddur (eşitlikte listede ilk gelen); diğerleri ``other_codes``'a yazılır.

Evren import anında canlı çekim YAPMAZ: dosya commit'lidir; ``python -m esham.main bist-companies`` yeniler.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..config import default_headers, get_logger
from ..kap_http import gate, kap_get
from .kap_holdings import decode_rsc

log = get_logger(__name__)

BASE_URL = "https://www.kap.org.tr"
SECTORS_URL = f"{BASE_URL}/tr/Sektorler"
MARKETS_URL = f"{BASE_URL}/tr/Pazarlar"
DATA_PATH = Path(__file__).resolve().parents[1] / "data" / "bist_companies.json"

#: marketNo → (kısa ad, watch). Listede olmayan pazarlar (fon, varant, borçlanma, girişim sermayesi, emtia) kapsam dışı.
EQUITY_MARKETS: dict[int, tuple[str, bool]] = {
    1: ("Yıldız Pazar", False),
    2: ("Ana Pazar", False),
    3: ("Alt Pazar", True),
    4: ("Yakın İzleme Pazarı", True),
    16: ("Piyasa Öncesi İşlem Platformu", True),
}

_DEC = json.JSONDecoder()


def _objects(payload: str, opener: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for m in re.finditer(re.escape(opener), payload):
        try:
            obj, _ = _DEC.raw_decode(payload[m.start():])
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            out.append(obj)
    return out


def parse_sectors(payload: str) -> dict[str, dict[str, str]]:
    """mkkMemberOid → {sector_main, sector}. Alt sektörü olmayan şirkette sector = sector_main."""
    main: dict[str, str] = {}
    sub: dict[str, str] = {}
    for o in _objects(payload, '{"mainSectorName":'):
        if o.get("mkkMemberOid") and o.get("mainSectorName"):
            main[o["mkkMemberOid"]] = str(o["mainSectorName"]).strip()
    for o in _objects(payload, '{"sectorName":'):
        if o.get("mkkMemberOid") and o.get("sectorName"):
            sub[o["mkkMemberOid"]] = str(o["sectorName"]).strip()
    out: dict[str, dict[str, str]] = {}
    for oid in main.keys() | sub.keys():
        m = main.get(oid) or sub[oid]
        out[oid] = {"sector_main": m, "sector": sub.get(oid) or m}
    return out


def parse_markets(payload: str) -> list[dict[str, Any]]:
    """Hisse pazarlarındaki kod satırları: {code, title, oid, market_no}. Kapsam dışı pazarlar atlanır."""
    rows: list[dict[str, Any]] = []
    seen_markets: set[int] = set()
    for blk in _objects(payload, '{"financialMarketOid":'):
        no = blk.get("marketNo")
        if blk.get("financialMarketNo") != "1" or no not in EQUITY_MARKETS or no in seen_markets:
            continue
        seen_markets.add(no)
        for x in blk.get("marketDetailContentList") or []:
            code, oid = str(x.get("stockCode") or "").strip(), x.get("mkkMemberOid")
            if code and oid:  # fonlarda mkkMemberOid null → zaten dışarıda
                rows.append({"code": code, "title": str(x.get("title") or "").strip(), "oid": oid, "market_no": no})
    return rows


def build_rows(markets: list[dict[str, Any]], sectors: dict[str, dict[str, str]]) -> list[dict[str, Any]]:
    """Şirket başına tek satır (ana kod = en üst pazardaki kod). Sektörü bulunamayan şirket listeye girmez (loglanır)."""
    by_oid: dict[str, list[dict[str, Any]]] = {}
    for r in markets:
        by_oid.setdefault(r["oid"], []).append(r)
    out: list[dict[str, Any]] = []
    for oid, items in by_oid.items():
        items = sorted(items, key=lambda r: r["market_no"])  # sıralama kararlı: eşitlikte listedeki sıra
        main = items[0]
        sec = sectors.get(oid)
        if not sec:
            log.warning("KAP sektör bilgisi yok, atlandı: %s", main["code"])
            continue
        market, watch = EQUITY_MARKETS[main["market_no"]]
        out.append({
            "ticker": main["code"], "title": main["title"], "kap_oid": oid,
            "sector_main": sec["sector_main"], "sector": sec["sector"],
            "market": market, "watch": watch,
            "other_codes": sorted(r["code"] for r in items[1:]),
        })
    return sorted(out, key=lambda r: r["ticker"])


def fetch_payload(url: str) -> str:
    resp = kap_get(url, headers=default_headers(), timeout=60)
    resp.raise_for_status()
    return decode_rsc(resp.content)


def refresh(path: Path = DATA_PATH) -> int:
    """KAP'tan 2 sayfa çeker, dosyayı yazar. Engel/429/devre kesici → hiçbir şey yazılmaz (KapUnavailable/HTTPError)."""
    gate.begin_stage()
    sectors = parse_sectors(fetch_payload(SECTORS_URL))
    markets = parse_markets(fetch_payload(MARKETS_URL))
    rows = build_rows(markets, sectors)
    if len(rows) < 300:  # sayfa yapısı değişmiş olabilir; küçük/boş listeyle commit'li dosyayı bozma
        raise ValueError(f"KAP listesi beklenenden çok küçük ({len(rows)} şirket); dosya yazılmadı")
    doc = {
        "source": "KAP — BIST Şirketleri (kap.org.tr/tr/Sektorler + /tr/Pazarlar)",
        "source_urls": [SECTORS_URL, MARKETS_URL],
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "count": len(rows),
        "rows": rows,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    head = json.dumps({k: v for k, v in doc.items() if k != "rows"}, ensure_ascii=False, separators=(",", ":"))[:-1]
    nl = "\n"
    body = ("," + nl).join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in rows)
    # satır başına bir şirket: okunur diff
    path.write_text(head + ',"rows":[' + nl + body + nl + "]}" + nl, encoding="utf-8")
    log.info("BIST şirket listesi yazıldı: %d şirket. %s", len(rows), gate.summary())
    return len(rows)


def load(path: Path = DATA_PATH) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))
