"""Tests for the History page's "This week" chart and "Cut most" list (offscreen, no network)."""

from collections.abc import Iterator
from datetime import date, datetime, timedelta

import pytest
from PyQt6.QtGui import QImage
from PyQt6.QtWidgets import QApplication, QVBoxLayout, QWidget

from poemarcut import settings
from poemarcut.history import Day, Entry, Week
from poemarcut.keyboard import HotkeyEvent
from poemarcut.ui import week_view
from poemarcut.ui.controller import Controller
from poemarcut.ui.week_view import WeekView, bar_label, cut_rows, day_tip
from poemarcut.ui.window import MainWindow
from tests.test_ui import sm  # noqa: F401  (fixture)

NOW = datetime(2026, 12, 10, 15, 0).timestamp()  # noqa: DTZ001  (a Thursday)
TODAY = date(2026, 12, 10)


def at_day(days_ago: int, hour: int = 12) -> float:
    """Return a local time `days_ago` days before today, at `hour`."""
    day = TODAY - timedelta(days=days_ago)
    return datetime(day.year, day.month, day.day, hour).timestamp()  # noqa: DTZ001


def reprice(at: float, cur: str | None = "chaos", value_cut: float = 0.1) -> Entry:
    """Make a reprice giving up `value_cut` divines."""
    return Entry(at, "Hate Corona", 20, cur, 18, cur, 10.0, "Standard", 1.0, 1.0 - value_cut)


@pytest.fixture
def view(qapp: QApplication, sm: settings.SettingsManager, monkeypatch: pytest.MonkeyPatch) -> Iterator[WeekView]:  # noqa: ARG001, F811
    monkeypatch.setattr(week_view, "now", lambda: NOW)
    host = QWidget()  # the tip is drawn inside the view's window
    host.resize(760, 400)
    lay = QVBoxLayout(host)
    v = WeekView(Controller(sm))
    lay.addWidget(v)
    lay.addStretch(1)
    host.show()
    yield v
    host.hide()
    host.deleteLater()


def paint(v: WeekView) -> None:
    """Paint the view once so bar positions are known."""
    img = QImage(v.size(), QImage.Format.Format_ARGB32)
    v.render(img)


def test_hidden_while_the_history_is_empty(view: WeekView) -> None:
    view.refresh()
    assert not view.isVisible()  # the list below already says there's nothing yet


def test_one_quiet_line_when_nothing_was_repriced_this_week(view: WeekView) -> None:
    view.c.history.entries = [reprice(at_day(9)), reprice(at_day(12))]
    view.refresh()
    QApplication.processEvents()
    paint(view)

    assert view.isVisible()
    assert view.height() == view.EMPTY_HEIGHT
    assert view._bars == []  # no fake bars


def test_one_bar_per_day_today_on_the_right_scaled_by_value(view: WeekView) -> None:
    view.c.history.entries = [
        reprice(at_day(6), value_cut=0.5),
        reprice(at_day(2), value_cut=1.0),
        reprice(at_day(2, 13), value_cut=1.0),  # the tallest day: 2.0
        reprice(at_day(0), value_cut=0.5),
    ]
    view.refresh()
    QApplication.processEvents()
    paint(view)

    assert view.height() == view.HEIGHT
    assert len(view._bars) == 7
    bars = [bar for _area, bar in view._bars]
    assert [b.center().x() for b in bars] == sorted(b.center().x() for b in bars)  # oldest left, today right
    assert bars[4].height() == max(b.height() for b in bars)
    assert abs(bars[6].height() - bars[4].height() / 4) < 1  # 0.5 vs 2.0
    assert bars[1].height() == 0  # nothing that day
    assert all(b.width() <= view.BAR_W for b in bars)  # thin bars


def test_hovering_a_bar_points_a_tip_at_it(view: WeekView) -> None:
    view.c.history.entries = [reprice(at_day(1), value_cut=0.25), reprice(at_day(1, 14), value_cut=0.25)]
    view.refresh()
    QApplication.processEvents()
    paint(view)

    area, bar = view._bars[5]
    assert view.bar_at(area.center()) == 5
    view.show_tip(5)

    assert view.tip.isVisible()
    assert view.tip.text == "Yesterday, 9 Dec\n2 reprices · 0.50 Divine given up"
    tip = view.tip.arrow_tip()
    assert abs(tip.x() - view.mapToGlobal(bar.center().toPoint()).x()) <= 1  # the arrow points at the bar

    view.show_tip(None)
    assert not view.tip.isVisible()


def test_tip_and_label_texts() -> None:
    assert bar_label(TODAY, TODAY) == "Today"
    assert bar_label(TODAY - timedelta(days=3), TODAY) == "Mon"
    assert day_tip(Day(TODAY - timedelta(days=3)), TODAY) == "Monday, 7 Dec\nNo reprices"
    assert day_tip(Day(TODAY, 1, 0.042), TODAY) == "Today, 10 Dec\n1 reprice · 0.04 Divine given up"


def test_cut_most_folds_the_tail_into_other() -> None:
    few = Week(days=(Day(TODAY, 5),), currencies=(("chaos", 3), ("divine", 2)))
    many = Week(days=(Day(TODAY, 15),), currencies=(("chaos", 5), ("divine", 4), ("exalted", 3), ("vaal", 2), ("annul", 1)))

    assert cut_rows(few) == [("chaos", 3), ("divine", 2)]
    assert cut_rows(many) == [("chaos", 5), ("divine", 4), ("exalted", 3), (None, 3)]
    assert len(cut_rows(Week(days=(), currencies=many.currencies[:4]))) == 4  # four fit without "Other"


def test_history_page_shows_the_week_and_follows_new_reprices(qapp: QApplication, sm: settings.SettingsManager) -> None:  # noqa: ARG001, F811
    c = Controller(sm)
    w = MainWindow(c)
    c.start(network=False, hotkeys=False)
    page = w.history
    body = [page.body.itemAt(i).widget() for i in range(page.body.count())]
    assert body.index(page.week) == body.index(page.stats) + 1  # right under the stat tiles
    assert not page.week.isVisibleTo(page)

    c._on_event(HotkeyEvent("repriced", "", "Hate Corona", 1, "chaos", 9, "vaal", 13.0))

    assert page.week.isVisibleTo(page)
    assert page.week.week.days[-1].reprices == 1
    assert page.week.week.currencies == (("chaos", 1),)
    w.toast.hide()
    if w.tray is not None:
        w.tray.hide()
    w.deleteLater()
