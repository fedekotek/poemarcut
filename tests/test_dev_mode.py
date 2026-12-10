"""Tests for developer mode's one-key reprice (combo_key).

Developer mode breaks GGG's one-action-per-key-press rule on purpose, so it must stay off
by default and the combo key must do nothing until the user turns it on.
"""

from collections.abc import Iterator

import pytest
from pynput.keyboard import Key

from poemarcut import keyboard, settings
from tests.test_keyboard_currency_switch import FakeGame, _expected_arrows, _item


@pytest.fixture(autouse=True)
def _reset_state() -> Iterator[None]:
    yield
    keyboard._last_price, keyboard._last_type, keyboard._last_item_name = None, None, None


def _dev_mode(on: bool) -> None:  # noqa: FBT001
    settings.settings_manager.settings.logic.dev_mode = on  # type: ignore[attr-defined]


def test_dev_mode_is_off_by_default() -> None:
    assert settings.LogicSettings().dev_mode is False
    assert settings.KeySettings().combo_key == "f5"


def test_combo_key_does_nothing_while_dev_mode_is_off(monkeypatch: pytest.MonkeyPatch) -> None:
    game = FakeGame(monkeypatch, item_text=_item("1 divine"), dialog_price="1")

    keyboard.on_release(key=Key.f5)

    assert game.hotkeys == []
    assert game.dialog_open is False
    assert game.pasted == []
    assert game.clipboard_reads == 0
    assert game.events == []


def test_combo_key_copies_opens_and_reprices_in_dev_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    game = FakeGame(monkeypatch, item_text=_item("1 divine"), dialog_price="1")
    _dev_mode(on=True)

    keyboard.on_release(key=Key.f5)

    assert game.dialog_open is True
    assert game.pasted == ["27"]  # same result as F1 -> F2 -> F3
    assert game.arrows == _expected_arrows("divine", "chaos")
    assert [e.kind for e in game.events] == ["copied", "repriced"]


def test_combo_key_stops_when_the_copy_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    game = FakeGame(monkeypatch, item_text="", dialog_price="1")
    _dev_mode(on=True)

    keyboard.on_release(key=Key.f5)

    assert game.dialog_open is False  # never right-clicks without a copied item
    assert game.pasted == []
    assert [e.kind for e in game.events] == ["warning"]


def test_normal_keys_stay_one_action_each_in_dev_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    game = FakeGame(monkeypatch, item_text=_item("1 chaos"), dialog_price="1")
    _dev_mode(on=True)

    keyboard.on_release(key=Key.f2)

    assert game.dialog_open is True
    assert game.hotkeys == []  # F2 still only right-clicks
    assert game.clipboard_reads == 0
