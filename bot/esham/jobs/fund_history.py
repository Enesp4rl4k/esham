"""Fon günlük anlık görüntüleri — pay adedi / portföy büyüklüğü / yatırımcı sayısı geçmişi.

TEFAS'ın bu alanlar için geçmiş serisini sunan bir ucu kullanılmıyor; fon işi her koşuda o günün değerlerini
``web/public/data/funds-history/<YYYY-MM-DD>.json`` dosyasına yazar (dosya adı = fonun KENDİ veri tarihi, yani
``as_of``). Fon raporlarındaki net giriş-çıkış ve yatırımcı değişimi yalnızca dönem başı ve dönem sonu için
bu dosyalar birlikte varsa hesaplanır; yoksa bölüm yayınlanmaz (tahmin/ekstrapolasyon yoktur).

Dosya küçük tutulur (fon başına 5 alan) ve ``KEEP_DAYS`` günden eski dosyalar silinir.
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from ..config import get_logger

log = get_logger(__name__)

HISTORY_DIRNAME = "funds-history"
KEEP_DAYS = 70
_FIELDS = ("units", "aum", "investors", "price")


def _iso(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def snapshot_rows(funds: list[dict[str, Any]]) -> dict[str, dict[str, dict[str, Any]]]:
    """Fon kayıtlarından ``{as_of: {kod: {units, aum, investors, price}}}``. Değeri bilinmeyen alan yazılmaz."""
    out: dict[str, dict[str, dict[str, Any]]] = {}
    for f in funds:
        as_of = f.get("as_of")
        if not (as_of and _iso(as_of) and f.get("code")):
            continue
        row = {k: f[k] for k in _FIELDS if f.get(k) is not None}
        if row:
            out.setdefault(str(as_of)[:10], {})[f["code"]] = row
    return out


def prune(history_dir: Path, ref: date, keep_days: int = KEEP_DAYS) -> list[str]:
    """``ref``'ten ``keep_days`` günden eski ``YYYY-MM-DD.json`` dosyalarını siler; silinenlerin adını döner.

    Yalnızca bu klasördeki, adı tarih biçiminde olan dosyalara dokunur."""
    removed: list[str] = []
    if not history_dir.is_dir():
        return removed
    cutoff = ref - timedelta(days=keep_days)
    for path in sorted(history_dir.glob("*.json")):
        d = _iso(path.stem)
        if d is not None and path.stem == d.isoformat() and d < cutoff:
            path.unlink()
            removed.append(path.name)
    return removed


def write_snapshots(funds: list[dict[str, Any]], data_dir: Path, keep_days: int = KEEP_DAYS) -> list[str]:
    """Anlık görüntüleri yazar (aynı tarihli dosya varsa kod bazında birleştirir) ve eskileri budar.

    Yazılan dosya adlarını döner."""
    groups = snapshot_rows(funds)
    if not groups:
        return []
    history_dir = data_dir / HISTORY_DIRNAME
    history_dir.mkdir(parents=True, exist_ok=True)
    written: list[str] = []
    for as_of, rows in sorted(groups.items()):
        path = history_dir / f"{as_of}.json"
        merged: dict[str, Any] = {}
        if path.exists():
            try:
                merged = json.loads(path.read_text(encoding="utf-8")).get("funds", {})
            except (OSError, ValueError):
                merged = {}
        merged.update(rows)
        path.write_text(
            json.dumps({"date": as_of, "funds": dict(sorted(merged.items()))}, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )
        written.append(path.name)
    newest = _iso(max(groups))
    if newest:
        removed = prune(history_dir, newest, keep_days)
        if removed:
            log.info("Fon geçmişi budandı: %d dosya", len(removed))
    return written


def load_snapshots(data_dir: Path) -> dict[tuple[str, str], dict[str, Any]]:
    """Tüm anlık görüntüler: ``{(kod, tarih): {units, aum, investors, price}}``."""
    out: dict[tuple[str, str], dict[str, Any]] = {}
    history_dir = data_dir / HISTORY_DIRNAME
    if not history_dir.is_dir():
        return out
    for path in sorted(history_dir.glob("*.json")):
        d = _iso(path.stem)
        if d is None:
            continue
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for code, row in (doc.get("funds") or {}).items():
            if isinstance(row, dict):
                out[(code, d.isoformat())] = row
    return out
