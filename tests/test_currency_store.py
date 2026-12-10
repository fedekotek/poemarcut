"""Tests for the currency store's locking (downloads outside the lock, one at a time) and its atomic cache file."""

import json
import threading
import time
from pathlib import Path

import pytest

from poemarcut import currency
from tests.test_currency import OVERVIEW


@pytest.fixture(autouse=True)
def _fresh_store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("POEMARCUT_HOME", str(tmp_path))
    currency.store.clear()


class _SlowDownload:
    """A download that blocks until the test lets it finish, counting calls."""

    def __init__(self, result: currency.PriceData | None) -> None:
        self.result = result
        self.calls = 0
        self.started = threading.Event()
        self.release = threading.Event()

    def __call__(self, _league: str) -> currency.PriceData | None:
        self.calls += 1
        self.started.set()
        self.release.wait(timeout=10)
        return self.result


def _prices(fetched_at: float) -> currency.PriceData:
    data = currency.parse_overview("Standard", OVERVIEW, fetched_at=fetched_at)
    assert data is not None
    return data


def test_cached_answers_at_once_while_a_download_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    old = _prices(time.time() - 2 * currency.REFRESH_AFTER_S)
    currency.store._by_league["Standard"] = old
    download = _SlowDownload(_prices(time.time()))
    monkeypatch.setattr(currency.CurrencyStore, "_download", staticmethod(download))
    worker = threading.Thread(target=lambda: currency.store.get("Standard"))
    worker.start()
    try:
        assert download.started.wait(timeout=5)
        begin = time.monotonic()
        held = currency.cached_prices("Standard")
        took = time.monotonic() - begin
    finally:
        download.release.set()
        worker.join(timeout=5)

    assert held is old  # the old prices, not a wait for the new ones
    assert took < 0.5
    assert currency.cached_prices("Standard") is download.result  # stored once it finished


def test_cached_never_downloads(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_download(_league: str) -> None:
        raise AssertionError

    monkeypatch.setattr(currency.CurrencyStore, "_download", staticmethod(no_download))

    held = currency.cached_prices("Standard")

    assert not held.has_prices
    assert not held.fetch_failed


def test_cached_reads_the_cache_file(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(currency.CurrencyStore, "_download", staticmethod(lambda _league: None))
    currency._cache_file("Standard").write_text(json.dumps(OVERVIEW), encoding="utf-8")

    assert currency.cached_prices("Standard").rate("divine", "chaos") == pytest.approx(5.0)


def test_two_callers_share_one_download(monkeypatch: pytest.MonkeyPatch) -> None:
    download = _SlowDownload(_prices(time.time()))
    monkeypatch.setattr(currency.CurrencyStore, "_download", staticmethod(download))
    results: list[currency.PriceData] = []
    first = threading.Thread(target=lambda: results.append(currency.store.get("Standard", force=True)))
    second = threading.Thread(target=lambda: results.append(currency.store.get("Standard", force=True)))
    first.start()
    assert download.started.wait(timeout=5)
    running = currency.store._in_flight["Standard"]
    waiting = threading.Event()
    real_wait = running.wait

    def watched_wait(timeout: float | None = None) -> bool:
        waiting.set()
        return real_wait(timeout)

    monkeypatch.setattr(running, "wait", watched_wait)
    second.start()
    assert waiting.wait(timeout=5)  # the second caller waits for the running download
    download.release.set()
    first.join(timeout=5)
    second.join(timeout=5)

    assert download.calls == 1
    assert len(results) == 2
    assert results[0] is download.result
    assert results[1] is download.result


def test_a_crashing_download_does_not_block_the_next_one(monkeypatch: pytest.MonkeyPatch) -> None:
    def crash(_league: str) -> None:
        raise RuntimeError

    monkeypatch.setattr(currency.CurrencyStore, "_download", staticmethod(crash))
    with pytest.raises(RuntimeError):
        currency.store.get("Standard", force=True)

    assert currency.cached_prices("Standard").fetch_failed  # counted as a failed download
    fresh = _prices(time.time())
    monkeypatch.setattr(currency.CurrencyStore, "_download", staticmethod(lambda _league: fresh))

    assert currency.store.get("Standard", force=True) is fresh


def test_cache_file_is_replaced_whole(tmp_path: Path) -> None:
    target = tmp_path / "prices.json"
    target.write_text("old", encoding="utf-8")

    currency._write_text_atomic(target, '{"new": true}')

    assert target.read_text(encoding="utf-8") == '{"new": true}'
    assert sorted(p.name for p in tmp_path.iterdir()) == ["prices.json"]  # no temp file left behind


def test_cache_file_falls_back_to_writing_in_place(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "prices.json"
    target.write_text("old", encoding="utf-8")

    def refuse(_self: Path, _target: Path) -> Path:
        raise PermissionError

    monkeypatch.setattr(Path, "replace", refuse)

    currency._write_text_atomic(target, "new")

    assert target.read_text(encoding="utf-8") == "new"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["prices.json"]


def test_download_saves_the_cache_file(monkeypatch: pytest.MonkeyPatch) -> None:
    class _Response:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> object:
            return OVERVIEW

    monkeypatch.setattr(currency.requests, "get", lambda *_a, **_k: _Response())

    data = currency.store.get("Standard", force=True)

    assert data.has_prices
    path = currency._cache_file("Standard")
    assert json.loads(path.read_text(encoding="utf-8")) == OVERVIEW
    assert [p.name for p in path.parent.iterdir() if p.name.endswith(".tmp")] == []
