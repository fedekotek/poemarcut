"""Tests for the double-press guard: an accidental double tap on the reprice key must not cut the price twice."""

import logging

import pytest
from pynput.keyboard import Key

from poemarcut import keyboard, settings
from tests.test_keyboard_currency_switch import FakeGame, _item


class _Clock:
    """A clock for the guard that only moves when the test says so."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.now = 1000.0
        monkeypatch.setattr(keyboard, "_now", lambda: self.now)


def _open_and_reprice(game: FakeGame) -> None:
    """F1 on the item, F2 to open its price dialog, then F3."""
    game.dialog_open = False
    keyboard.on_release(key=Key.f1)
    keyboard.on_release(key=Key.f2)
    keyboard.on_release(key=Key.f3)


def test_guard_window_is_a_module_constant() -> None:
    assert pytest.approx(0.6) == keyboard.REPRICE_REPEAT_GUARD


def test_double_tap_on_the_reprice_key_cuts_once(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    game = FakeGame(monkeypatch, item_text=_item("100 chaos"), dialog_price="100")
    clock = _Clock(monkeypatch)

    _open_and_reprice(game)
    reads, sent = game.clipboard_reads, len(game.hotkeys)
    clock.now += 0.2
    with caplog.at_level(logging.INFO, logger="poemarcut.keyboard"):
        keyboard.on_release(key=Key.f3)

    assert game.pasted == ["90"]
    assert [e.kind for e in game.events] == ["copied", "repriced"]  # the ignored press says nothing
    assert (game.clipboard_reads, len(game.hotkeys)) == (reads, sent)  # and does nothing in the game
    assert "double tap" in caplog.text


def test_second_press_a_second_later_cuts_again(monkeypatch: pytest.MonkeyPatch) -> None:
    game = FakeGame(monkeypatch, item_text=_item("100 chaos"), dialog_price="100")
    clock = _Clock(monkeypatch)

    _open_and_reprice(game)
    clock.now += 1.0
    keyboard.on_release(key=Key.f3)  # the dialog still shows 100, so it cuts in place again

    assert game.pasted == ["90", "90"]


def test_the_window_counts_from_when_the_reprice_finished(monkeypatch: pytest.MonkeyPatch) -> None:
    game = FakeGame(monkeypatch, item_text=_item("100 chaos"), dialog_price="100")
    clock = _Clock(monkeypatch)
    real_paste = game._hotkey

    def slow_paste(*keys: str) -> None:
        real_paste(*keys)
        if keys == ("ctrl", "v"):
            clock.now += 2.0  # this reprice takes a long time to finish

    monkeypatch.setattr(keyboard.pyautogui, "hotkey", slow_paste)
    _open_and_reprice(game)
    clock.now += 0.3  # queued right behind it: still a double tap
    keyboard.on_release(key=Key.f3)

    assert game.pasted == ["90"]


def test_another_hotkey_in_between_is_not_a_double_tap(monkeypatch: pytest.MonkeyPatch) -> None:
    game = FakeGame(monkeypatch, item_text=_item("100 chaos"), dialog_price="100")
    clock = _Clock(monkeypatch)

    _open_and_reprice(game)
    clock.now += 0.1
    _open_and_reprice(game)  # a fast player on the next item: F1, F2, F3 within the window

    assert game.pasted == ["90", "90"]


def test_double_tap_on_the_dev_mode_combo_key_cuts_once(monkeypatch: pytest.MonkeyPatch) -> None:
    game = FakeGame(monkeypatch, item_text=_item("1 divine"), dialog_price="1")
    settings.settings_manager.settings.logic.dev_mode = True  # type: ignore[attr-defined]
    clock = _Clock(monkeypatch)

    keyboard.on_release(key=Key.f5)
    game.dialog_open = False  # Enter closed the dialog, so a second press would copy, open and cut again
    clock.now += 0.2
    keyboard.on_release(key=Key.f5)

    assert game.pasted == ["27"]
    assert [e.kind for e in game.events] == ["copied", "repriced"]


def test_reprice_then_combo_key_at_once_is_one_cut(monkeypatch: pytest.MonkeyPatch) -> None:
    game = FakeGame(monkeypatch, item_text=_item("100 chaos"), dialog_price="100")
    settings.settings_manager.settings.logic.dev_mode = True  # type: ignore[attr-defined]
    clock = _Clock(monkeypatch)

    _open_and_reprice(game)
    game.dialog_open = False
    clock.now += 0.2
    keyboard.on_release(key=Key.f5)  # both keys cut a price, so they share the guard

    assert game.pasted == ["90"]
