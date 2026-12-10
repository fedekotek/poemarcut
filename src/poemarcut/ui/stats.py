"""Stat tiles and reprice rows shared by the Overview and History pages."""

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PyQt6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
)
from PyQt6.QtWidgets import QSizePolicy, QWidget

from poemarcut.history import Entry, Stats
from poemarcut.keyboard import HotkeyEvent
from poemarcut.ui import theme
from poemarcut.ui.fmt import MINUS, clock, local_time, short_name
from poemarcut.ui.theme import INK, INK2, INK3, font, hline
from poemarcut.ui.widgets import IconStore, draw_orb


def compact(n: float) -> str:
    """Format a count compactly: 1,284 / 12.9K / 1.2M.

    Args:
        n (float): Number.

    Returns:
        str: Formatted number.

    """
    if n >= 1_000_000:  # noqa: PLR2004
        return f"{n / 1_000_000:.1f}M"
    if n >= 10_000:  # noqa: PLR2004
        return f"{n / 1000:.1f}K"
    return f"{n:,.0f}"


def fmt_value(value: float) -> str:
    """Format a value in divines.

    Args:
        value (float): Divines.

    Returns:
        str: e.g. "0.42 div", "12.5 div".

    """
    if value >= 100:  # noqa: PLR2004
        return f"{value:,.0f} div"
    if value >= 10:  # noqa: PLR2004
        return f"{value:.1f} div"
    return f"{value:.2f} div"


@dataclass(frozen=True)
class Tile:
    """One stat tile.

    Attributes:
        label: What the number is (sentence case).
        value: The number, formatted.
        sub: A short line under the number.
        spark: Optional counts for a small bar sparkline (oldest first, the last bar highlighted).

    """

    label: str
    value: str
    sub: str = ""
    spark: tuple[int, ...] = ()


def overview_tiles(stats: Stats, session_start: float) -> list[Tile]:
    """Return the Overview's stat tiles.

    Args:
        stats (Stats): History stats.
        session_start (float): When the app started.

    Returns:
        list[Tile]: Four tiles.

    """
    since = clock(session_start)
    first_at = local_time(stats.first_at) if stats.first_at else None
    first = f"{first_at.day} {first_at.strftime('%b')}" if first_at else ""
    avg = f"{MINUS}{stats.avg_cut:.0f}%" if stats.avg_cut is not None else "\u2013"
    return [
        Tile("This session", compact(stats.session), f"since {since}"),
        Tile("Today", compact(stats.today), "vs. the last 14 days", stats.per_day),
        Tile("All time", compact(stats.all_time), f"since {first}" if first else "nothing yet"),
        Tile("Average cut", avg, f"{stats.switched} switched currency" if stats.session else "per reprice"),
    ]


def history_tiles(stats: Stats, session_start: float) -> list[Tile]:
    """Return the History page's stat tiles.

    Args:
        stats (Stats): History stats.
        session_start (float): When the app started.

    Returns:
        list[Tile]: Four tiles.

    """
    tiles = overview_tiles(stats, session_start)
    tiles[3] = Tile("Value cut today", fmt_value(stats.value_cut_today), "at that time's prices")
    return tiles


class StatsRow(QWidget):
    """A row of stat tiles in one panel."""

    HEIGHT = 84

    def __init__(self, tiles: Callable[[], Sequence[Tile]]) -> None:
        """Create the row.

        Args:
            tiles (Callable[[], Sequence[Tile]]): Returns the tiles to show (called on each repaint).

        Returns:
            None

        """
        super().__init__()
        self._tiles = tiles
        self.setFixedHeight(self.HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._clock = QTimer(self)  # keeps "today" and "since" current; display only
        self._clock.setInterval(60_000)
        self._clock.timeout.connect(self.update)
        self._clock.start()

    def tiles(self) -> list[Tile]:
        """Return the current tiles.

        Returns:
            list[Tile]: Tiles.

        """
        return list(self._tiles())

    def sizeHint(self) -> QSize:  # noqa: N802
        """Preferred size.

        Returns:
            QSize: Size.

        """
        return QSize(600, self.HEIGHT)

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # noqa: N802
        """Paint the tiles.

        Args:
            _event (QPaintEvent | None): Paint event.

        Returns:
            None

        """
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        theme.panel(p, QRectF(self.rect()))
        tiles = self.tiles()
        if not tiles:
            p.end()
            return
        cell_w = self.width() / len(tiles)
        for i, tile in enumerate(tiles):
            x = i * cell_w
            if i:
                p.setPen(QPen(theme.HAIR, 1))
                p.drawLine(QPointF(x + 0.5, 14), QPointF(x + 0.5, self.height() - 14))
            left = x + 16
            theme.text(p, left, 26, tile.label, font(12), INK3)
            vw = theme.text(p, left, 55, tile.value, font(23, QFont.Weight.DemiBold, display=True, tnum=True, track=-0.02), INK)
            if tile.spark:
                self._spark(p, QRectF(left + vw + 12, 36, cell_w - vw - 44, 20), tile.spark)
            if tile.sub:
                sub = QFontMetricsF(font(11.5)).elidedText(tile.sub, Qt.TextElideMode.ElideRight, cell_w - 32)
                theme.text(p, left, 72, sub, font(11.5), INK3)
        p.end()

    @staticmethod
    def _spark(p: QPainter, r: QRectF, counts: Sequence[int]) -> None:
        """Draw a small bar sparkline: past days muted, today bright.

        Args:
            p (QPainter): Painter.
            r (QRectF): Area.
            counts (Sequence[int]): Counts, oldest first.

        Returns:
            None

        """
        if r.width() < 30 or not counts:  # noqa: PLR2004
            return
        top = max(counts) or 1
        gap = 2.0
        bar_w = max(2.0, min(6.0, (r.width() - gap * (len(counts) - 1)) / len(counts)))
        x = r.right() - len(counts) * bar_w - (len(counts) - 1) * gap
        p.setPen(Qt.PenStyle.NoPen)
        for i, n in enumerate(counts):
            h = max(2.0, r.height() * n / top) if n else 2.0
            color = INK if i == len(counts) - 1 else QColor(255, 255, 255, 46 if n else 18)
            path = QPainterPath()
            path.addRoundedRect(QRectF(x, r.bottom() - h, bar_w, h), 1.5, 1.5)
            p.fillPath(path, color)
            x += bar_w + gap


def _amount(price: int | None, currency_id: str | None) -> str:
    """Format a price with its currency, or just the number when unknown.

    Args:
        price (int | None): Price.
        currency_id (str | None): Currency id.

    Returns:
        str: e.g. "9 Vaal" or "3".

    """
    return f"{price} {short_name(currency_id)}" if currency_id else f"{price}"


def draw_arrow(p: QPainter, x: float, cy: float, length: float = 10.0) -> None:
    """Draw a small right arrow.

    Args:
        p (QPainter): Painter.
        x (float): Left.
        cy (float): Vertical centre.
        length (float): Length.

    Returns:
        None

    """
    p.setPen(QPen(QColor(255, 255, 255, 50), 1.2, cap=Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(x, cy), QPointF(x + length, cy))
    p.drawLine(QPointF(x + length - 3, cy - 3), QPointF(x + length, cy))
    p.drawLine(QPointF(x + length - 3, cy + 3), QPointF(x + length, cy))


def draw_reprice(p: QPainter, icons: IconStore, x: float, cy: float, right: float, ev: Entry | HotkeyEvent) -> None:  # noqa: PLR0913, PLR0917
    """Draw "1 Chaos -> 9 Vaal -13%" (or "1 Chaos copied, waiting for F3"), clipped at `right`.

    Args:
        p (QPainter): Painter.
        icons (IconStore): Currency icons.
        x (float): Left.
        cy (float): Vertical centre.
        right (float): Right limit.
        ev (Entry | HotkeyEvent): What to draw.

    Returns:
        None

    """
    p.save()
    p.setClipRect(QRectF(x, cy - 14, max(0.0, right - x), 28))
    base = cy + 4.5
    if ev.old_currency:
        draw_orb(p, icons, ev.old_currency, x + 8, cy, 16)
        x += 20
    if ev.kind == "copied":
        x += theme.text(p, x, base, _amount(ev.old_price, ev.old_currency), font(12.5, QFont.Weight.Medium, tnum=True), INK)
        theme.text(p, x + 8, base, "copied, waiting for F3", font(12.5), INK3)
        p.restore()
        return
    x += theme.text(p, x, base, _amount(ev.old_price, ev.old_currency), font(12.5, tnum=True), INK2)
    draw_arrow(p, x + 8, cy)
    x += 26
    if ev.new_currency:
        draw_orb(p, icons, ev.new_currency, x + 8, cy, 16)
        x += 20
    x += theme.text(p, x, base, _amount(ev.new_price, ev.new_currency), font(12.5, QFont.Weight.Medium, tnum=True), INK)
    if ev.cut_percent is not None:
        theme.text(p, x + 8, base, f"{MINUS}{ev.cut_percent:.0f}%", font(12, tnum=True), INK3)
    p.restore()


def draw_right_meta(p: QPainter, right: float, cy: float, item_name: str | None, when: str, name_w: float = 190) -> float:  # noqa: PLR0913, PLR0917
    """Draw the item name and a time label right-aligned; return where they start.

    Args:
        p (QPainter): Painter.
        right (float): Right edge.
        cy (float): Vertical centre.
        item_name (str | None): Item name.
        when (str): Time label.
        name_w (float): Most width for the name.

    Returns:
        float: Left edge of what was drawn.

    """
    base = cy + 4.5
    left = right
    if when:
        left -= theme.text(p, right, base, when, font(12, tnum=True), INK3, "r") + 14
    if item_name:
        name = QFontMetricsF(font(12)).elidedText(item_name, Qt.TextElideMode.ElideRight, name_w)
        left -= theme.text(p, left, base, name, font(12), INK3, "r")
    return left - 12


def separator(p: QPainter, w: float, y: float) -> None:
    """Draw a row separator.

    Args:
        p (QPainter): Painter.
        w (float): Width.
        y (float): Y.

    Returns:
        None

    """
    hline(p, 16, w, y)


def now() -> float:
    """Return the current time (patchable in tests).

    Returns:
        float: Unix time.

    """
    return time.time()
