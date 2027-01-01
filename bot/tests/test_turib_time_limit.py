"""TÜRİB yavaşken yayın koşusu ve süreç çıkışı uzamaz (#94'ün takibi).

- ``update_turib_market_data(timeout=...)``: derleme süresinde bitmezse dosyaya dokunulmaz (yarım/bozuk veri yok).
- ``TuribSource.snapshot()``: istekler daemon iş parçacığında; asılı TÜRİB süreç çıkışını askıda bırakmaz.
Ağ kullanılmaz: kaynaklar sahte, zaman aşımları küçük.
"""
from __future__ import annotations

import json
import logging
import subprocess
import sys
import threading
import time
from pathlib import Path

from esham import pipeline
from esham.publishing import turib_data
from esham.sources.turib import VARSAYILAN_URUNLER, TuribIndexValue, TuribProductPrice, TuribSource

from test_gather_snapshot_timeout import _patch_sources

OLD = {"date": "2026-12-31", "indices": [{"code": "TRBHUB", "value": 1.0}]}


def _seed(monkeypatch, tmp_path) -> Path:
    path = tmp_path / "turib-market.json"
    path.write_text(json.dumps(OLD), encoding="utf-8")
    monkeypatch.setattr(turib_data, "TURIB_JSON", path)
    return path


def test_hung_build_leaves_existing_file_untouched(monkeypatch, tmp_path, caplog):
    path = _seed(monkeypatch, tmp_path)
    before = path.read_bytes()
    release, finished = threading.Event(), threading.Event()

    def hung(previous=None):
        release.wait()
        finished.set()
        return {"date": "yarım"}

    monkeypatch.setattr(turib_data, "generate_turib_market_data", hung)
    try:
        started = time.monotonic()
        with caplog.at_level(logging.WARNING, logger=turib_data.log.name):
            ok = turib_data.update_turib_market_data(timeout=0.2)
        elapsed = time.monotonic() - started
        assert ok is False
        assert elapsed < 5, "asılı derleme beklenmemeli"
        assert path.read_bytes() == before
        assert any("derlenemedi" in r.getMessage() for r in caplog.records)
    finally:
        release.set()
    # Terk edilen derleme sonradan bitse de dosyayı yazamaz.
    assert finished.wait(5)
    time.sleep(0.05)
    assert path.read_bytes() == before


def test_build_within_limit_is_written(monkeypatch, tmp_path):
    path = _seed(monkeypatch, tmp_path)
    seen = {}

    def fast(previous=None):
        seen["previous"] = previous
        return {"date": "2027-01-01", "indices": []}

    monkeypatch.setattr(turib_data, "generate_turib_market_data", fast)
    assert turib_data.update_turib_market_data(timeout=5) is True
    assert json.loads(path.read_text(encoding="utf-8")) == {"date": "2027-01-01", "indices": []}
    assert seen["previous"] == OLD  # son iyi değer taşıma girdisi aynı


def test_failing_build_with_limit_returns_false_and_keeps_file(monkeypatch, tmp_path):
    path = _seed(monkeypatch, tmp_path)
    before = path.read_bytes()

    def boom(previous=None):
        raise RuntimeError("derleme hatası")

    monkeypatch.setattr(turib_data, "generate_turib_market_data", boom)
    assert turib_data.update_turib_market_data(timeout=5) is False
    assert path.read_bytes() == before


def test_gather_snapshot_records_timed_out_source(monkeypatch):
    release = threading.Event()
    _patch_sources(monkeypatch, turib_fn=release.wait)
    monkeypatch.setattr(pipeline, "_FETCH_TIMEOUT", 0.3)
    try:
        snapshot = pipeline.gather_snapshot()
    finally:
        release.set()
    assert snapshot.timed_out == {"turib"}


def test_failed_source_is_not_marked_timed_out(monkeypatch):
    def boom():
        raise RuntimeError("site kapalı")

    _patch_sources(monkeypatch, turib_fn=boom)
    monkeypatch.setattr(pipeline, "_FETCH_TIMEOUT", 5)
    snapshot = pipeline.gather_snapshot()
    assert snapshot.turib is None and snapshot.timed_out == set()


def test_refresh_skip_does_not_call_update(monkeypatch, caplog):
    calls = []
    monkeypatch.setattr(pipeline, "update_turib_market_data", lambda **k: calls.append(k))
    with caplog.at_level(logging.WARNING, logger=pipeline.log.name):
        pipeline._refresh_turib_json("TÜRİB veri toplamada zaman aşımına uğradı")
    assert calls == []
    assert any("güncellenmedi" in r.getMessage() and "olduğu gibi" in r.getMessage() for r in caplog.records)


def _index(code: str) -> TuribIndexValue:
    return TuribIndexValue(code=code, name=code, price=100.0, change_pct=1.0, high=101.0, low=99.0, volume=5.0,
                           date="2026-12-31")


def _product(name: str) -> TuribProductPrice:
    return TuribProductPrice(product=name, price_tl_kg=10.0, avg_price_tl_kg=10.0, change_pct=0.5, volume_kg=1000.0,
                             volume_tl=10000.0, high=10.5, low=9.5, date="2026-12-31")


def test_turib_snapshot_fetches_in_daemon_threads_with_same_result(monkeypatch):
    daemon: list[bool] = []

    def fake_index(self, code="TRBHUB"):
        daemon.append(threading.current_thread().daemon)
        return None if code == "TRBARP" else _index(code)  # çekilemeyen endeks atlanır

    def fake_product(self, product_group):
        daemon.append(threading.current_thread().daemon)
        return _product(product_group)

    monkeypatch.setattr(TuribSource, "fetch_latest_index", fake_index)
    monkeypatch.setattr(TuribSource, "fetch_latest_product_price", fake_product)

    snap = TuribSource().snapshot()

    assert daemon == [True] * 8
    assert [i.code for i in snap.indices] == ["TRBHUB", "TRBBGD", "TRBMSR"]
    assert [p.product for p in snap.products] == VARSAYILAN_URUNLER
    assert snap.hububat_index is not None and snap.hububat_index.code == "TRBHUB"
    assert snap.total_volume_products == 4 and snap.total_volume_tons == 4.0
    assert snap.date == "2026-12-31"


_EXIT_SCRIPT = """
import threading, time
from esham.sources.turib import TuribSource

hang = threading.Event()
TuribSource.fetch_latest_index = lambda self, code="TRBHUB": hang.wait(60)
TuribSource.fetch_latest_product_price = lambda self, product_group: hang.wait(60)
threading.Thread(target=lambda: TuribSource().snapshot(), daemon=True).start()
time.sleep(0.3)  # çağıran (gather_snapshot) vazgeçti; süreç bitiyor
print("bitti", flush=True)
"""


def test_hung_turib_snapshot_does_not_block_process_exit():
    """Asılı TÜRİB istekleri (60 sn) sürerken süreç hemen çıkar; eskiden havuz işçileri çıkışta beklenirdi."""
    bot_dir = Path(__file__).resolve().parents[1]
    started = time.monotonic()
    proc = subprocess.run([sys.executable, "-c", _EXIT_SCRIPT], cwd=bot_dir, capture_output=True, text=True, timeout=45)
    elapsed = time.monotonic() - started
    assert proc.returncode == 0, proc.stderr
    assert "bitti" in proc.stdout
    assert elapsed < 40, f"süreç çıkışı {elapsed:.0f} sn sürdü"
