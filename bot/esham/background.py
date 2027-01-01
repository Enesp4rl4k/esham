"""Beklemesi sınırlanabilen arka plan işi: işi DAEMON iş parçacığında koşturur.

``ThreadPoolExecutor`` hem ``with`` çıkışında hem yorumlayıcı kapanırken işçilerini bekler; yanıt vermeyen tek bir
site koşuyu ve süreç çıkışını HTTP zaman aşımları dolana kadar askıda tutar. Buradaki iş parçacıkları daemon'dur:
çağıran istediği kadar bekler (``future.result(timeout=...)`` / ``as_completed(..., timeout=...)``), süresi dolan iş
terk edilir ve süreç çıkışını geciktirmez.
"""
from __future__ import annotations

import threading
from concurrent.futures import Future
from typing import Any, Callable


def _run(future: Future, fn: Callable[[], Any]) -> None:
    try:
        future.set_result(fn())
    except BaseException as exc:  # hata çağıranın iş parçacığında ``future.result()`` ile yükselir
        future.set_exception(exc)


def run_in_daemon(fn: Callable[[], Any], name: str) -> Future:
    """``fn``'i daemon iş parçacığında başlatır; sonucu ya da hatayı taşıyan ``Future``'ı döner."""
    future: Future = Future()
    threading.Thread(target=_run, args=(future, fn), name=name, daemon=True).start()
    return future
