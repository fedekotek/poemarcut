"""Tests for the foreground-window gate in `keyboard.on_release`.

Hotkeys only act while PoE2 is the active window, and keys that aren't hotkeys never ask which
window is active. Every test plays against the FakeGame from test_keyboard_currency_switch, so no
real key, click or clipboard change reaches the machine running the tests.
"""

from collections.abc import Iterator

import pytest
from pynput.keyboard import Key, KeyCode

from poemarcut import keyboard
from tests.test_keyboard_currency_switch import FakeGame, _item


@pytest.fixture(autouse=True)
def _reset_state() -> Iterator[None]:
    yield
    keyboard._last_price, keyboard._last_type, keyboard._last_item_name = None, None, None


def _count_window_checks(monkeypatch: pytest.MonkeyPatch, *, active: bool) -> list[bool]:
    """Replace the window check with one that records each call and answers `active`."""
    checks: list[bool] = []

    def check() -> bool:
        checks.append(active)
        return active

    monkeypatch.setattr(keyboard, "is_poe_game_window", check)
    return checks


def test_rejected_focus_blocks_stop_key(monkeypatch: pytest.MonkeyPatch) -> None:
    FakeGame(monkeypatch, item_text=_item("1 divine"), dialog_price="1")
    monkeypatch.setattr(keyboard, "is_poe_game_window", lambda: False)

    assert keyboard.on_release(key=Key.f6) is True  # listener keeps running; stop_key had no effect


def test_rejected_focus_blocks_calcprice_and_leaves_state_untouched(monkeypatch: pytest.MonkeyPatch) -> None:
    game = FakeGame(monkeypatch, item_text=_item("42 chaos"), dialog_price="42")
    game.dialog_open = True
    monkeypatch.setattr(keyboard, "is_poe_game_window", lambda: False)
    keyboard._last_price, keyboard._last_type = 42, "chaos"

    keyboard.on_release(key=Key.f3)

    assert (game.hotkeys, game.clipboard_reads, game.pasted, game.presses) == ([], 0, [], [])
    assert (keyboard._last_price, keyboard._last_type) == (42, "chaos")
    assert game.events == []


def test_authorized_focus_allows_calcprice_to_proceed(monkeypatch: pytest.MonkeyPatch) -> None:
    game = FakeGame(monkeypatch, item_text="", dialog_price="100")
    game.dialog_open = True

    keyboard.on_release(key=Key.f3)

    assert game.hotkeys[0] == ("ctrl", "c")
    assert game.clipboard_reads == 1
    assert game.pasted == ["90"]
    assert game.presses == []  # "Reprice also confirms" is off by default, so F3 doesn't press Enter


def test_confirm_key_presses_enter_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    game = FakeGame(monkeypatch, item_text="", dialog_price="100")
    game.dialog_open = True

    keyboard.on_release(key=Key.f4)

    assert game.presses == ["enter"]
    assert (game.hotkeys, game.clipboard_reads, game.pasted) == ([], 0, [])


def test_other_keys_never_check_the_active_window(monkeypatch: pytest.MonkeyPatch) -> None:
    """Typing in chat or another program must not query the foreground process on every key release."""
    game = FakeGame(monkeypatch, item_text=_item("1 divine"), dialog_price="1")
    checks = _count_window_checks(monkeypatch, active=True)

    for key in (KeyCode.from_char("a"), KeyCode.from_char("1"), Key.space, Key.enter, Key.shift, Key.f12):
        assert keyboard.on_release(key=key) is True

    assert checks == []
    assert (game.hotkeys, game.presses, game.events) == ([], [], [])


def test_hotkeys_still_check_the_active_window(monkeypatch: pytest.MonkeyPatch) -> None:
    game = FakeGame(monkeypatch, item_text=_item("1 divine"), dialog_price="1")
    checks = _count_window_checks(monkeypatch, active=True)

    keyboard.on_release(key=Key.f2)

    assert checks == [True]
    assert game.dialog_open

