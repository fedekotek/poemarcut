"""Stat tiles and reprice rows shared by the Overview and History pages."""

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from PyQt6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer
from PyQt6.QtGui import (
    QColor,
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

from poemarcut.history import Entry, Stats, short_month
from poemarcut.i18n import tr
from poemarcut.keyboard import HotkeyEvent
from poemarcut.ui import theme
from poemarcut.ui.fmt import MINUS, clock, local_time, short_name
from poemarcut.ui.theme import INK, INK2, INK3, font, hline
from poemarcut.ui.widgets import IconStore, PointerTip, draw_orb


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


VALUE_UNIT_NAME = "Divine"  # history values are in divines


def fmt_divines(value: float) -> str:
    """Format an amount of divines without the unit.

    Args:
        value (float): Divines.

    Returns:
        str: e.g. "0", "0.42", "12.5", "1,284".

    """
    if value <= 0:
        return "0"
    if value >= 100:  # noqa: PLR2004
        return f"{value:,.0f}"
    if value >= 10:  # noqa: PLR2004
        return f"{value:.1f}"
    return f"{value:.2f}"


def fmt_value(value: float) -> str:
    """Format a value in divines.

    Args:
        value (float): Divines.

    Returns:
        str: e.g. "0.42 Divine", "12.5 Divine".

    """
    return f"{fmt_divines(value)} {VALUE_UNIT_NAME}"


@dataclass(frozen=True)
class Tile:
    """One stat tile.

    Attributes:
        label: What the number is (sentence case).
        value: The number, formatted.
        info: What the number covers, shown in a tooltip from the info icon next to the label.
        spark: Optional counts for a small bar sparkline (oldest first, the last bar highlighted).
        unit: Unit drawn small after the number, e.g. "Divine".

    """

    label: str
    value: str
    info: str = ""
    spark: tuple[int, ...] = ()
    unit: str = ""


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
    first = f"{first_at.day} {short_month(first_at)}" if first_at else ""
    avg = f"{MINUS}{stats.avg_cut:.0f}%" if stats.avg_cut is not None else "\u2013"
    if stats.avg_scope == "session":
        avg_info = tr(
            "How much real value each reprice took off this session, on average. {switched} of {total} moved to a cheaper currency.",
            switched=stats.switched,
            total=stats.session,
        )
    elif stats.avg_scope == "all":
        avg_info = tr("How much real value each reprice took off, on average. Nothing this session yet, so this is all time.")
    else:
        avg_info = tr("How much real value each reprice takes off, on average. Shows up after your first one.")
    return [
        Tile(
            tr("This session"),
            compact(stats.session),
            tr("Reprices since you opened the app at {time}.", time=since) if since else tr("Reprices since you opened the app."),
        ),
        Tile(tr("Today"), compact(stats.today), tr("Reprices today. The bars show the last 14 days, today on the right."), stats.per_day),
        Tile(tr("All time"), compact(stats.all_time), tr("Every reprice saved since {date}.", date=first) if first else tr("Every reprice saved on this PC.")),
        Tile(tr("Average cut"), avg, avg_info),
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
    tiles[3] = Tile(
        tr("Given up today"),
        fmt_divines(stats.value_cut_today),
        tr("What today's reprices took off, in {currency} at the prices back then.", currency=VALUE_UNIT_NAME),
        unit=VALUE_UNIT_NAME,
    )
    return tiles


def _ink_x(left: float, text: str, f: QFont) -> float:
    """Return where to draw `text` so its first glyph's ink, not its advance box, starts at `left`.

    Large digits carry more side bearing than small text, so without this a big number looks
    indented next to the label above it.

    Args:
        left (float): Where the ink should start.
        text (str): Text to draw.
        f (QFont): Font it is drawn in.

    Returns:
        float: The x to pass to the text drawing call.

    """
    if not text:
        return left
    outline = QPainterPath()
    outline.addText(0, 0, f, text[:2])  # exact glyph outlines; side bearings from metrics are hinted
    return left - outline.boundingRect().left()


def draw_info_icon(p: QPainter, cx: float, cy: float, color: QColor, r: float = 5.5) -> None:
    """Draw a small circled "i".

    Args:
        p (QPainter): Painter.
        cx (float): Centre x.
        cy (float): Centre y.
        color (QColor): Stroke colour.
        r (float): Radius.

    Returns:
        None

    """
    p.save()
    p.setPen(QPen(color, 1.1))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QPointF(cx, cy), r, r)
    p.setPen(QPen(color, 1.3, cap=Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(cx, cy - 0.4), QPointF(cx, cy + r * 0.48))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)
    p.drawEllipse(QPointF(cx, cy - r * 0.45), 0.8, 0.8)
    p.restore()


class StatsRow(QWidget):
    """A row of stat tiles in one panel.

    Each tile shows a label and a number; what the number covers is in a tooltip on the info
    icon next to the label. Rows are spaced by cap height, so the space above the label's
    capitals, between the rows, and below the number's baseline is optically even.
    """

    PAD = 16.0  # panel edge to the label's cap top, and the number's baseline to the panel edge
    GAP = 10.0  # label baseline to the number's cap top
    ICON_R = 5.5
    TIP_DELAY_MS = 300  # hover time before the tip opens (display only)

    def __init__(self, tiles: Callable[[], Sequence[Tile]]) -> None:
        """Create the row.

        Args:
            tiles (Callable[[], Sequence[Tile]]): Returns the tiles to show (called on each repaint).

        Returns:
            None

        """
        super().__init__()
        self._tiles = tiles
        self.f_label = font(12, QFont.Weight.Medium)
        self.f_value = font(23, QFont.Weight.DemiBold, display=True, tnum=True, track=-0.02)
        self.f_unit = font(13)
        self.label_cap = QFontMetricsF(self.f_label).capHeight()
        self.value_cap = QFontMetricsF(self.f_value).capHeight()
        self.label_y = self.PAD + self.label_cap
        self.value_y = self.label_y + self.GAP + self.value_cap
        self.height_px = round(self.value_y + self.PAD)
        self.setFixedHeight(self.height_px)
        self.setMouseTracking(True)
        self._icons: list[tuple[QRectF, QPointF, str]] = []  # info icon hit area, centre and text, from the last paint
        self._hover: int | None = None
        self.tip = PointerTip(self)
        self._tip_timer = QTimer(self)
        self._tip_timer.setSingleShot(True)
        self._tip_timer.setInterval(self.TIP_DELAY_MS)
        self._tip_timer.timeout.connect(lambda: self.show_tip(self._hover))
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

    def info_at(self, pos: QPointF) -> str:
        """Return the info text for the icon under `pos`, or "".

        Args:
            pos (QPointF): Position in widget coordinates.

        Returns:
            str: Tooltip text.

        """
        return next((text for rect, _c, text in self._icons if rect.contains(pos)), "")

    def show_tip(self, index: int | None) -> None:
        """Open the tip for an info icon, pointing at it (or close it for None).

        Args:
            index (int | None): Icon index from the last paint.

        Returns:
            None

        """
        if index is None or index >= len(self._icons):
            self.tip.hide()
            return
        _rect, centre, text = self._icons[index]
        r = round(self.ICON_R)
        anchor = QRect(centre.toPoint() - QPoint(r, r), QSize(2 * r + 1, 2 * r + 1))
        self.tip.show_for(self, anchor, text)

    def hideEvent(self, event: QHideEvent | None) -> None:  # noqa: N802
        """Close the tip when the row is hidden (page switch, minimise).

        Args:
            event (QHideEvent | None): Hide event.

        Returns:
            None

        """
        self._tip_timer.stop()
        self.tip.hide()
        super().hideEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        """Brighten the info icon under the mouse.

        Args:
            event (QMouseEvent | None): Mouse event.

        Returns:
            None

        """
        if event is None:
            return
        hover = next((i for i, (rect, _c, _t) in enumerate(self._icons) if rect.contains(event.position())), None)
        if hover != self._hover:
            self._hover = hover
            self.tip.hide()
            if hover is None:
                self._tip_timer.stop()
                self.unsetCursor()
            else:
                self._tip_timer.start()
                self.setCursor(Qt.CursorShape.WhatsThisCursor)
            self.update()

    def leaveEvent(self, _event: object) -> None:  # noqa: N802
        """Clear the hover state.

        Args:
            _event (object): Leave event.

        Returns:
            None

        """
        self._tip_timer.stop()
        self.tip.hide()
        if self._hover is not None:
            self._hover = None
            self.unsetCursor()
            self.update()

    def sizeHint(self) -> QSize:  # noqa: N802
        """Preferred size.

        Returns:
            QSize: Size.

        """
        return QSize(600, self.height_px)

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
        self._icons = []
        for i, tile in enumerate(tiles):
            x = i * cell_w
            if i:
                p.setPen(QPen(theme.HAIR, 1))
                p.drawLine(QPointF(round(x) + 0.5, self.PAD), QPointF(round(x) + 0.5, self.height() - self.PAD))
            left = x + 16
            lx = _ink_x(left, tile.label, self.f_label)
            lw = theme.text(p, lx, self.label_y, tile.label, self.f_label, INK2)
            if tile.info:
                cx = lx + lw + 6 + self.ICON_R
                cy = self.label_y - self.label_cap / 2  # centred on the capitals
                hovered = self._hover == len(self._icons)
                draw_info_icon(p, cx, cy, INK2 if hovered else INK3, self.ICON_R)
                hit = QRectF(cx - 10, cy - 10, 20, 20)
                self._icons.append((hit, QPointF(cx, cy), tile.info))
            vx = _ink_x(left, tile.value, self.f_value)
            right = vx + theme.text(p, vx, self.value_y, tile.value, self.f_value, INK)
            if tile.unit:
                right += 5 + theme.text(p, right + 5, self.value_y, tile.unit, self.f_unit, INK3)
            if tile.spark:
                # Bars stand on the number's baseline and the tallest reaches its cap height.
                spark = QRectF(right + 10, self.value_y - self.value_cap, x + cell_w - 16 - right - 10, self.value_cap)
                self._spark(p, spark, tile.spark)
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
        bar_w = max(2.0, min(5.0, (r.width() - gap * (len(counts) - 1)) / len(counts)))
        x = r.left()  # right after the number, so the trend reads as part of it
        p.setPen(Qt.PenStyle.NoPen)
        for i, n in enumerate(counts):
            h = max(2.0, r.height() * n / top) if n else 1.5
            color = INK if i == len(counts) - 1 else theme.tint(46 if n else 18)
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
    p.setPen(QPen(theme.tint(50), 1.2, cap=Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(x, cy), QPointF(x + length, cy))
    p.drawLine(QPointF(x + length - 3, cy - 3), QPointF(x + length, cy))
    p.drawLine(QPointF(x + length - 3, cy + 3), QPointF(x + length, cy))


def draw_reprice(  # noqa: PLR0913, PLR0917
    p: QPainter,
    icons: IconStore,
    x: float,
    cy: float,
    right: float,
    ev: Entry | HotkeyEvent,
    *,
    copied_note: str | None = None,
) -> None:
    """Draw "1 Chaos -> 9 Vaal -13%" (or "1 Chaos" and `copied_note` for a copy), clipped at `right`.

    Args:
        p (QPainter): Painter.
        icons (IconStore): Currency icons.
        x (float): Left.
        cy (float): Vertical centre.
        right (float): Right limit.
        ev (Entry | HotkeyEvent): What to draw.
        copied_note (str | None): Text after a copied price, e.g. "copied \u00b7 now F2, then F3" with the bound keys
            (defaults to "copied").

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
        theme.text(p, x + 8, base, tr("copied") if copied_note is None else copied_note, font(12.5), INK3)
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
