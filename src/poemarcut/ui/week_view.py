"""The History page's "This week": value given up per day as small bars, and the listing currencies cut most."""

from datetime import date, datetime

from PyQt6.QtCore import QPointF, QRect, QRectF, QSize, Qt, QTimer
from PyQt6.QtGui import (
    QFont,
    QFontMetricsF,
    QHideEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
)
from PyQt6.QtWidgets import QSizePolicy, QWidget

from poemarcut.history import (
    WEEK_DAYS,
    Day,
    Week,
    day_label,
    short_month,
    short_weekday,
)
from poemarcut.i18n import tr, trn
from poemarcut.ui import theme
from poemarcut.ui.controller import Controller
from poemarcut.ui.fmt import short_name
from poemarcut.ui.stats import compact, fmt_divines, fmt_value, now
from poemarcut.ui.theme import font
from poemarcut.ui.widgets import PointerTip, draw_orb

CUT_ROWS = 4  # "Cut most" rows; with more currencies the last row is "Other"


def bar_label(day: date, today: date) -> str:
    """Name a day under its bar.

    Args:
        day (date): The bar's day.
        today (date): Today.

    Returns:
        str: "Today", or the short weekday, e.g. "Mon".

    """
    return tr("Today") if day == today else short_weekday(day)


def day_tip(day: Day, today: date) -> str:
    """Return a bar's tooltip: the day, its reprices and the value given up.

    Args:
        day (Day): The bar's day.
        today (date): Today.

    Returns:
        str: Two lines, e.g. "Monday, 7 Dec" and "12 reprices · 0.84 Divine given up".

    """
    head = f"{day_label(day.day, today)}, {day.day.day} {short_month(day.day)}"
    if not day.reprices:
        return f"{head}\n{tr('No reprices')}"
    count = trn("{count} reprice", "{count} reprices", day.reprices, count=compact(day.reprices))
    return f"{head}\n{count} · {tr('{value} given up', value=fmt_value(day.value_cut))}"


def cut_rows(week: Week, limit: int = CUT_ROWS) -> list[tuple[str | None, int]]:
    """Return the "Cut most" rows: the top listing currencies, the rest folded into one "Other" row.

    Args:
        week (Week): The week.
        limit (int): Most rows.

    Returns:
        list[tuple[str | None, int]]: Currency id (None for "Other") and its reprices.

    """
    if len(week.currencies) <= limit:
        return list(week.currencies)
    top = list(week.currencies[: limit - 1])
    return [*top, (None, sum(n for _c, n in week.currencies[limit - 1 :]))]


class WeekView(QWidget):
    """Value given up per day over the last 7 days (today on the right) and the currencies cut most.

    Hovering a bar opens a tip pointing at it with the day, its reprices and the value given up.
    Hidden while the history is empty (the list below says so); one quiet line when nothing was
    repriced in the last 7 days.
    """

    HEIGHT = 182
    EMPTY_HEIGHT = 60
    SPLIT = 0.6  # the chart's share of the width; "Cut most" gets the rest
    TOP = 62  # first line below the headers
    ROW_H = 27
    BAR_W = 18.0  # thin bars: never fill the day's slot
    RADIUS = 4.0  # rounded data end; square at the baseline

    def __init__(self, controller: Controller) -> None:
        """Create the view.

        Args:
            controller (Controller): App state.

        Returns:
            None

        """
        super().__init__()
        self.c = controller
        self.week = Week(days=())
        self.today = date.today()  # noqa: DTZ011
        self._bars: list[tuple[QRectF, QRectF]] = []  # hover area and bar of each day, from the last paint
        self._hover: int | None = None
        self.tip = PointerTip(self)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        controller.icons.icon_ready.connect(lambda _id: self.update())
        self._clock = QTimer(self)  # moves the bars along at midnight; display only
        self._clock.setInterval(60_000)
        self._clock.timeout.connect(self._tick)
        self._clock.start()
        # Not refreshed here: showing a widget before it has a parent opens it as its own window.
        # HistoryPage refreshes it once it's in the page.
        self.setVisible(False)

    def refresh(self) -> None:
        """Re-read the last 7 days from the history.

        Returns:
            None

        """
        t = now()
        self.today = datetime.fromtimestamp(t).date()  # noqa: DTZ006
        self.week = self.c.history.week(t)
        self.setVisible(bool(self.c.history.entries))
        self.setFixedHeight(self.HEIGHT if self.week.reprices else self.EMPTY_HEIGHT)
        self.setAccessibleDescription(
            "; ".join(
                tr("{day}: {count}, {value} given up", day=bar_label(d.day, self.today), count=trn("{count} reprice", "{count} reprices", d.reprices, count=d.reprices), value=fmt_value(d.value_cut))
                for d in self.week.days
            )
        )
        if self._hover is not None:
            self.show_tip(self._hover)
        self.update()

    def _tick(self) -> None:
        """Refresh once the day has changed.

        Returns:
            None

        """
        if datetime.fromtimestamp(now()).date() != self.today:  # noqa: DTZ006
            self.refresh()

    def sizeHint(self) -> QSize:  # noqa: N802
        """Preferred size.

        Returns:
            QSize: Size.

        """
        return QSize(600, self.height())

    # ----- hover -----------------------------------------------------------------------------------

    def bar_at(self, pos: QPointF) -> int | None:
        """Return the day whose bar (or the space above and below it) is under `pos`.

        Args:
            pos (QPointF): Position in widget coordinates.

        Returns:
            int | None: Day index (0 = oldest), or None.

        """
        return next((i for i, (area, _bar) in enumerate(self._bars) if area.contains(pos)), None)

    def show_tip(self, index: int | None) -> None:
        """Open the tip for a day's bar, pointing at it (or close it for None).

        Args:
            index (int | None): Day index from the last paint.

        Returns:
            None

        """
        if index is None or index >= len(self._bars) or index >= len(self.week.days):
            self.tip.hide()
            return
        area, bar = self._bars[index]
        anchor = QRect(round(bar.left()), round(bar.top()), max(1, round(bar.width())), max(1, round(area.bottom() - bar.top())))
        self.tip.show_for(self, anchor, day_tip(self.week.days[index], self.today))

    def mouseMoveEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        """Lift the bar under the mouse and show its tip.

        Args:
            event (QMouseEvent | None): Mouse event.

        Returns:
            None

        """
        if event is None:
            return
        hover = self.bar_at(event.position())
        if hover != self._hover:
            self._hover = hover
            self.show_tip(hover)
            self.update()

    def leaveEvent(self, _event: object) -> None:  # noqa: N802
        """Clear the hover state.

        Args:
            _event (object): Leave event.

        Returns:
            None

        """
        self.tip.hide()
        if self._hover is not None:
            self._hover = None
            self.update()

    def hideEvent(self, event: QHideEvent | None) -> None:  # noqa: N802
        """Close the tip when the view is hidden (page switch, minimise).

        Args:
            event (QHideEvent | None): Hide event.

        Returns:
            None

        """
        self.tip.hide()
        self._hover = None
        super().hideEvent(event)

    # ----- painting --------------------------------------------------------------------------------

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # noqa: N802
        """Paint the chart and the "Cut most" list.

        Args:
            _event (QPaintEvent | None): Paint event.

        Returns:
            None

        """
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())
        theme.panel(p, QRectF(self.rect()))
        theme.text(p, 16, 25, tr("This week"), font(13, QFont.Weight.Medium), theme.INK)
        week = self.week
        if not week.reprices:
            self._bars = []
            theme.text(p, 16, 44, tr("No reprices in the last {days} days.", days=WEEK_DAYS), font(12), theme.INK3)
            p.end()
            return
        split = round(w * self.SPLIT)
        count = trn("{count} reprice", "{count} reprices", week.reprices, count=compact(week.reprices))
        summary = f"{tr('{value} given up', value=fmt_value(week.value_cut))} · {count}"
        f = font(12)
        fm = QFontMetricsF(f)
        room = max(0.0, split - 32)
        longer = f"{summary} {tr('in the last {days} days', days=WEEK_DAYS)}"
        if fm.horizontalAdvance(longer) <= room:
            summary = longer
        summary = fm.elidedText(summary, Qt.TextElideMode.ElideRight, room)
        theme.text(p, 16, 42, summary, f, theme.INK3)
        self._paint_chart(p, QRectF(16, self.TOP, split - 32, h - self.TOP - 12))
        p.setPen(QPen(theme.HAIR, 1))
        p.drawLine(QPointF(split + 0.5, 16), QPointF(split + 0.5, h - 16))
        self._paint_cut_most(p, split + 16.0, w - 16)
        p.end()

    def _paint_chart(self, p: QPainter, r: QRectF) -> None:
        """Paint one thin bar per day on a hairline baseline, day names under them, the top value labelled.

        Args:
            p (QPainter): Painter.
            r (QRectF): Chart area, labels included.

        Returns:
            None

        """
        days = self.week.days
        f_day = font(11.5)
        f_val = font(11)
        baseline = r.bottom() - 22
        plot_top = r.top() + 18  # room for the top bar's value label
        plot_h = baseline - plot_top
        slot = r.width() / len(days)
        bar_w = min(self.BAR_W, slot * 0.45)
        top = max(d.value_cut for d in days)
        peak = max(range(len(days)), key=lambda i: (days[i].value_cut, i)) if top > 0 else None  # latest of equal peaks
        theme.hline(p, r.left(), r.right(), baseline)
        self._bars = []
        p.setPen(Qt.PenStyle.NoPen)
        for i, d in enumerate(days):
            cx = r.left() + slot * (i + 0.5)
            bar_h = max(2.0, plot_h * d.value_cut / top) if top > 0 and d.value_cut > 0 else 0.0
            bar = QRectF(cx - bar_w / 2, baseline - bar_h, bar_w, bar_h)
            self._bars.append((QRectF(r.left() + slot * i, r.top(), slot, r.height()), bar))
            is_today = i == len(days) - 1
            hovered = i == self._hover
            if bar_h:
                color = theme.INK if is_today else (theme.INK2 if hovered else theme.INK3)
                p.fillPath(self._bar_path(bar), color)
            label_color = theme.INK if hovered else (theme.INK2 if is_today else theme.INK3)
            theme.text(p, cx, r.bottom() - 4, bar_label(d.day, self.today), f_day, label_color, "c")
            if i == peak:
                theme.text(p, cx, bar.top() - 6, fmt_divines(d.value_cut), f_val, theme.INK2, "c")

    def _bar_path(self, bar: QRectF) -> QPainterPath:
        """Return a bar's outline: rounded at the data end, square on the baseline.

        Args:
            bar (QRectF): Bar rectangle.

        Returns:
            QPainterPath: Outline.

        """
        rad = min(self.RADIUS, bar.width() / 2, bar.height())
        path = QPainterPath()
        path.moveTo(bar.left(), bar.bottom())
        path.lineTo(bar.left(), bar.top() + rad)
        path.quadTo(bar.left(), bar.top(), bar.left() + rad, bar.top())
        path.lineTo(bar.right() - rad, bar.top())
        path.quadTo(bar.right(), bar.top(), bar.right(), bar.top() + rad)
        path.lineTo(bar.right(), bar.bottom())
        path.closeSubpath()
        return path

    def _paint_cut_most(self, p: QPainter, left: float, right: float) -> None:
        """Paint the listing currencies cut most: icon, name, reprices and share of the week.

        Args:
            p (QPainter): Painter.
            left (float): Left edge.
            right (float): Right edge.

        Returns:
            None

        """
        theme.text(p, left, 25, tr("Cut most"), font(13, QFont.Weight.Medium), theme.INK)
        theme.text(p, left, 42, tr("By listing currency"), font(12), theme.INK3)
        rows = cut_rows(self.week)
        if not rows:
            theme.text(p, left, self.TOP + self.ROW_H / 2 + 4.5, tr("No currencies known"), font(12), theme.INK3)
            return
        f_name = font(12.5)
        f_count = font(12.5, QFont.Weight.Medium, tnum=True)
        f_share = font(12, tnum=True)
        share_w = QFontMetricsF(f_share).horizontalAdvance("100%")
        count_x = right - share_w - 10  # counts right-aligned here, shares right-aligned at `right`
        name_w = max(0.0, count_x - QFontMetricsF(f_count).horizontalAdvance("0,000") - 10 - (left + 22))
        for i, (cid, count) in enumerate(rows):
            cy = self.TOP + i * self.ROW_H + self.ROW_H / 2
            base = cy + 4.5
            if cid is not None:
                draw_orb(p, self.c.icons, cid, left + 8, cy, 16)
            name = short_name(cid) if cid is not None else tr("Other")
            name = QFontMetricsF(f_name).elidedText(name, Qt.TextElideMode.ElideRight, name_w)
            theme.text(p, left + 22, base, name, f_name, theme.INK if cid is not None else theme.INK2)
            theme.text(p, count_x, base, compact(count), f_count, theme.INK, "r")
            theme.text(p, right, base, f"{self.week.share(count) * 100:.0f}%", f_share, theme.INK3, "r")
