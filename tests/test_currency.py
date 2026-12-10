"""Tests for poe.ninja price parsing, caching and league listing (no network)."""

import json
import time
from pathlib import Path

import pytest
import requests

from poemarcut import currency

OVERVIEW = {
    "core": {
        "primary": "divine",
        "secondary": "chaos",
        "items": [
            {"id": "divine", "name": "Divine Orb", "image": "/gen/image/divine.png"},
            {"id": "chaos", "name": "Chaos Orb", "image": "/gen/image/chaos.png"},
            {"id": "exalted", "name": "Exalted Orb", "image": "/gen/image/exalted.png"},
        ],
    },
    "items": [{"id": "vaal", "name": "Vaal Orb", "image": "/gen/image/vaal.png"}],
    "lines": [
        {"id": "divine", "primaryValue": 1, "volumePrimaryValue": 900},
        {"id": "chaos", "primaryValue": 0.2, "volumePrimaryValue": 875},
        {"id": "exalted", "primaryValue": 0.002, "volumePrimaryValue": 600},
        {"id": "vaal", "primaryValue": 0.02, "volumePrimaryValue": 13},
        {"id": "broken", "primaryValue": "not a number"},
    ],
}


@pytest.fixture(autouse=True)
def _fresh_store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("POEMARCUT_HOME", str(tmp_path))
    currency.store.clear()


def test_parse_overview_reads_values_names_icons_and_volume() -> None:
    data = currency.parse_overview("Standard", OVERVIEW, fetched_at=100.0)

    assert data is not None
    assert data.primary == "divine"
    assert set(data.currencies) == {"divine", "chaos", "exalted", "vaal"}  # the broken line is skipped
    assert data.currencies["vaal"].name == "Vaal Orb"
    assert data.currencies["chaos"].image == "/gen/image/chaos.png"
    assert data.rate("divine", "chaos") == pytest.approx(5.0)
    assert data.rate("chaos", "exalted") == pytest.approx(100.0)


def test_parse_overview_rejects_unexpected_responses() -> None:
    assert currency.parse_overview("Standard", [], 0.0) is None
    assert currency.parse_overview("Standard", {"lines": []}, 0.0) is None


def test_low_volume_only_flags_thinly_traded_non_core_currencies() -> None:
    data = currency.parse_overview("Standard", OVERVIEW, fetched_at=100.0)
    assert data is not None

    assert data.is_low_volume("vaal")
    assert not data.is_low_volume("chaos")
    assert not data.is_low_volume("unknown")


def test_age_and_old_prices() -> None:
    data = currency.parse_overview("Standard", OVERVIEW, fetched_at=1000.0)
    assert data is not None

    assert data.age_seconds(now=1600.0) == pytest.approx(600.0)
    assert not data.is_old(now=1600.0)
    assert data.is_old(now=1000.0 + currency.OLD_AFTER_S + 1)
    assert currency.PriceData(league="Standard").is_old()


def test_rate_errors_for_missing_prices() -> None:
    with pytest.raises(LookupError):
        currency.PriceData(league="Standard").rate("divine", "chaos")
    data = currency.parse_overview("Standard", OVERVIEW, fetched_at=0.0)
    assert data is not None
    with pytest.raises(LookupError):
        data.rate("divine", "mirror")


def test_download_is_cached_and_reused(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    def fake_download(league: str) -> currency.PriceData | None:
        calls.append(league)
        currency._cache_file(league).write_text(json.dumps(OVERVIEW), encoding="utf-8")
        return currency.parse_overview(league, OVERVIEW, time.time())

    monkeypatch.setattr(currency.CurrencyStore, "_download", staticmethod(fake_download))

    first = currency.get_prices("Runes of Aldur")
    second = currency.get_prices("Runes of Aldur")
    assert calls == ["Runes of Aldur"]
    assert first.has_prices
    assert second is first

    currency.store.clear()  # a restart reads the cache file instead of downloading
    third = currency.get_prices("Runes of Aldur")
    assert calls == ["Runes of Aldur"]
    assert third.rate("divine", "chaos") == pytest.approx(5.0)


def test_failed_download_keeps_old_prices_and_marks_them(monkeypatch: pytest.MonkeyPatch) -> None:
    old = currency.parse_overview("Standard", OVERVIEW, fetched_at=time.time() - 2 * currency.REFRESH_AFTER_S)
    assert old is not None
    currency.store._by_league["Standard"] = old
    monkeypatch.setattr(currency.CurrencyStore, "_download", staticmethod(lambda _league: None))

    data = currency.get_prices("Standard")

    assert data.fetch_failed
    assert data.has_prices
    assert data.rate("divine", "chaos") == pytest.approx(5.0)


def test_no_download_without_autoupdate(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(_league: str) -> None:
        raise AssertionError

    monkeypatch.setattr(currency.CurrencyStore, "_download", staticmethod(fail))

    data = currency.get_prices("Standard", autoupdate=False)

    assert not data.has_prices
    assert not data.fetch_failed


class _Response:
    def __init__(self, payload: object) -> None:
        self.payload = payload
        self.content = b"png"

    def raise_for_status(self) -> None:
        return None

    def json(self) -> object:
        return self.payload


def test_get_leagues_lists_current_and_old_public_leagues(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = {
        "economyLeagues": [{"name": "Standard"}, {"name": "Hardcore"}],
        "oldEconomyLeagues": [{"name": "Runes of Aldur"}, {"name": "Secret", "isPrivate": True}, {"name": "Standard"}],
    }
    monkeypatch.setattr(currency.requests, "get", lambda *_a, **_k: _Response(payload))

    assert currency.get_leagues() == ["Standard", "Hardcore", "Runes of Aldur"]


def test_get_leagues_returns_none_on_network_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_a: object, **_k: object) -> None:
        raise requests.ConnectionError

    monkeypatch.setattr(currency.requests, "get", boom)

    assert currency.get_leagues() is None


def test_icon_file_downloads_once_and_only_from_ggg(monkeypatch: pytest.MonkeyPatch) -> None:
    urls: list[str] = []

    def fake_get(url: str, **_kwargs: object) -> _Response:
        urls.append(url)
        return _Response({})

    monkeypatch.setattr(currency.requests, "get", fake_get)

    first = currency.icon_file("chaos", "/gen/image/chaos.png")
    second = currency.icon_file("chaos", "/gen/image/chaos.png")
    assert first is not None
    assert first == second
    assert urls == ["https://web.poecdn.com/gen/image/chaos.png"]
    assert currency.icon_file("evil", "https://example.com/x.png") is None
