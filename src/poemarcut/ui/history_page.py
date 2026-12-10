"""The History page: every reprice, grouped by day, with stats, items that keep getting repriced, search and CSV export."""

import bisect
import logging
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QFont, QMouseEvent, QPainter, QPaintEvent
from PyQt6.QtWidgets import QFileDialog, QHBoxLayout, QLineEdit, QSizePolicy, QWidget

from poemarcut.history import STUCK_AFTER, STUCK_DAYS, Entry, day_label
from poemarcut.i18n import tr, trn
from poemarcut.keyboard import currency_name
from poemarcut.ui import theme
from poemarcut.ui.controller import Controller
from poemarcut.ui.fmt import fmt_age, short_name
from poemarcut.ui.pages import Page
from poemarcut.ui.stats import (
    RowHit,
    RowHover,
    StatsRow,
    compact,
    draw_entry_row,
    draw_reprice,
    draw_right_meta,
    history_tiles,
    now,
    separator,
)
from poemarcut.ui.theme import AMBER, INK, INK2, INK3, font, hline
from poemarcut.ui.week_view import WeekView
from poemarcut.ui.widgets import Label, button

logger = logging.getLogger(__name__)

STUCK_ROWS = 5
CONFIRM_MS = 4000


def _day(at: float) -> date:
    """Return the local day of a Unix time.

    Args:
        at (float): Unix time.

    Returns:
        date: Local date.

    """
    return datetime.fromtimestamp(at).date()  # noqa: DTZ006


def matches(entry: Entry, query: str) -> bool:
    """Return whether an entry matches a search (item name, currencies, league or price).

    Args:
        entry (Entry): Reprice.
        query (str): Lower-case search text; empty matches everything.

    Returns:
        bool: True if it matches.

    """
    if not query:
        return True
    words = [
        entry.item_name or "",
        entry.league,
        str(entry.old_price),
        str(entry.new_price),
        *(currency_name(c) for c in (entry.old_currency, entry.new_currency) if c),
        *(short_name(c) for c in (entry.old_currency, entry.new_currency) if c),
    ]
    haystack = " ".join(words).lower()
    return all(part in haystack for part in query.split())


@dataclass(frozen=True)
class Row:
    """One painted row: a day header or a reprice.

    Attributes:
        top: Y of the row's top edge.
        height: Row height.
        day: Day for a header row.
        count: Reprices that day, for a header row.
        entry: The reprice, for an entry row.

    """

    top: float
    height: float
    day: date | None = None
    count: int = 0
    entry: Entry | None = None


class HistoryList(QWidget):
    """Every reprice, newest first, grouped under day headers. Only visible rows are painted."""

    ROW_H = 30
    HEAD_H = 36
    PAD = 6

    def __init__(self, controller: Controller) -> None:
        """Create the list.

        Args:
            controller (Controller): App state.

        Returns:
            None

        """
        super().__init__()
        self.c = controller
        self.query = ""
        self.rows: list[Row] = []
        self.shown = 0
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.hover = RowHover(self, self._row_at, controller.remove_entry)
        controller.icons.icon_ready.connect(lambda _id: self.update())
        self.rebuild()

    def _row_at(self, pos: QPointF) -> RowHit | None:
        """Return the reprice row under a point.

        Args:
            pos (QPointF): Point.

        Returns:
            RowHit | None: The row's box, its reprice and True (every row can be removed); None over a day header.

        """
        if not self.rows:
            return None
        i = bisect.bisect_right(self._tops, pos.y()) - 1
        if i < 0:
            return None
        row = self.rows[i]
        if row.entry is None or pos.y() > row.top + row.height:
            return None
        return QRectF(0, row.top, self.width(), row.height), row.entry, True

    def mouseMoveEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        """Follow the mouse over the rows.

        Args:
            event (QMouseEvent | None): Mouse event.

        Returns:
            None

        """
        if event is not None:
            self.hover.move(event.position())

    def mousePressEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        """Remove a row with its remove button.

        Args:
            event (QMouseEvent | None): Mouse event.

        Returns:
            None

        """
        if event is not None and event.button() == Qt.MouseButton.LeftButton:
            self.hover.press(event.position())

    def leaveEvent(self, _event: object) -> None:  # noqa: N802
        """Clear the row hover.

        Args:
            _event (object): Leave event.

        Returns:
            None

        """
        self.hover.leave()

    def hideEvent(self, _event: object) -> None:  # noqa: N802
        """Hide the item tooltip with the page.

        Args:
            _event (object): Hide event.

        Returns:
            None

        """
        self.hover.leave()

    def set_query(self, text: str) -> None:
        """Filter by search text.

        Args:
            text (str): Search text.

        Returns:
            None

        """
        self.query = text.strip().lower()
        self.rebuild()

    def rebuild(self) -> None:
        """Rebuild the rows from the history and resize.

        Returns:
            None

        """
        entries = [e for e in reversed(self.c.history.entries) if matches(e, self.query)]
        per_day: dict[date, int] = {}
        for e in entries:
            d = _day(e.at)
            per_day[d] = per_day.get(d, 0) + 1
        rows: list[Row] = []
        y = float(self.PAD)
        last_day: date | None = None
        for e in entries:
            d = _day(e.at)
            if d != last_day:
                rows.append(Row(y, self.HEAD_H, day=d, count=per_day[d]))
                y += self.HEAD_H
                last_day = d
            rows.append(Row(y, self.ROW_H, entry=e))
            y += self.ROW_H
        self.rows = rows
        self.shown = len(entries)
        self._tops = [r.top for r in rows]
        self.setFixedHeight(int(y + self.PAD) if rows else 76)
        self.update()

    def paintEvent(self, event: QPaintEvent | None) -> None:  # noqa: N802
        """Paint the visible rows.

        Args:
            event (QPaintEvent | None): Paint event.

        Returns:
            None

        """
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        theme.panel(p, QRectF(self.rect()))
        if not self.rows:
            if self.query:
                msg = tr("Nothing matches “{query}”.", query=self.query)
            else:
                msg = tr("No reprices yet. Every price {key} lowers is saved here.", key=self.c.key("calcprice_key"))
            theme.text(p, 16, 43, msg, font(12.5), INK3)
            p.end()
            return
        area = event.rect() if event is not None else self.rect()
        first = max(0, bisect.bisect_right(self._tops, area.top()) - 1)
        today = _day(now())
        for row in self.rows[first:]:
            if row.top > area.bottom():
                break
            if row.day is not None:
                if row.top > self.PAD:
                    hline(p, 16, w - 16, row.top + 2)
                base = row.top + 24
                theme.text(p, 16, base, day_label(row.day, today), font(12, QFont.Weight.Medium), INK2)
                count = trn("{count} reprice", "{count} reprices", row.count, count=compact(row.count))
                theme.text(p, w - 16, base, count, font(11.5, tnum=True), INK3, "r")
                continue
            e = row.entry
            if e is None:
                continue
            when = datetime.fromtimestamp(e.at).strftime("%H:%M")  # noqa: DTZ006
            draw_entry_row(p, self.c.icons, w, row.top, row.height, e, when, removable=True, hovered=self.hover.part_for(e))
        p.end()


class StuckView(QWidget):
    """Items repriced the most: they probably aren't selling."""

    ROW_H = 30
    HEAD_H = 52

    def __init__(self, controller: Controller) -> None:
        """Create the view.

        Args:
            controller (Controller): App state.

        Returns:
            None

        """
        super().__init__()
        self.c = controller
        self.items: tuple[tuple[str, int, Entry], ...] = ()
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        controller.icons.icon_ready.connect(lambda _id: self.update())
        # Not refreshed here: showing a widget before it has a parent opens it as its own window.
        # HistoryPage refreshes it once it's in the page.
        self.setVisible(False)

    def refresh(self) -> None:
        """Re-read the stuck items; hide when there are none.

        Returns:
            None

        """
        self.items = self.c.history.stats().stuck[:STUCK_ROWS]
        self.setVisible(bool(self.items))
        self.setFixedHeight(self.HEAD_H + len(self.items) * self.ROW_H + 8)
        self.update()

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # noqa: N802
        """Paint the list.

        Args:
            _event (QPaintEvent | None): Paint event.

        Returns:
            None

        """
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        theme.panel(p, QRectF(self.rect()))
        theme.text(p, 16, 25, tr("Repriced most"), font(13, QFont.Weight.Medium), INK)
        hint = tr(
            "Lowered {times}+ times in the last {days} days. If they still don't sell, try a bigger cut or vendor them.", times=STUCK_AFTER, days=STUCK_DAYS
        )
        p.setFont(font(12))
        theme.text(p, 16, 42, p.fontMetrics().elidedText(hint, Qt.TextElideMode.ElideRight, max(0, w - 32)), font(12), INK3)
        hline(p, 16, w, self.HEAD_H)
        t = now()
        for i, (name, count, latest) in enumerate(self.items):
            cy = self.HEAD_H + i * self.ROW_H + self.ROW_H / 2 + 4
            if i:
                separator(p, w - 16, cy - self.ROW_H / 2)
            name_w = min(240.0, w * 0.34)
            p.setFont(font(12.5, QFont.Weight.Medium))
            label = p.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, int(name_w))
            theme.text(p, 16, cy + 4.5, label, font(12.5, QFont.Weight.Medium), INK)
            theme.tag(p, 16 + name_w + 10, cy, f"{count}\u00d7", AMBER if count >= 5 else INK2)  # noqa: PLR2004
            left = draw_right_meta(p, w - 16, cy, None, fmt_age(t - latest.at))
            draw_reprice(p, self.c.icons, 16 + name_w + 56, cy, left, latest)
        p.end()


class HistoryPage(Page):
    """Every reprice F3 made, with stats, search and export."""

    def __init__(self, controller: Controller) -> None:
        """Create the page.

        Args:
            controller (Controller): App state.

        Returns:
            None

        """
        super().__init__(tr("History"), "")
        self.c = controller
        self._show_keys()
        self.export_button = button(tr("Export CSV"), on_click=self._export)
        self.export_button.setToolTip(tr("Save the whole history as a spreadsheet file"))
        self.clear_button = button(tr("Clear history"), on_click=self._clear)
        self.header.addWidget(self.export_button, 0, Qt.AlignmentFlag.AlignTop)
        self.header.addWidget(self.clear_button, 0, Qt.AlignmentFlag.AlignTop)
        self._confirm = QTimer(self)  # resets the two-click "Clear history" button; display only
        self._confirm.setSingleShot(True)
        self._confirm.setInterval(CONFIRM_MS)
        self._confirm.timeout.connect(self._reset_clear)

        self.stats = self.add(StatsRow(lambda: history_tiles(controller.history.stats(), controller.history.session_start)))
        self.week = self.add(WeekView(controller))
        self.stuck = self.add(StuckView(controller))

        bar = QWidget()
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(12)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Search items, currencies or prices"))
        self.search.setClearButtonEnabled(True)
        self.search.setFont(font(12.5))
        self.search.setMaximumWidth(320)
        self.count = Label("", size=12, color=INK3)
        lay.addWidget(self.search, 1)
        lay.addStretch(1)
        lay.addWidget(self.count)
        self.add(bar)
        self.list = self.add(HistoryList(controller))
        self.finish()

        self.search.textChanged.connect(self._on_search)
        controller.history_changed.connect(self.refresh)
        controller.settings_manager.settings_changed.connect(self._on_setting_changed)
        self.refresh()

    def _show_keys(self) -> None:
        """Name the user's reprice key in the subtitle.

        Returns:
            None

        """
        self.subtitle.setText(tr("Every price {key} lowered, saved on this PC.", key=self.c.key("calcprice_key")))

    def _on_setting_changed(self, field: str, _value: object) -> None:
        """Rename the reprice key when the hotkeys change.

        Args:
            field (str): "section.field" that changed.
            _value (object): New value.

        Returns:
            None

        """
        if field.startswith("keys."):
            self._show_keys()
            self.list.update()

    def refresh(self) -> None:
        """Re-read the history.

        Returns:
            None

        """
        self.list.rebuild()
        self.week.refresh()
        self.stuck.refresh()
        self.stats.update()
        self._update_count()
        self.export_button.setEnabled(bool(self.c.history.entries))
        self.clear_button.setEnabled(bool(self.c.history.entries))

    def _on_search(self, text: str) -> None:
        """Filter the list.

        Args:
            text (str): Search text.

        Returns:
            None

        """
        self.list.set_query(text)
        self._update_count()

    def _update_count(self) -> None:
        """Show how many reprices are listed.

        Returns:
            None

        """
        total = len(self.c.history.entries)
        if self.list.query:
            self.count.setText(tr("{shown} of {total}", shown=compact(self.list.shown), total=compact(total)))
        else:
            self.count.setText(trn("{count} reprice", "{count} reprices", total, count=compact(total)))

    def _export(self) -> None:
        """Ask where to save and export the history as CSV.

        Returns:
            None

        """
        default = str(Path.home() / f"poemarcut-history-{datetime.now().strftime('%Y-%m-%d')}.csv")  # noqa: DTZ005
        path, _filter = QFileDialog.getSaveFileName(self, tr("Export history"), default, f"{tr('CSV files')} (*.csv)")
        if not path:
            return
        try:
            self.c.export_history(Path(path))
        except OSError:
            logger.exception("Couldn't export history to %s.", path)
            self.count.setText(tr("Couldn't save the file."))

    def _clear(self) -> None:
        """Clear the history on a second click within a few seconds.

        Returns:
            None

        """
        if not self._confirm.isActive():
            self.clear_button.setText(tr("Click again to clear"))
            self._confirm.start()
            return
        self._confirm.stop()
        self._reset_clear()
        self.c.clear_history()

    def _reset_clear(self) -> None:
        """Put the clear button back.

        Returns:
            None

        """
        self.clear_button.setText(tr("Clear history"))
