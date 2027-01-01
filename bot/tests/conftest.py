"""Ortak test ayarları.

- Hiçbir test gerçek giden kutusuna (bot/state/telegram_outbox.json) yazmaz.
- Hiçbir test (``network`` işaretliler dahil) commit'li ``web/public/data/turib-market.json``'a yazmaz: yol geçici kopyaya çevrilir.
- ``network`` işaretli OLMAYAN hiçbir test dış ağa çıkamaz: soket bağlantısı ve DNS çözümlemesi yalnız yerel
  adreslere (127.0.0.1, ::1, localhost) izinli; dış bağlantı denemesi testi KIRAR (sessizce canlı Yahoo/KAP'a
  gitmesin; ör. bir kaynak yeni bir HTTP çağrısı eklediğinde taklit edilmemişse hemen görünür).
"""
from __future__ import annotations

import shutil
import socket

import pytest

_LOCAL = {"127.0.0.1", "::1", "localhost", "0.0.0.0"}


class ExternalNetworkBlocked(RuntimeError):
    """Test dış ağa çıkmaya çalıştı (``@pytest.mark.network`` işaretli değil)."""


def _host(address) -> str | None:
    if isinstance(address, tuple) and address:
        return str(address[0])
    return None  # AF_UNIX vb. (yol) — yerel


@pytest.fixture(autouse=True)
def _isolated_outbox(tmp_path, monkeypatch):
    monkeypatch.setenv("ESHAM_OUTBOX_FILE", str(tmp_path / "outbox" / "telegram_outbox.json"))
    monkeypatch.delenv("GITHUB_RUN_ID", raising=False)
    monkeypatch.delenv("GITHUB_RUN_ATTEMPT", raising=False)


@pytest.fixture(autouse=True)
def _llm_process_state(monkeypatch):
    """LLM istemcisinin süreç durumu (geçersiz anahtar kaydı, bekleme bütçesi, hız düzeni) testler arasında
    taşınmaz ve hiçbir test gerçekten uyumaz (hız düzeni saniyelerce bekletmesin)."""
    from esham.ai import client as llm_client

    monkeypatch.setattr(llm_client, "_AUTH_FAILED", set())
    monkeypatch.setattr(llm_client, "_GEMINI_DAILY_EXHAUSTED", set())
    monkeypatch.setattr(llm_client, "_wait_spent", 0.0)
    monkeypatch.setattr(llm_client, "_wait_budget_logged", False)
    monkeypatch.setattr(llm_client, "_gemini_last_request", None)
    monkeypatch.setattr(llm_client, "_sleep", lambda seconds: None)


@pytest.fixture(autouse=True)
def _isolated_turib_json(tmp_path_factory, monkeypatch):
    from esham.publishing import turib_data

    copy = tmp_path_factory.mktemp("turib") / "turib-market.json"  # testin kendi tmp_path'i boş kalır
    if turib_data.TURIB_JSON.exists():  # son yayın okunabilir kalır (taşıma davranışı aynı), yazım kopyaya gider
        shutil.copyfile(turib_data.TURIB_JSON, copy)
    monkeypatch.setattr(turib_data, "TURIB_JSON", copy)


@pytest.fixture(autouse=True)
def _no_published_close(monkeypatch):
    """BIST tabanının ikinci kaynağı (deponun gerçek kapanış bültenleri) testlere sızmaz; isteyen test kendisi verir."""
    from esham.sources import bist

    monkeypatch.setattr(bist, "last_published_close", lambda index, before: None)


@pytest.fixture(autouse=True)
def _no_external_network(request, monkeypatch):
    if request.node.get_closest_marker("network"):
        yield
        return
    attempts: list[str] = []
    request.node.esham_network_attempts = attempts  # öz-test temizleyebilsin
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex
    real_getaddrinfo = socket.getaddrinfo

    def check(address) -> None:
        host = _host(address)
        if host is not None and host not in _LOCAL:
            attempts.append(repr(address))
            raise ExternalNetworkBlocked(f"test dış ağa çıkmaya çalıştı: {address!r}")

    def connect(self, address):
        check(address)
        return real_connect(self, address)

    def connect_ex(self, address):
        check(address)
        return real_connect_ex(self, address)

    def getaddrinfo(host, *args, **kwargs):
        if host is not None and str(host) not in _LOCAL:
            attempts.append(repr(host))
            raise ExternalNetworkBlocked(f"test dış adres çözümlemeye çalıştı: {host!r}")
        return real_getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    yield
    # Kaynak kodu istisnayı yutsa bile (ör. `except Exception`) deneme kaydedilir ve test kırılır.
    if attempts:
        pytest.fail("network işaretsiz test dış ağa çıkmaya çalıştı: " + ", ".join(attempts[:5]))
