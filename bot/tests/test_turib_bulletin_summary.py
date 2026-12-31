"""Bülten özeti: sıfır toplam "veri yok"tur; son iyi özet kendi tarihiyle taşınır (ağ yok)."""
from datetime import date

import pytest

from esham.publishing import turib_data
from esham.sources.turib import TuribIndexValue, TuribProductPrice, TuribSnapshot, TuribSource

ZERO = {"totalVolumeTon": 0.0, "totalVolumeTonStr": "0,0 Ton", "totalValueTl": 0, "totalValueTlStr": "0 ₺", "asOf": None}


def _product(day: str) -> TuribProductPrice:
    return TuribProductPrice("MISIR", 10.0, 10.0, 0.0, 5000.0, 50000.0, 10.0, 10.0, day)


def _index(day: str) -> TuribIndexValue:
    return TuribIndexValue("TRBARP", "x", 1.0, 0.0, 1.0, 1.0, 1.0, day)


@pytest.fixture
def run(monkeypatch):
    """generate_turib_market_data: TÜRİB taklit, diğer kaynaklar ağ engeli yüzünden boş."""
    monkeypatch.setattr(turib_data, "_today", lambda: date(2026, 1, 8))

    def _run(products, previous, indices=()):
        snap = TuribSnapshot(
            date="2026-01-08", products=products, indices=list(indices),
            total_volume_tons=sum(p.volume_kg for p in products) / 1000.0,
            total_volume_tl=sum(p.volume_tl for p in products),
        )
        monkeypatch.setattr(TuribSource, "snapshot", lambda self: snap)
        for name in ("TmoSource", "RealReturnsCalculator", "StorageStrategyBacktester",
                     "RegionalArbitrageScanner", "AgriBistAnalyzer"):
            monkeypatch.setattr(turib_data, name, _boom)
        monkeypatch.setattr("esham.sources.tanker_freight.TankerFreightSource", _boom)
        monkeypatch.setattr("esham.sources.portwatch.PortWatchSource", _boom)
        return turib_data.generate_turib_market_data(previous=previous)

    return _run


def _boom(*_a, **_k):
    raise RuntimeError("kaynak yok")


def test_zero_summary_is_replaced_by_last_good_with_its_own_date_like_the_rows(run):
    good = run([_product("2026-01-05")], None)
    out = run([], good)
    assert out["bulletinSummary"]["totalVolumeTon"] == 5.0
    assert out["bulletinSummary"]["asOf"] == "2026-01-05" and out["bulletinSummary"]["stale"] is True
    assert out["spotCommodities"][0]["asOf"] == out["bulletinSummary"]["asOf"]
    again = run([], out)  # taşınanı taşımak tarihi ilerletmez
    assert again["bulletinSummary"]["asOf"] == "2026-01-05"


@pytest.mark.parametrize("previous", [None, {"date": "2026-01-07", "bulletinSummary": ZERO}])
def test_without_a_last_good_value_no_zero_is_published(run, previous):
    assert run([], previous)["bulletinSummary"] == {}


def test_fresh_data_ends_the_carry(run):
    carried = run([], run([_product("2026-01-05")], None))
    out = run([_product("2026-01-08")], carried)
    assert out["bulletinSummary"]["asOf"] == "2026-01-08" and "stale" not in out["bulletinSummary"]


def test_summary_date_comes_from_products_not_from_a_quiet_index(run):
    out = run([_product("2026-01-08")], None, indices=[_index("2026-01-01")])
    assert out["bulletinSummary"]["asOf"] == "2026-01-08"


def test_summary_says_how_many_products_the_total_covers(run):
    out = run([_product("2026-01-08")], None)
    assert out["bulletinSummary"]["productCount"] == 1 and out["bulletinSummary"]["expectedProductCount"] == 4


def test_old_summary_of_unknown_coverage_is_not_carried(run):
    old = {"totalVolumeTon": 5.0, "totalValueTl": 50.0, "asOf": "2026-01-07"}
    assert run([], {"date": "2026-01-07", "bulletinSummary": old})["bulletinSummary"] == {}


def test_mcp_reports_no_data_instead_of_zero_and_labels_partial_totals(monkeypatch):
    from esham.mcp import server

    monkeypatch.setattr(TuribSource, "snapshot", lambda self: TuribSnapshot(date="2026-01-08"))
    out = server.turib_piyasa_ozeti()
    assert out["toplam_hacim_ton"] is None and out["toplam_hacim_tl"] is None
    snap = TuribSnapshot(date="2026-01-08", products=[_product("2026-01-08")],
                         total_volume_tons=5.0, total_volume_tl=50000.0)
    monkeypatch.setattr(TuribSource, "snapshot", lambda self: snap)
    out = server.turib_piyasa_ozeti()
    assert out["toplam_hacim_tl"] == 50000.0 and out["toplam_kapsami"] == "1/4 ürün"


def test_snapshot_text_labels_a_partial_total(monkeypatch):
    monkeypatch.setattr(TuribSource, "fetch_latest_index", lambda self, code: None)
    monkeypatch.setattr(TuribSource, "fetch_latest_product_price",
                        lambda self, name: _product("2026-01-08") if name == "MISIR" else None)
    assert "İşlem Hacmi (1/4 ürün):" in TuribSource().snapshot().summary_text


# ------------------------------------------------------------------ endeks hacminin birimi (gerçek rakamlar, 25 Ara 2026)
def _wheat(name: str, kg: float) -> TuribProductPrice:
    return TuribProductPrice(name, 18.0, 18.0, 0.0, kg, kg * 18.0, 18.0, 18.0, "2026-01-08")


def test_wheat_index_volume_is_kilograms_and_agrees_with_the_bulletin_total(run):
    idx = TuribIndexValue("TRBBGD", "TÜRİB Buğday Endeksi", 8344.08, -0.13, 8357.28, 8344.08, 80959458.5, "2026-01-08")
    out = run([_wheat("BUĞDAY EKMEKLİK", 79076938.5), _wheat("BUĞDAY MAKARNALIK", 1882520.0)], None, indices=[idx])
    row = out["indices"][0]
    assert row["volumeStr"] == "80.959,5 Ton" == out["bulletinSummary"]["totalVolumeTonStr"]
    assert row["volumeTon"] == 80959.5 and row["volumeKg"] == 80959458.5


def test_carried_index_from_an_old_file_is_converted_once(run):
    old = {"code": "TRBBGD", "asOf": "2026-01-07", "volumeTon": 80959458.5, "volumeStr": "80.959.458,5 Ton"}
    first = run([], {"date": "2026-01-07", "indices": [old]})
    assert first["indices"][0]["volumeStr"] == "80.959,5 Ton" and first["indices"][0]["stale"] is True
    assert run([], first)["indices"][0]["volumeStr"] == "80.959,5 Ton"  # ikinci taşımada yeniden bölünmez
