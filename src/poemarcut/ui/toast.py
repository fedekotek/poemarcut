"""A small pop-up near the cursor after a reprice. It never takes focus or receives clicks."""

from PyQt6.QtCore import (
    QEasingCurve,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRectF,
    Qt,
    QTimer,
)
from PyQt6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QFontMetricsF,
    QGuiApplication,
    QPainter,
    QPaintEvent,
    QPen,
)
from PyQt6.QtWidgets import QWidget

from poemarcut.history import STUCK_AFTER
from poemarcut.keyboard import HotkeyEvent
from poemarcut.ui import theme
from poemarcut.ui.fmt import MINUS, short_name
from poemarcut.ui.theme import AMBER, DANGER, INK, INK2, INK3, font
from poemarcut.ui.widgets import IconStore, draw_orb

SHOW_MS = 2400
SHOW_MS_MESSAGE = 4500  # warnings need time to read
FADE_MS = 350
MAX_TEXT_W = 420
PAD_X = 14
PAD_Y = 10


def lowered_text(times: int) -> str:
    """Say how many times an item has been lowered, for the reprice pop-up.

    Args:
        times (int): Reprices of the item, the current one included.

    Returns:
        str: e.g. "lowered twice", "lowered 3 times", or "" for the first time.

    """
    if times < 2:  # noqa: PLR2004
        return ""
    return "lowered twice" if times == 2 else f"lowered {times} times"  # noqa: PLR2004


class Toast(QWidget):
    """Shows one hotkey event for a moment, then fades out."""

    def __init__(self, icons: IconStore) -> None:
        """Create the (hidden) pop-up.

        Args:
            icons (IconStore): Currency icons.

        Returns:
            None

        """
        super().__init__(
            None,
            Qt.WindowType.ToolTip
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.WindowTransparentForInput,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.icons = icons
        self.event: HotkeyEvent | None = None
        self.times_lowered = 0
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._fade_out)
        self._fade = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.setDuration(FADE_MS)
        self._fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade.finished.connect(self._on_fade_done)

    def show_event(self, event: HotkeyEvent, times_lowered: int = 0) -> None:
        """Show an event near the mouse cursor.

        Args:
            event (HotkeyEvent): What happened.
            times_lowered (int): For a reprice, how many times PoEMarcut has lowered this item, this one included.

        Returns:
            None

        """
        self.event = event
        self.times_lowered = times_lowered
        width, height = self._content_size()
        self.resize(width + 2 * PAD_X + 8, height + 2 * PAD_Y + 10)
        pos = QCursor.pos() + QPoint(18, 22)
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            pos.setX(min(max(pos.x(), area.left() + 8), area.right() - self.width() - 8))
            pos.setY(min(max(pos.y(), area.top() + 8), area.bottom() - self.height() - 8))
        self.move(pos)
        self._fade.stop()
        self.setWindowOpacity(1.0)
        self.show()
        self.raise_()
        self.update()
        self._hide_timer.start(SHOW_MS if event.kind in {"repriced", "copied"} else SHOW_MS_MESSAGE)

    def _fade_out(self) -> None:
        """Start fading out.

        Returns:
            None

        """
        self._fade.setStartValue(self.windowOpacity())
        self._fade.setEndValue(0.0)
        self._fade.start()

    def _on_fade_done(self) -> None:
        """Hide once faded out.

        Returns:
            None

        """
        if self.windowOpacity() <= 0.01:  # noqa: PLR2004
            self.hide()

    @staticmethod
    def _amount(price: int | None, currency_id: str | None) -> str:
        """Format a price with its currency, or just the number when the currency is unknown.

        Args:
            price (int | None): Price.
            currency_id (str | None): Currency id.

        Returns:
            str: e.g. "9 Vaal" or "3".

        """
        return f"{price} {short_name(currency_id)}" if currency_id else f"{price}"

    def _parts(self) -> list[tuple[str, str | None, QFont, QColor]]:
        """Return the pieces of a one-line event: (text, currency icon, font, colour).

        Returns:
            list[tuple[str, str | None, QFont, QColor]]: Pieces, drawn left to right with an arrow
            between the first two for reprices.

        """
        ev = self.event
        if ev is None:
            return []
        if ev.kind == "repriced":
            cut = f"{MINUS}{ev.cut_percent:.0f}%" if ev.cut_percent is not None else ""
            if ev.old_currency is None:
                cut = f"{cut}  \u00b7  currency not copied" if cut else "currency not copied"
            parts = [
                (self._amount(ev.old_price, ev.old_currency), ev.old_currency, font(13.5, tnum=True), INK2),
                (self._amount(ev.new_price, ev.new_currency), ev.new_currency, font(13.5, QFont.Weight.Medium, tnum=True), INK),
                (cut, None, font(12.5, tnum=True), INK3),
            ]
            times = lowered_text(self.times_lowered)
            if times:
                # Amber from the 3rd time, like the History tab's "Repriced most" list: it may not be selling.
                parts.append((times, None, font(12.5, QFont.Weight.Medium if self.times_lowered >= STUCK_AFTER else QFont.Weight.Normal), AMBER if self.times_lowered >= STUCK_AFTER else INK3))
            return parts
        if ev.kind == "copied":
            return [
                ("Copied", None, font(13.5), INK2),
                (self._amount(ev.old_price, ev.old_currency), ev.old_currency, font(13.5, QFont.Weight.Medium, tnum=True), INK),
                (ev.item_name or "", None, font(12.5), INK3),
            ]
        return []

    def _content_size(self) -> tuple[int, int]:
        """Measure the content.

        Returns:
            tuple[int, int]: Width and height in pixels.

        """
        ev = self.event
        if ev is None:
            return 0, 0
        parts = self._parts()
        if parts:
            w = 0.0
            for i, (text, icon, f, _c) in enumerate(parts):
                if not text:
                    continue
                w += QFontMetricsF(f).horizontalAdvance(text) + (22 if icon else 0) + (10 if i else 0)
                if ev.kind == "repriced" and i == 0:
                    w += 24  # arrow
            return int(min(w + 4, MAX_TEXT_W + 40)), 26
        f = font(13, QFont.Weight.Medium)
        rect = QFontMetricsF(f).boundingRect(QRectF(0, 0, MAX_TEXT_W, 1000), int(Qt.TextFlag.TextWordWrap), ev.message)
        return int(rect.width()) + 18, max(26, int(rect.height()) + 4)

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # noqa: N802
        """Paint the pop-up.

        Args:
            _event (QPaintEvent | None): Paint event.

        Returns:
            None

        """
        ev = self.event
        if ev is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(4, 4, -4, -6)
        for i in range(4, 0, -1):
            theme.rrect(p, r.adjusted(-i, -i + 2, i, i + 2), 12 + i, QColor(0, 0, 0, 18))
        theme.rrect(p, r, 12, QColor(17, 17, 19, 245), QColor(255, 255, 255, 28))
        cy = r.center().y()
        x = r.left() + PAD_X
        parts = self._parts()
        if parts:
            right = r.right() - PAD_X
            for i, (text, icon, f, color) in enumerate(parts):
                if not text:
                    continue
                if i:
                    x += 10
                if icon:
                    draw_orb(p, self.icons, icon, x + 8, cy, 18)
                    x += 22
                shown = QFontMetricsF(f).elidedText(text, Qt.TextElideMode.ElideRight, max(0.0, right - x))
                x += theme.text(p, x, cy + 5, shown, f, color)
                if ev.kind == "repriced" and i == 0:
                    x += 10
                    p.setPen(QPen(QColor(255, 255, 255, 70), 1.3, cap=Qt.PenCapStyle.RoundCap))
                    p.drawLine(QPointF(x, cy), QPointF(x + 14, cy))
                    p.drawLine(QPointF(x + 10, cy - 3.5), QPointF(x + 14, cy))
                    p.drawLine(QPointF(x + 10, cy + 3.5), QPointF(x + 14, cy))
                    x += 14
        else:
            color = DANGER if ev.kind == "error" else AMBER if ev.kind == "warning" else INK2
            text_rect = QRectF(x + 16, r.top() + PAD_Y, r.width() - 2 * PAD_X - 16, r.height() - 2 * PAD_Y)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            p.drawEllipse(QPointF(x + 4, text_rect.top() + 10), 3.5, 3.5)
            p.setFont(font(13, QFont.Weight.Medium))
            p.setPen(INK)
            p.drawText(text_rect, int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), ev.message)
        p.end()
