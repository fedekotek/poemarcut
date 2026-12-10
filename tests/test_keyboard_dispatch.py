"""Tests for hotkey dispatch: errors reach the user, a price of 0 is explained, one listener at a time."""

import logging
from collections.abc import Iterator

import pytest
from pynput.keyboard import Key

from poemarcut import hotkeys, keyboard
from tests.test_keyboard_currency_switch import FakeGame, _item
from tests.test_keyboard_listener_worker import FakeListener


class _UnexpectedError(Exception):
    """Something no handler expects (not in the old fixed list of caught exceptions)."""


@pytest.fixture(autouse=True)
def _reset_state() -> Iterator[None]:
    yield
    keyboard._last_price, keyboard._last_type, keyboard._last_item_name = None, None, None


def test_any_exception_in_a_hotkey_shows_an_error_and_keeps_listening(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    game = FakeGame(monkeypatch, item_text=_item("1 divine"), dialog_price="1")

    def broken_right_click() -> None:
        raise _UnexpectedError

    monkeypatch.setattr(keyboard.pyautogui, "rightClick", broken_right_click)
    with caplog.at_level(logging.ERROR, logger="poemarcut.keyboard"):
        assert keyboard.on_release(key=Key.f2) is True

    assert [e.kind for e in game.events] == ["error"]
    assert "poemarcut.log" in game.events[0].message
    assert "_UnexpectedError" in caplog.text  # the traceback is in the log


def test_pyautogui_fail_safe_shows_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    game = FakeGame(monkeypatch, item_text=_item("1 divine"), dialog_price="1")

    def fail_safe(*_keys: str) -> None:
        raise keyboard.pyautogui.FailSafeException

    monkeypatch.setattr(keyboard.pyautogui, "hotkey", fail_safe)

    assert keyboard.on_release(key=Key.f1) is True

    assert [e.kind for e in game.events] == ["error"]
    assert "corner" in game.events[0].message


def test_price_box_of_zero_shows_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    game = FakeGame(monkeypatch, item_text="", dialog_price="0")
    game.dialog_open = True

    keyboard.on_release(key=Key.f3)

    assert game.pasted == []
    assert [e.kind for e in game.events] == ["error"]
    assert game.events[0].message == "Price box says 0, so there's nothing to lower."


def test_messages_name_keys_like_the_window(monkeypatch: pytest.MonkeyPatch) -> None:
    game = FakeGame(monkeypatch, item_text="", dialog_price="1")
    keyboard.settings.settings_manager.settings.keys.copyitem_key = "page_up"  # type: ignore[attr-defined]

    keyboard.on_release(key=Key.page_up)

    assert game.events[0].message.startswith("Page Up didn't copy an item.")


@pytest.fixture
def fake_listener(monkeypatch: pytest.MonkeyPatch) -> Iterator[keyboard.KeyboardListenerManager]:
    FakeListener.instances.clear()
    monkeypatch.setattr(keyboard, "Listener", FakeListener)
    manager = keyboard.KeyboardListenerManager()
    yield manager
    manager.stop()


def test_starting_again_stops_the_running_listener(fake_listener: keyboard.KeyboardListenerManager) -> None:
    first = fake_listener.start()
    second = fake_listener.start()

    assert first is not None
    assert second is not None
    assert first is not second
    assert first.stopped  # type: ignore[attr-defined]
    assert not second.stopped  # type: ignore[attr-defined]


def test_start_logs_the_right_click_backend(
    fake_listener: keyboard.KeyboardListenerManager, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(keyboard, "pydirectinput", None)
    with caplog.at_level(logging.INFO, logger="poemarcut.keyboard"):
        fake_listener.start()

    assert [r.getMessage() for r in caplog.records if "Right clicks use" in r.getMessage()] == ["Hotkeys on. Right clicks use pyautogui."]


def test_key_parsing_is_still_importable_from_keyboard() -> None:
    assert keyboard.keyorkeycode_from_str is hotkeys.keyorkeycode_from_str
    assert keyboard.keyorkeycode_from_str("f3") == ("special", Key.f3)
