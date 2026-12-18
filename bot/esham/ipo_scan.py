"""Halka arz takvimi için KAP tarama kaydı → ``web/public/data/ipo-scan.json``.

Sorun: takvim sayfası yalnız rapor dosyalarından kurulur. "Yeni halka arz yok" ile "KAP taraması çalışmadı/başarısız" sayfada
aynı görünüyordu (KAP hatasında ``latest_disclosures`` boş liste döner, iş yeşil kalır). Bu kayıt farkı görünür kılar:
  - ``lastAttemptAt`` / ``lastOk`` / ``error``: son deneme ve sonucu,
  - ``lastOkAt``: KAP'tan bildirim listesinin başarıyla alındığı son an (başarısız denemede KORUNUR),
  - ``ipoNoticesSeen`` / ``lastIpoNoticeAt``: halka arz izahname/fiyat tespit belgesi olarak TANINAN bildirimler (``news_stream._classify``).
Başarısızlık ``log.error`` ile loglanır. Kayıt anahtar/gizli bilgi içermez. Yalnız standart kütüphane.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .config import get_logger

log = get_logger(__name__)

SCAN_FILE = Path(__file__).resolve().parents[2] / "web" / "public" / "data" / "ipo-scan.json"
SOURCE_URL = "https://www.kap.org.tr/tr/bildirim-sorgu"
#: Başarılı -> başarılı taramada dosya en çok bu sıklıkta yazılır (her 15 dk'lık koşu commit üretmesin).
REFRESH_HOURS = 6.0


def _parse(ts: Any) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(ts))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def record_scan(*, ok: bool, rows: int, ipo_notice_dates: list[str], error: str | None = None,
                now: datetime | None = None, path: Path | None = None) -> bool:
    """Tarama sonucunu yazar; dosya değiştiyse True. Yazma hatası taramayı asla düşürmez."""
    path = path or SCAN_FILE
    now = now or datetime.now(timezone.utc)
    stamp = now.isoformat(timespec="seconds")
    try:
        prev = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(prev, dict):
            prev = {}
    except (OSError, ValueError):
        prev = {}
    if not ok:
        log.error("KAP halka arz taraması BAŞARISIZ (%s); son başarılı tarama: %s. Halka arz takvimi güncel olmayabilir.",
                  error or "bilinmeyen neden", prev.get("lastOkAt") or "yok")
    doc: dict[str, Any] = {
        "source": "KAP bildirim sorgusu", "sourceUrl": SOURCE_URL,
        "lastAttemptAt": stamp, "lastOk": ok, "error": None if ok else (error or "bilinmeyen neden"),
        "lastOkAt": stamp if ok else prev.get("lastOkAt"),
        "rows": rows if ok else prev.get("rows"),
        "ipoNoticesSeen": len(ipo_notice_dates) if ok else prev.get("ipoNoticesSeen"),
        "lastIpoNoticeAt": max(ipo_notice_dates) if ipo_notice_dates else prev.get("lastIpoNoticeAt"),
    }
    if ok and prev.get("lastOk") is True:
        last = _parse(prev.get("lastAttemptAt"))
        same = all(doc[k] == prev.get(k) for k in ("lastIpoNoticeAt", "error"))
        if last is not None and same and now - last < timedelta(hours=REFRESH_HOURS):
            return False
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError as exc:
        log.warning("ipo-scan.json yazılamadı: %s", exc)
        return False
    return True
