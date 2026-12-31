"""Botun KENDİ yayınladığı son kapanış bülteninden (tarih, kapanış) — BIST günlük değişim tabanı için ikinci kaynak.

Yahoo'nun günlük serisinde bir seansın barı hiç gelmeyebiliyor; depoda işlem takvimi olmadığından bu, tatilden
ayırt edilemez. Bot o seansın kapanış bültenini yayınladıysa seans gerçekten vardı ve kapanışı bellidir.
Dosya adı ``*-kapanis-bulteni-GG-AA-YYYY-*.json``; değer bültenin ``summary`` cümlesinden okunur
(``market_text.bist_close`` kalıbı). Okunamayan dosya yok sayılır; ağ kullanılmaz.
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta
from pathlib import Path

from ..config import settings

_NAME = re.compile(r"-kapanis-bulteni-(\d{2})-(\d{2})-(\d{4})-")
_SENTENCE = re.compile(r"BIST (\S+) endeksi (\d{2})\.(\d{2})\.(\d{4}) seansını ([\d.]+,\d+) puandan kapattı")
#: Bundan eski bülten taban olmaz (en uzun bayram tatili + hafta sonları).
MAX_AGE_DAYS = 14


def last_published_close(index: str, before: date, reports_dir: Path | None = None) -> tuple[date, float] | None:
    """``before`` gününden ÖNCEKİ en yeni kapanış bülteninin (seans günü, kapanış); yoksa/okunamıyorsa None."""
    directory = reports_dir or settings.content_dir
    candidates: list[tuple[date, Path]] = []
    try:
        paths = list(directory.glob("*-kapanis-bulteni-*.json"))
    except OSError:
        return None
    for path in paths:
        m = _NAME.search(path.name)
        if not m:
            continue
        try:
            day = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            continue
        if before - timedelta(days=MAX_AGE_DAYS) <= day < before:
            candidates.append((day, path))
    for day, path in sorted(candidates, reverse=True):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        m = _SENTENCE.search(str(doc.get("summary") or "")) if isinstance(doc, dict) else None
        if not m or m.group(1) != index:
            continue
        if date(int(m.group(4)), int(m.group(3)), int(m.group(2))) != day:
            continue  # dosya adı ile cümle aynı seansı söylemiyor
        value = float(m.group(5).replace(".", "").replace(",", "."))
        if value > 0:
            return day, value
    return None
