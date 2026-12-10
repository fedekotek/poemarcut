"""Tests for the session summary shown while quitting after a session with reprices (offscreen, no waiting)."""

import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from PyQt6.QtCore import QRect, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from poemarcut.history import Entry, History, Stats
from poemarcut.keyboard import HotkeyEvent
from poemarcut.ui.toast import SUMMARY_MARGIN, SessionSummary, summary_text
from poemarcut.ui.window import MainWindow
from tests.test_ui import sm, window  # noqa: F401  (fixtures)


@pytest.fixture
def win(window: MainWindow) -> Iterator[MainWindow]:  # noqa: F811
    window.show()
    yield window
    window._quit_timer.stop()
    window.summary.hide()


def _reprice(win: MainWindow, name: str = "Hate Corona") -> None:
    win.c._on_event(HotkeyEvent("repriced", "", name, 1, "chaos", 94, "exalted", 10.3))


def test_stats_sum_the_value_given_up_this_session_only(tmp_path: Path) -> None:
    history = History(tmp_path / "history.jsonl")
    before = history.session_start - 3600
    history.add(Entry(at=before, item_name="Old", old_price=2, old_currency="divine", new_price=1, new_currency="divine", cut_percent=50.0, old_value=2.0, new_value=1.0))
    for _ in range(2):
        history.add(Entry(at=time.time(), item_name="New", old_price=10, old_currency="chaos", new_price=9, new_currency="chaos", cut_percent=10.0, old_value=1.0, new_value=0.35))
    history.add(Entry(at=time.time(), item_name="Unpriced", old_price=10, old_currency=None, new_price=9, new_currency=None, cut_percent=10.0))

    stats = history.stats()
    assert stats.session == 3
    assert stats.value_cut_session == pytest.approx(1.3)


def test_summary_text() -> None:
    assert summary_text(Stats(session=42, avg_cut=12.4, avg_scope="session", value_cut_session=1.3)) == (
        "This session: 42 items lowered \u00b7 1.30 Divine given up \u00b7 average cut 12%"
    )
    # no known value (no prices) and a single reprice
    assert summary_text(Stats(session=1, avg_cut=10.0, avg_scope="session")) == "This session: 1 item lowered \u00b7 average cut 10%"


def test_summary_sits_in_the_corner_of_the_screen_area(qapp: QApplication) -> None:  # noqa: ARG001
    summary = SessionSummary()
    area = QRect(0, 0, 1600, 900)
    summary.show_stats(Stats(session=3, avg_cut=11.0, avg_scope="session", value_cut_session=0.4), area)
    try:
        g = summary.geometry()
        assert g.right() == area.right() - SUMMARY_MARGIN
        assert g.bottom() == area.bottom() - SUMMARY_MARGIN
        assert summary.isVisible()
    finally:
        summary.hide()


def test_quits_at_once_without_reprices(win: MainWindow) -> None:
    win.quit()
    assert win._quit_done
    assert not win.summary.isVisible()


def test_after_reprices_it_hides_shows_the_summary_and_waits(win: MainWindow) -> None:
    _reprice(win)
    win.quit()

    assert not win.isVisible()
    assert win.summary.isVisible()
    assert win._quit_timer.isActive()
    assert win._quit_timer.interval() == MainWindow.SUMMARY_MS
    assert not win._quit_done
    assert summary_text(win.c.history.stats()).startswith("This session: 1 item lowered")


def test_restarting_for_an_update_skips_the_summary(win: MainWindow) -> None:
    _reprice(win)
    win.quit(summary=False)
    assert win._quit_done
    assert not win.summary.isVisible()


def test_clicking_the_summary_quits_now(win: MainWindow) -> None:
    _reprice(win)
    win.quit()
    QTest.mouseClick(win.summary, Qt.MouseButton.LeftButton)

    assert win._quit_done
    assert not win.summary.isVisible()
    assert not win._quit_timer.isActive()


def test_the_summary_quits_by_itself(win: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(MainWindow, "SUMMARY_MS", 0)
    _reprice(win)
    win.quit()
    deadline = time.time() + 2
    while not win._quit_done and time.time() < deadline:
        QApplication.processEvents()
    assert win._quit_done
    assert not win.summary.isVisible()


def test_quitting_twice_is_harmless(win: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    shutdowns: list[bool] = []
    monkeypatch.setattr(win.c, "shutdown", lambda: shutdowns.append(True))
    _reprice(win)

    win.quit()
    win.quit()  # e.g. tray Quit after the close button
    win.title_bar.close_clicked.emit()
    assert shutdowns == [True]
    assert win.summary.isVisible()

    win._finish_quit()
    win._finish_quit()  # the timer firing after a click
    win.quit()
    assert win._quit_done
    assert shutdowns == [True]
    assert not win.summary.isVisible()


def test_closing_the_window_also_shows_the_summary(win: MainWindow) -> None:
    _reprice(win)
    win.close()  # e.g. Alt+F4
    assert win.summary.isVisible()
    assert not win._quit_done
