"""Taşınan girdi kendi veri tarihini korur; yaş sınırı iki sayfada aynı işler (ağ yok, sabit saat)."""
import json
from datetime import date, datetime, timezone

import pytest

from esham import freshness
from esham.publishing import turib_data

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)
FETCHED = "2026-11-24T10:00:00+00:00"


@pytest.fixture(autouse=True)
def today(monkeypatch):
    monkeypatch.setattr(turib_data, "_today", lambda: date(2026, 11, 24))


def _carry(entry, published="2026-11-23"):
    return turib_data._carry_over(["T"], {"date": published, "indices": [entry]}, "indices", "code", ())


@pytest.mark.parametrize("as_of, status", [("2026-11-20", "fresh"), ("2026-11-19", "stale")])
def test_age_limit_gives_same_status_on_both_outputs(tmp_path, as_of, status):
    data = {"updatedAt": FETCHED, "indices": [{"asOf": as_of}]}
    data["sections"] = freshness.build_section_meta(data, FETCHED)
    assert data["sections"]["indices"]["status"] == status
    (tmp_path / "turib-market.json").write_text(json.dumps(data), encoding="utf-8")
    rows = {s.id: s for s in freshness.evaluate_sections(NOW, tmp_path, tmp_path)}
    assert rows["turib:indices"].status == status


def test_undated_row_never_takes_the_publication_date():
    first = _carry({"code": "T"})[0]
    assert "asOf" not in first and first["carriedSince"] == "2026-11-24" and first["stale"] is True
    again = _carry(first, published="2026-11-24")[0]
    assert "asOf" not in again and again["carriedSince"] == "2026-11-24"


def test_dated_row_keeps_its_date_and_carry_start():
    out = _carry({"code": "T", "asOf": "2026-11-20", "stale": True, "carriedSince": "2026-11-21"})[0]
    assert (out["asOf"], out["carriedSince"]) == ("2026-11-20", "2026-11-21")


def test_undated_row_is_dropped_after_the_carry_limit():
    assert _carry({"code": "T", "stale": True, "carriedSince": "2026-11-09"}) == []
    assert _carry({"code": "T", "stale": True, "carriedSince": "2026-11-10"})


def test_undated_section_is_carried_without_a_date():
    data = {"agriBist": {}}
    turib_data._carry_section(data, {"date": "2026-11-23", "agriBist": {"companies": [1]}}, "agriBist")
    assert "asOf" not in data["agriBist"] and data["agriBist"]["carriedSince"] == "2026-11-24"
    meta = freshness.build_section_meta(data, FETCHED)["agriBist"]
    assert (meta["status"], meta["asOf"], meta["undatedCount"]) == ("missing", None, 1)


def test_straits_only_section_does_not_create_an_empty_brent_entry():
    data = {"petrolTanker": {}}
    turib_data._carry_section(data, {"date": "2026-11-23", "petrolTanker": {"straits": [{"strait": "B"}]}}, "petrolTanker")
    assert data["petrolTanker"] == {}
