"""Tests that F3 prices from what the currency store holds now and never waits on the network."""

import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from pynput.keyboard import Key

from poemarcut import currency, keyboard
from tests.test_keyboard_currency_switch import FakeGame, _item, fake_prices

REAL_CACHED_PRICES = currency.cached_prices


@pytest.fixture(autouse=True)
def _fresh_store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("POEMARCUT_HOME", str(tmp_path))
    currency.store.clear()
    yield
    currency.store.clear()
    keyboard._last_price, keyboard._last_type, keyboard._last_item_name = None, None, None


def _game_on_the_real_store(monkeypatch: pytest.MonkeyPatch, item_text: str, dialog_price: str) -> FakeGame:
    """Return a FakeGame whose F3 reads `currency.store`, as in the app."""
    game = FakeGame(monkeypatch, item_text=item_text, dialog_price=dialog_price)
    monkeypatch.setattr(currency, "cached_prices", REAL_CACHED_PRICES)
    return game


def _reprice(game: FakeGame) -> None:
    """F1 on the item, F2 to open its price dialog, then F3."""
    game.dialog_open = False
    keyboard.on_release(key=Key.f1)
    keyboard.on_release(key=Key.f2)
    keyboard.on_release(key=Key.f3)


def test_f3_takes_one_price_snapshot_per_press(monkeypatch: pytest.MonkeyPatch) -> None:
    game = FakeGame(monkeypatch, item_text=_item("1 divine"), dialog_price="1")

    _reprice(game)

    assert game.price_snapshots == 1
    assert game.pasted == ["27"]


def test_f3_uses_old_prices_without_downloading(monkeypatch: pytest.MonkeyPatch) -> None:
    game = _game_on_the_real_store(monkeypatch, _item("1 divine"), "1")
    old = fake_prices()
    currency.store._by_league["Standard"] = currency.PriceData(
        league="Standard", primary=old.primary, currencies=old.currencies, fetched_at=time.time() - 3 * currency.REFRESH_AFTER_S
    )

    def no_download(_league: str) -> None:
        raise AssertionError

    monkeypatch.setattr(currency.CurrencyStore, "_download", staticmethod(no_download))

    _reprice(game)

    assert game.pasted == ["27"]
    assert [e.kind for e in game.events] == ["copied", "repriced"]


def test_f3_does_not_wait_for_a_running_download(monkeypatch: pytest.MonkeyPatch) -> None:
    game = _game_on_the_real_store(monkeypatch, _item("1 divine"), "1")
    currency.store._by_league["Standard"] = fake_prices()
    started, release = threading.Event(), threading.Event()

    def slow_download(_league: str) -> currency.PriceData | None:
        started.set()
        release.wait(timeout=10)
        return None

    monkeypatch.setattr(currency.CurrencyStore, "_download", staticmethod(slow_download))
    refresh = threading.Thread(target=lambda: currency.store.get("Standard", force=True))
    refresh.start()
    try:
        assert started.wait(timeout=5)
        begin = time.monotonic()
        _reprice(game)
        took = time.monotonic() - begin
    finally:
        release.set()
        refresh.join(timeout=5)

    assert game.pasted == ["27"]
    assert took < 1.0  # with the download still running


def test_f3_without_any_prices_says_so_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    game = _game_on_the_real_store(monkeypatch, _item("1 divine"), "1")  # 1 divine can only go lower in chaos

    _reprice(game)

    assert game.pasted == []
    assert [e.kind for e in game.events] == ["copied", "warning"]
    assert game.events[-1].message == "Can't lower 1 Divine Orb yet: no currency prices. Refresh prices in PoEMarcut."


def test_f3_without_any_prices_still_cuts_in_the_same_currency(monkeypatch: pytest.MonkeyPatch) -> None:
    game = _game_on_the_real_store(monkeypatch, _item("20 chaos"), "20")

    _reprice(game)

    assert game.pasted == ["18"]
    assert game.arrows == []
