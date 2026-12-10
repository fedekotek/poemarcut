"""Tests for the "Waiting for PoE2" status: the controller's game check and the sidebar card (offscreen)."""

from collections.abc import Iterator

import pytest
from PyQt6.QtGui import QFont, QPainter
from PyQt6.QtWidgets import QApplication

from poemarcut import focus, settings
from poemarcut.ui import theme
from poemarcut.ui.controller import GAME_CHECK_MS, Controller
from poemarcut.ui.theme import AMBER, INK2, INK3, LIVE
from poemarcut.ui.window import MainWindow
from tests.test_ui import sm  # noqa: F401  (fixture)


@pytest.fixture
def win(qapp: QApplication, sm: settings.SettingsManager) -> Iterator[MainWindow]:  # noqa: ARG001, F811
    controller = Controller(sm)
    w = MainWindow(controller)
    controller.start(network=False, hotkeys=False)
    controller._set_hotkeys_state(enabled=True)  # without a real keyboard listener
    yield w
    controller.shutdown()
    w.toast.hide()
    if w.tray is not None:
        w.tray.hide()
    w.hide()
    w.deleteLater()


def test_controller_emits_only_when_the_game_starts_or_stops(qapp: QApplication, sm: settings.SettingsManager, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: ARG001, F811
    running = [True]
    monkeypatch.setattr(focus, "is_poe_running", lambda: running[0])
    c = Controller(sm)
    seen: list[bool] = []
    c.game_running_changed.connect(seen.append)

    c.check_game()
    assert seen == []  # starts as running: no change
    running[0] = False
    c.check_game()
    c.check_game()
    assert seen == [False]
    assert c.game_running is False
    running[0] = True
    c.check_game()
    c.check_game()
    assert seen == [False, True]


def test_controller_checks_on_start_and_then_on_a_slow_timer(qapp: QApplication, sm: settings.SettingsManager, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: ARG001, F811
    monkeypatch.setattr(focus, "is_poe_running", lambda: False)
    c = Controller(sm)
    assert not c._game_timer.isActive()  # nothing runs before start

    c.start(network=False, hotkeys=False)

    assert c.game_running is False  # checked right away
    assert c._game_timer.isActive()
    assert c._game_timer.interval() == GAME_CHECK_MS >= 5000
    c.shutdown()
    assert not c._game_timer.isActive()


def test_card_says_hotkeys_on_while_the_game_runs(win: MainWindow) -> None:
    win.c._set_game_running(running=True)
    assert win.sidebar.status_text() == ("Hotkeys on", "F6 to pause")
    assert win.sidebar.status_dot() == (LIVE, True)


def test_card_waits_for_the_game_with_a_grey_dot(win: MainWindow) -> None:
    win.c._set_game_running(running=False)
    assert win.sidebar.status_text() == ("Waiting for PoE2", "Hotkeys on")
    assert win.sidebar.status_dot() == (INK2, False)

    win.c._set_hotkeys_state(enabled=False)
    assert win.sidebar.status_text() == ("Hotkeys paused", "Switch on to use")  # paused wins over waiting
    assert win.sidebar.status_dot() == (INK3, False)


def test_dev_mode_amber_wins_over_waiting(win: MainWindow) -> None:
    win.c._set_game_running(running=False)
    win.sm.update("logic", dev_mode=True)
    assert win.sidebar.status_text() == ("Hotkeys on", "Dev mode on")
    assert win.sidebar.status_dot() == (AMBER, True)


def test_card_repaints_when_the_game_starts(win: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []
    monkeypatch.setattr(win.sidebar, "update", lambda: calls.append(1))
    win.c._set_game_running(running=False)
    assert calls


def test_card_text_stops_before_the_toggle(win: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    real = theme.text
    win.resize(900, 640)
    win.show()
    QApplication.processEvents()
    card_top = win.sidebar._card_rect().top()
    stop = win.sidebar.toggle.geometry().left()
    rights: list[tuple[str, float]] = []

    def spy(p: QPainter, x: float, y: float, s: str, f: QFont, c: object, align: str = "l") -> float:  # noqa: PLR0913, PLR0917
        adv = real(p, x, y, s, f, c, align)  # type: ignore[arg-type]
        if y in {card_top + 22, card_top + 38}:  # the card's two lines
            rights.append((s, x + adv))
        return adv

    monkeypatch.setattr(theme, "text", spy)
    states = [  # name, game running, dev mode, hotkeys on, stop key
        ("on", True, False, True, "f6"),
        ("waiting", False, False, True, "f6"),
        ("dev", True, True, True, "f6"),
        ("paused", True, False, False, "f6"),
        ("long key", True, False, True, "scroll_lock"),
    ]
    for name, game, dev, on, key in states:
        win.c._set_game_running(running=game)
        win.sm.update("logic", dev_mode=dev)
        win.sm.update("keys", stop_key=key)
        win.c._set_hotkeys_state(enabled=on)
        rights.clear()
        win.sidebar.grab()  # paints the sidebar
        assert len(rights) == 2, name
        assert all(right <= stop - 4 for _s, right in rights), (name, rights)
