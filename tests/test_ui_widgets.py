"""Tests for widget behaviour (mouse-wheel guard) and the window's pop-up and hotkey-card rules."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from PyQt6.QtCore import QPoint, QPointF, Qt
from PyQt6.QtGui import QWheelEvent
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QDoubleSpinBox,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from poemarcut import currency, settings
from poemarcut.keyboard import HotkeyEvent
from poemarcut.ui.controller import Controller
from poemarcut.ui.widgets import ChevronCombo, guard_wheel, spin_box
from poemarcut.ui.window import MainWindow

OVERVIEW = {
    "core": {"primary": "divine", "items": [{"id": "divine", "name": "Divine Orb"}, {"id": "chaos", "name": "Chaos Orb"}]},
    "items": [{"id": "exalted", "name": "Exalted Orb"}],
    "lines": [
        {"id": "divine", "primaryValue": 1},
        {"id": "chaos", "primaryValue": 0.1947},
        {"id": "exalted", "primaryValue": 0.001858},
    ],
}


def _wheel(widget: QWidget, *, up: bool = True) -> QWheelEvent:
    """Send one wheel notch straight to a widget.

    Args:
        widget (QWidget): Receiver.
        up (bool): Scroll up (True) or down.

    Returns:
        QWheelEvent: The event, to inspect whether it was accepted.

    """
    pos = QPointF(widget.width() / 2, widget.height() / 2)
    delta = QPoint(0, 120 if up else -120)
    event = QWheelEvent(
        pos,
        QPointF(widget.mapToGlobal(pos)),
        QPoint(0, 0),
        delta,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,  # noqa: FBT003
    )
    QApplication.sendEvent(widget, event)
    return event


@pytest.fixture
def scroll_page(qapp: QApplication) -> Iterator[tuple[QScrollArea, QWidget]]:
    """Build a scrollable page with a tall body, like the settings pages.

    Args:
        qapp (QApplication): The app.

    Yields:
        tuple[QScrollArea, QWidget]: The scroll area and its body.

    """
    area = QScrollArea()
    body = QWidget()
    body.setMinimumHeight(2000)
    QVBoxLayout(body)
    area.setWidget(body)
    area.setWidgetResizable(True)
    area.resize(300, 200)
    area.show()
    qapp.processEvents()
    yield area, body
    area.hide()
    area.deleteLater()


def test_unfocused_number_box_ignores_the_wheel(qapp: QApplication, scroll_page: tuple[QScrollArea, QWidget]) -> None:
    _area, body = scroll_page
    box = spin_box(10, 1, 99, " %")
    body.layout().addWidget(box)
    qapp.processEvents()

    event = _wheel(box)

    assert box.value() == 10
    # Left unaccepted, so Qt hands a real (spontaneous) wheel event on to the scroll area. Synthesised
    # events like this one are never propagated by Qt 6, so the scrolling itself can't be checked here.
    assert not event.isAccepted()


def test_focused_number_box_still_takes_the_wheel(qapp: QApplication, scroll_page: tuple[QScrollArea, QWidget]) -> None:
    _area, body = scroll_page
    box = spin_box(10, 1, 99, " %")
    body.layout().addWidget(box)
    qapp.processEvents()
    box.hasFocus = lambda: True  # type: ignore[method-assign]  # offscreen windows don't reliably take focus

    _wheel(box)

    assert box.value() == 11


def test_guarded_fields_use_strong_focus(qapp: QApplication) -> None:  # noqa: ARG001
    double = QDoubleSpinBox()
    assert guard_wheel(double) is double
    for field in (spin_box(1, 1, 9), ChevronCombo(), double):
        assert field.focusPolicy() == Qt.FocusPolicy.StrongFocus


def test_unfocused_dropdown_ignores_the_wheel(qapp: QApplication, scroll_page: tuple[QScrollArea, QWidget]) -> None:
    _area, body = scroll_page
    combo = ChevronCombo()
    combo.addItems(["Standard", "Runes of Aldur", "Hardcore"])
    combo.setCurrentIndex(1)
    body.layout().addWidget(combo)
    qapp.processEvents()

    _wheel(combo, up=False)
    assert combo.currentIndex() == 1

    plain = QComboBox()  # sanity check: an unguarded dropdown would have changed
    plain.addItems(["a", "b", "c"])
    plain.setCurrentIndex(1)
    body.layout().addWidget(plain)
    qapp.processEvents()
    _wheel(plain, up=False)
    assert plain.currentIndex() == 2


@pytest.fixture
def sm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> settings.SettingsManager:
    """Create settings in a temp folder, with sample prices and no network.

    Args:
        tmp_path (Path): Temp folder.
        monkeypatch (pytest.MonkeyPatch): Patcher.

    Returns:
        settings.SettingsManager: The manager.

    """
    monkeypatch.setenv("POEMARCUT_HOME", str(tmp_path))
    monkeypatch.setattr(settings, "SETTINGS_FILE", tmp_path / "settings.yaml")
    currency.store.clear()
    prices = currency.parse_overview("Standard", OVERVIEW, fetched_at=1e12)
    assert prices is not None
    currency.store._by_league["Standard"] = prices
    monkeypatch.setattr(currency.CurrencyStore, "_download", staticmethod(lambda _league: None))
    monkeypatch.setattr(currency, "icon_file", lambda *_a: None)
    return settings.SettingsManager()


@pytest.fixture
def window(qapp: QApplication, sm: settings.SettingsManager) -> Iterator[MainWindow]:  # noqa: ARG001
    """Build the main window without network or hotkeys.

    Args:
        qapp (QApplication): The app.
        sm (settings.SettingsManager): Settings.

    Yields:
        MainWindow: The window.

    """
    controller = Controller(sm)
    w = MainWindow(controller)
    controller.start(network=False, hotkeys=False)
    yield w
    w.toast.hide()
    if w.tray is not None:
        w.tray.hide()
    w.hide()
    w.deleteLater()


@pytest.fixture
def shown(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Record which event kinds reach the pop-up.

    Args:
        window (MainWindow): The window.
        monkeypatch (pytest.MonkeyPatch): Patcher.

    Returns:
        list[str]: Kinds shown, in order.

    """
    kinds: list[str] = []
    monkeypatch.setattr(window.toast, "show_event", lambda ev, **_kw: kinds.append(ev.kind))
    return kinds


def test_popup_switch_off_still_shows_warnings_and_errors(window: MainWindow, shown: list[str]) -> None:
    window.sm.update("gui", show_toast=False)

    for kind in ("copied", "repriced", "warning", "error"):
        window.c.event_received.emit(HotkeyEvent(kind=kind, message=f"{kind} message"))

    assert shown == ["warning", "error"]


def test_popup_switch_on_shows_everything(window: MainWindow, shown: list[str]) -> None:
    window.sm.update("gui", show_toast=True)

    for kind in ("copied", "repriced", "warning", "error"):
        window.c.event_received.emit(HotkeyEvent(kind=kind, message=f"{kind} message"))

    assert shown == ["copied", "repriced", "warning", "error"]


def test_hotkey_card_says_paused_and_names_the_bound_stop_key(window: MainWindow) -> None:
    window.sm.update("keys", stop_key="f8")
    window.c.set_hotkeys(enabled=True)
    assert window.sidebar.status_text() == ("Hotkeys on", "F8 to pause")

    window.c.set_hotkeys(enabled=False)
    assert window.sidebar.status_text() == ("Hotkeys paused", "Switch on to resume")


def test_snackbar_stays_on_top_when_switching_pages(window: MainWindow) -> None:
    window.show()
    window.snackbar.show_message("History cleared.")
    assert window.snackbar.isVisible()

    for index in range(len(window.pages)):
        window.show_page(index)
        children = [w for w in window.stack.children() if isinstance(w, QWidget) and w.isVisible()]
        assert children[-1] is window.snackbar  # last child = painted on top
