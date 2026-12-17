"""Zamana bağlı raporlar için "bu koşu gerçekten ne zaman çalışıyor" kararı.

Sorun (ölçüm 2026-12-17): GitHub zamanlanmış koşuları 6-20 saat geç başlatıyor. Rapor üreticileri kendi
başlıklarını "sabah/açılış/kapanış" diye sabit koyduğu için gece 04:30'da "Sabah Raporu", akşam 21:07'de
"BIST Seans Açılışı: +%0,20" (gün -%1,73 kapandığı hâlde) yayınlandı.

Karar yalnız GERÇEK koşu anından (Europe/Istanbul) verilir; yeniden zamanlama yoktur:
  * ``on_time``  : planlanan saatten en çok ``on_time_min`` dk sonra → olduğu gibi yayınlanır.
  * ``late``     : pencere içinde ama geç → yalnız içerik hâlâ doğruysa, başlık/özet/giriş gerçek saati söyleyerek.
  * ``skip``     : içerik artık anlamsız (kapanıştan sonra açılış, akşam sabah postası, başka güne taşan koşu,
                   hafta sonu/resmî tatil) → yayınlanmaz, açık günlük satırı yazılır, çıkış kodu 0.

Türkiye 2016'dan beri sabit UTC+3 kullanır (yaz saati yok); ``formatting.TR_TZ`` aynı sabit farktır.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone

from .config import get_logger
from .formatting import TR_TZ

log = get_logger(__name__)

#: Borsa İstanbul'un tam gün kapalı olduğu günler (2026: yılbaşı, Ramazan Bayramı 20-22 Mart [Cuma + hafta sonu], 23 Nisan,
#: 1 Mayıs, 19 Mayıs, Kurban Bayramı 27-30 Mayıs, 15 Temmuz, 29 Ekim). UYARI: bu liste genel resmî tatil bilgisinden
#: yazıldı, Borsa İstanbul'un yayımladığı takvimden DOĞRULANAMADI (sayfaya erişilemedi). 2027 için yalnız 1 Ocak yazılıdır;
#: kalanı takvim yayımlanınca eklenmeli (bkz. docs/ZAMANLAMA.md). Eksik gün tehlikeli değildir: rapor üreticileri ayrıca
#: veri tarihini (``as_of``) bugünle karşılaştırır.
BIST_HOLIDAYS: frozenset[date] = frozenset(
    [date(2026, 1, 1), date(2026, 3, 20), date(2026, 3, 23), date(2026, 4, 23), date(2026, 5, 1),
     date(2026, 5, 19), date(2026, 5, 27), date(2026, 5, 28), date(2026, 5, 29), date(2026, 7, 15),
     date(2026, 10, 29), date(2027, 1, 1)]
)


def is_trading_day(d: date) -> bool:
    return d.weekday() < 5 and d not in BIST_HOLIDAYS


def tr_now(now: datetime | None = None) -> datetime:
    n = now or datetime.now(timezone.utc)
    return (n if n.tzinfo else n.replace(tzinfo=timezone.utc)).astimezone(TR_TZ)


@dataclass(frozen=True)
class Slot:
    at: time                       # planlanan TSİ saati
    weekdays: tuple[int, ...]      # 0=Pzt
    late_max_min: int              # bu planlı saatten en çok kaç dk sonrasına kadar (geç ama doğru) yayınlanabilir


@dataclass(frozen=True)
class Rule:
    label: str
    slots: tuple[Slot, ...]
    on_time_min: int = 60
    needs_trading_day: bool = False    # seans/VİOP raporu: bugün işlem günü olmalı
    same_day_only: bool = True         # planlı gün ≠ bugün (gece yarısını aşan koşu) → atla


_WD = (0, 1, 2, 3, 4)
RULES: dict[str, Rule] = {
    "morning-report": Rule("Sabah bülteni", (Slot(time(8, 30), _WD, 240),)),                 # en geç 12:30
    "newsletter": Rule("E-posta bülteni", (Slot(time(8, 40), _WD, 200),)),                   # en geç 12:00
    "global-report": Rule("Küresel makro raporu", (Slot(time(8, 45), _WD, 600),)),           # en geç 18:45
    "viop": Rule("VİOP raporu", (Slot(time(9, 30), _WD, 180), Slot(time(14, 45), _WD, 180)),  # seans içi
                 needs_trading_day=True),
    "opening": Rule("BIST açılış", (Slot(time(10, 20), _WD, 160),), needs_trading_day=True),  # en geç 13:00
    "closing": Rule("BIST kapanış", (Slot(time(18, 15), _WD, 345),), needs_trading_day=True),  # en geç 24:00
    "heatmap": Rule("Isı haritası", (Slot(time(13, 0), _WD, 300), Slot(time(18, 30), (0, 1, 2, 3), 320)),
                    needs_trading_day=True),
    "sector": Rule("Haftalık sektör", (Slot(time(9, 0), (0,), 1800),), same_day_only=False),
    "peer": Rule("Haftalık peer kıyası", (Slot(time(9, 15), (0,), 1800),), same_day_only=False),
    "weekly-summary": Rule("Haftalık özet", (Slot(time(18, 30), (4,), 1800),), same_day_only=False),
}


@dataclass
class Decision:
    command: str
    action: str                      # on_time | late | skip
    reason: str
    now: datetime
    lateness_min: int | None = None
    slot_dt: datetime | None = None
    #: gerçek veri/yayın anı etiketi ("17.12.2026 11:40 TSİ")
    stamp: str = field(default="")

    @property
    def publish(self) -> bool:
        return self.action != "skip"

    @property
    def late(self) -> bool:
        return self.action == "late"


def _stamp(now: datetime) -> str:
    n = tr_now(now)
    return n.strftime("%d.%m.%Y %H:%M") + " TSİ"


def decide(command: str, now: datetime | None = None) -> Decision:
    """``command`` için koşu anına göre karar. Kuralı olmayan komut her zaman ``on_time``."""
    n = tr_now(now)
    rule = RULES.get(command)
    if rule is None or os.environ.get("ESHAM_IGNORE_TIMING") == "1":
        return Decision(command, "on_time", "zamana bağlı değil", n, 0, None, _stamp(n))

    best: tuple[int, Slot, datetime] | None = None
    for back in range(0, 3):  # bugün, dün, evvelsi gün planlı saatleri
        d = n.date() - timedelta(days=back)
        for slot in rule.slots:
            if d.weekday() not in slot.weekdays:
                continue
            sdt = datetime.combine(d, slot.at, TR_TZ)
            late_min = int((n - sdt).total_seconds() // 60)
            if late_min < 0:
                continue
            if best is None or late_min < best[0]:
                best = (late_min, slot, sdt)

    def skip(reason: str, late_min: int | None = None, sdt: datetime | None = None) -> Decision:
        return Decision(command, "skip", reason, n, late_min, sdt, _stamp(n))

    if best is None:
        return skip("planlı saat öncesi ya da planlı gün değil (hafta sonu)")
    late_min, slot, sdt = best
    if rule.needs_trading_day and not is_trading_day(n.date()):
        why = "resmî tatil" if n.date().weekday() < 5 else "hafta sonu"
        return skip(f"bugün ({n:%d.%m.%Y}) işlem günü değil: {why}", late_min, sdt)
    if rule.same_day_only and sdt.date() != n.date():
        return skip(f"planlı koşu {sdt:%d.%m.%Y %H:%M} TSİ idi, koşu başka güne ({n:%d.%m.%Y}) taştı; "
                    f"içerik o güne ait olduğundan yayınlanmaz", late_min, sdt)
    if late_min <= rule.on_time_min:
        return Decision(command, "on_time", f"planlıdan {late_min} dk sonra", n, late_min, sdt, _stamp(n))
    if late_min <= slot.late_max_min:
        return Decision(command, "late", f"planlıdan {late_min} dk geç, pencere içinde", n, late_min, sdt, _stamp(n))
    return skip(f"planlıdan {late_min} dk geç; '{rule.label}' en geç {slot.late_max_min} dk sonrasına kadar "
                f"anlamlıdır (planlı {sdt:%d.%m.%Y %H:%M} TSİ)", late_min, sdt)


# ---- süreç içi bağlam: etiketleme için --------------------------------------------------------
_CURRENT: Decision | None = None


def set_current(d: Decision | None) -> None:
    global _CURRENT
    _CURRENT = d


def current() -> Decision | None:
    return _CURRENT


def late_prefix() -> str:
    """Sosyal gönderi başına: geç koşuda gerçek saat; zamanında koşuda boş."""
    d = _CURRENT
    return f"Gecikmeli yayın ({d.stamp}): " if d and d.late else ""


def relabel(title: str, summary: str, body: str) -> tuple[str, str, str]:
    """Geç koşuda başlığa gerçek saati, özete/gövdeye açıklamayı ekler (zamanında koşuda dokunmaz)."""
    d = _CURRENT
    if not d or not d.late:
        return title, summary, body
    hhmm = tr_now(d.now).strftime("%H:%M")
    note = (f"Bu rapor planlanan saatten {d.lateness_min // 60} sa {d.lateness_min % 60} dk geç, "
            f"{d.stamp} anında hazırlandı; rakamların kendi veri zamanı ilgili satırdadır.")
    return (f"{title} ({hhmm} TSİ itibarıyla)",
            f"{note} {summary}".strip(),
            f"> {note}\n\n{body}")


def guard(command: str, now: datetime | None = None) -> Decision:
    """Koşuyu kararlaştırır, günlüğe yazar, bağlamı kurar. Çağıran ``decision.publish`` False ise çıkar."""
    d = decide(command, now)
    set_current(d if d.publish else None)
    if d.action == "skip":
        msg = f"ZAMANLAMA ATLANDI [{command}] {d.stamp}: {d.reason}. Hiçbir şey yayınlanmadı."
        log.warning(msg)
        print(msg)
        print(f"::notice title=Geç koşu atlandı ({command})::{d.reason}")
    elif d.late:
        log.warning("ZAMANLAMA GEÇ [%s] %s: %s; başlık/metin gerçek saati söyleyerek yayınlanacak.", command, d.stamp, d.reason)
    else:
        log.info("Zamanlama zamanında [%s] %s: %s", command, d.stamp, d.reason)
    return d
