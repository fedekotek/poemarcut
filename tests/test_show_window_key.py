"""Tests for the show window key: it brings PoEMarcut to the front from anywhere, and never touches the game."""

import logging

import pytest
from pynput.keyboard import Key

from poemarcut import focus, keyboard, settings
from poemarcut.keyboard import HotkeyEvent
from poemarcut.ui.window import MainWindow
from tests.test_keyboard_currency_switch import FakeGame, _item
from tests.test_ui import sm, window  # noqa: F401  (fixtures)


def _set_show_key(value: str) -> None:
    settings.settings_manager.settings.keys.show_window_key = value  # type: ignore[attr-defined]


def test_show_window_key_is_off_by_default() -> None:
    assert settings.KeySettings().show_window_key == ""


def test_show_window_key_works_when_poe_is_not_the_active_window(monkeypatch: pytest.MonkeyPatch) -> None:
    game = FakeGame(monkeypatch, item_text=_item("1 divine"), dialog_price="1")
    monkeypatch.setattr(keyboard, "is_poe_game_window", lambda: False)
    _set_show_key("f7")

    keyboard.on_release(key=Key.f7)
    keyboard.on_release(key=Key.f3)  # game keys stay gated by the focus check

    assert [e.kind for e in game.events] == ["show_window"]
    assert game.hotkeys == []
    assert game.clipboard_reads == 0


def test_show_window_key_works_in_the_game_without_touching_it(monkeypatch: pytest.MonkeyPatch) -> None:
    game = FakeGame(monkeypatch, item_text=_item("1 divine"), dialog_price="1")
    _set_show_key("f7")

    keyboard.on_release(key=Key.f7)

    assert [e.kind for e in game.events] == ["show_window"]
    assert (game.hotkeys, game.pasted, game.dialog_open, game.clipboard_reads) == ([], [], False, 0)


def test_unset_show_window_key_does_nothing_and_logs_no_error(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    game = FakeGame(monkeypatch, item_text=_item("1 divine"), dialog_price="1")
    _set_show_key("")
    keyboard._cached_key_strs.clear()  # parse the bindings again, as after a settings change

    with caplog.at_level(logging.WARNING, logger="poemarcut.keyboard"):
        keyboard.on_release(key=Key.f7)
        keyboard.on_release(key=Key.f1)

    assert [e.kind for e in game.events] == ["copied"]
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR]


def test_show_window_key_keeps_the_copied_item(monkeypatch: pytest.MonkeyPatch) -> None:
    game = FakeGame(monkeypatch, item_text=_item("1 divine"), dialog_price="1")
    _set_show_key("f7")

    keyboard.on_release(key=Key.f1)
    keyboard.on_release(key=Key.f7)
    keyboard.on_release(key=Key.f2)
    keyboard.on_release(key=Key.f3)

    assert game.pasted == ["27"]


def test_controller_turns_the_event_into_a_signal_only(window: MainWindow) -> None:  # noqa: F811
    c = window.c
    shown: list[bool] = []
    events: list[HotkeyEvent] = []
    c.show_window_requested.connect(lambda: shown.append(True))
    c.event_received.connect(events.append)
    c._on_event(HotkeyEvent("copied", "", "Hate Corona", 1, "chaos"))
    events.clear()
    window.toast.hide()

    c._on_event(HotkeyEvent("show_window", "Show PoEMarcut"))

    assert shown == [True]
    assert events == []  # no pop-up, sound or Recent row
    assert c.last_copied is not None  # the hotkeys still remember the copied item
    assert not window.toast.isVisible()


def test_window_comes_back_from_the_tray(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    fronted: list[int] = []
    monkeypatch.setattr(focus, "bring_to_front", lambda hwnd: fronted.append(hwnd) or True)
    window.hide()

    window.c._event_from_worker.emit(HotkeyEvent("show_window", "Show PoEMarcut"))

    assert window.isVisible()
    assert not window.isMinimized()
    assert fronted == [int(window.winId())]


def test_window_does_not_come_back_while_quitting(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    monkeypatch.setattr(focus, "bring_to_front", lambda _hwnd: True)
    window.hide()
    window._quitting = True

    window.bring_to_front()

    assert not window.isVisible()
    window._quitting = False


def test_bring_to_front_is_a_no_op_off_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(focus.platform, "system", lambda: "Linux")
    assert focus.bring_to_front(1234) is False


def test_hotkeys_page_has_the_show_window_key(window: MainWindow) -> None:  # noqa: F811
    page = window.hotkeys
    field = page.fields["show_window_key"]

    assert page.rows["show_window_key"].label.text() == "Show PoEMarcut"
    assert field.text() == "Not set"
    assert page.clear_show_window.isHidden()

    field.captured.emit("f7")

    assert window.sm.settings.keys.show_window_key == "f7"
    assert field.text() == "F7"
    assert not page.clear_show_window.isHidden()

    page.clear_show_window.click()

    assert window.sm.settings.keys.show_window_key == ""
    assert field.text() == "Not set"
    assert page.clear_show_window.isHidden()


def test_show_window_key_clashes_are_refused_both_ways(window: MainWindow) -> None:  # noqa: F811
    page = window.hotkeys

    page._save(window.sm, "show_window_key", "f3")
    assert window.sm.settings.keys.show_window_key == ""
    assert "already used" in page.subtitle.text()

    page._save(window.sm, "show_window_key", "f7")
    page._save(window.sm, "copyitem_key", "f7")
    assert window.sm.settings.keys.copyitem_key == "f1"
    assert "already used" in page.subtitle.text()
