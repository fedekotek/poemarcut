"""Tests for the window's page registry (PAGES), the sidebar groups and the setting-row helpers (offscreen, no network)."""

from collections.abc import Iterator
from itertools import groupby, pairwise
from pathlib import Path

import pytest
from PyQt6.QtWidgets import QApplication, QLabel

from poemarcut import currency, settings
from poemarcut.ui.chrome import SECTION_LABELS
from poemarcut.ui.controller import Controller
from poemarcut.ui.widgets import SettingRow, controls, indent
from poemarcut.ui.window import PAGES, MainWindow


@pytest.fixture
def window(qapp: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[MainWindow]:  # noqa: ARG001
    monkeypatch.setenv("POEMARCUT_HOME", str(tmp_path))
    monkeypatch.setattr(settings, "SETTINGS_FILE", tmp_path / "settings.yaml")
    currency.store.clear()
    monkeypatch.setattr(currency.CurrencyStore, "_download", staticmethod(lambda _league: None))
    monkeypatch.setattr(currency, "icon_file", lambda *_a: None)
    controller = Controller(settings.SettingsManager())
    w = MainWindow(controller)
    controller.start(network=False, hotkeys=False)
    yield w
    w.toast.hide()
    if w.tray is not None:
        w.tray.hide()
    w.hide()
    w.deleteLater()


def test_page_ids_are_unique_and_each_group_is_one_run() -> None:
    ids = [spec.id for spec in PAGES]
    assert len(ids) == len(set(ids))
    runs = [section for section, _ in groupby(spec.section for spec in PAGES)]
    assert runs == ["main", "settings", "help"]  # each group in one piece, in this order


def test_the_window_builds_its_pages_in_registry_order(window: MainWindow) -> None:
    assert [type(page) for page in window.pages] == [spec.factory for spec in PAGES]
    assert [window.stack.widget(i) for i in range(window.stack.count())] == window.pages
    named = {
        "overview": window.overview,
        "history": window.history,
        "pricing": window.pricing,
        "currencies": window.currencies,
        "hotkeys": window.hotkeys,
        "general": window.window_page,
        "appearance": window.appearance,
        "guide": window.guide,
        "about": window.about,
    }
    assert set(named) == {spec.id for spec in PAGES}
    for page_id, page in named.items():
        assert window.pages[window.page_index(page_id)] is page


def test_open_page_switches_by_id(window: MainWindow) -> None:
    window.open_page("history")

    assert window.stack.currentWidget() is window.history
    assert window.sidebar.current == window.pages.index(window.history)


def test_an_unknown_page_id_is_refused(window: MainWindow) -> None:
    with pytest.raises(ValueError, match="No page 'nope'"):
        window.open_page("nope")


def test_the_sidebar_sets_the_groups_apart(window: MainWindow) -> None:
    rects = window.sidebar._item_rects()
    step = window.sidebar.ITEM_H + window.sidebar.ITEM_GAP
    gaps = [round(b.top() - a.top()) for a, b in pairwise(rects)]
    sections = [spec.section for spec in PAGES]
    expected = [
        step if new == old else step + (30 if new in SECTION_LABELS else 10)  # room for "Settings", or a small gap
        for old, new in pairwise(sections)
    ]
    assert gaps == expected
    assert gaps.count(step + 30) == 1  # only Settings has a heading
    assert gaps.count(step + 10) == 1  # Guide and About are set apart


def test_controls_puts_widgets_side_by_side(qapp: QApplication) -> None:  # noqa: ARG001
    first, second = QLabel("a"), QLabel("b")
    box = controls(first, second)
    lay = box.layout()

    assert lay is not None
    assert lay.count() == 2
    assert first.parent() is box
    assert second.parent() is box
    assert lay.spacing() == 8
    m = lay.contentsMargins()
    assert (m.left(), m.top(), m.right(), m.bottom()) == (0, 0, 0, 0)


def test_indent_moves_a_row_under_its_switch(qapp: QApplication) -> None:  # noqa: ARG001
    row = SettingRow("Never below", "", None)

    assert indent(row) is row
    lay = row.layout()
    assert lay is not None
    m = lay.contentsMargins()
    assert (m.left(), m.top(), m.right(), m.bottom()) == (36, 9, 16, 9)
