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

from poemarcut.keyboard import HotkeyEvent
from poemarcut.ui import theme
from poemarcut.ui.fmt import MINUS, short_name
from poemarcut.ui.theme import AMBER, DANGER, INK, INK2, INK3, font
from poemarcut.ui.widgets import IconStore, draw_orb

SHOW_MS = 2400
FADE_MS = 350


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
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._fade_out)
        self._fade = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.setDuration(FADE_MS)
        self._fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade.finished.connect(self._on_fade_done)

    def show_event(self, event: HotkeyEvent) -> None:
        """Show an event near the mouse cursor.

        Args:
            event (HotkeyEvent): What happened.

        Returns:
            None

        """
        self.event = event
        self.resize(self._content_width() + 28, 54)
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
        self._hide_timer.start(SHOW_MS)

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

    def _lines(self) -> tuple[str, str]:
        """Return the main text and the detail text.

        Returns:
            tuple[str, str]: (main, detail).

        """
        ev = self.event
        if ev is None:
            return "", ""
        if ev.kind == "repriced":
            main = f"{ev.old_price} {short_name(ev.old_currency)}   →   {ev.new_price} {short_name(ev.new_currency)}"
            detail = f"{MINUS}{ev.cut_percent:.0f}%" if ev.cut_percent is not None else ""
            return main, detail
        return ev.message, ""

    def _content_width(self) -> int:
        """Measure the content.

        Returns:
            int: Width in pixels.

        """
        main, detail = self._lines()
        f = font(13.5, QFont.Weight.Medium, tnum=True) if self.event is not None and self.event.kind == "repriced" else font(13, QFont.Weight.Medium)
        w = QFontMetricsF(f).horizontalAdvance(main)
        if detail:
            w += 10 + QFontMetricsF(font(12.5, tnum=True)).horizontalAdvance(detail)
        if self.event is not None and self.event.kind == "repriced":
            w += 2 * 24  # two currency icons
        else:
            w += 18  # status dot
        return int(min(w, 520))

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
        main, detail = self._lines()
        cy = r.center().y()
        x = r.left() + 14
        if ev.kind == "repriced":
            draw_orb(p, self.icons, ev.old_currency or "", x + 8, cy, 18)
            x += 22
            x += theme.text(p, x, cy + 5, f"{ev.old_price} {short_name(ev.old_currency)}", font(13.5, tnum=True), INK2)
            x += 10
            p.setPen(QPen(QColor(255, 255, 255, 70), 1.3, cap=Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(x, cy), QPointF(x + 14, cy))
            p.drawLine(QPointF(x + 10, cy - 3.5), QPointF(x + 14, cy))
            p.drawLine(QPointF(x + 10, cy + 3.5), QPointF(x + 14, cy))
            x += 24
            draw_orb(p, self.icons, ev.new_currency or "", x + 8, cy, 18)
            x += 22
            x += theme.text(p, x, cy + 5, f"{ev.new_price} {short_name(ev.new_currency)}", font(13.5, QFont.Weight.Medium, tnum=True), INK)
            if detail:
                theme.text(p, x + 10, cy + 4.5, detail, font(12.5, tnum=True), INK3)
        else:
            color = DANGER if ev.kind == "error" else AMBER if ev.kind == "warning" else INK2
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            p.drawEllipse(QPointF(x + 4, cy), 3.5, 3.5)
            f = font(13, QFont.Weight.Medium)
            text = QFontMetricsF(f).elidedText(main, Qt.TextElideMode.ElideRight, r.width() - 40)
            theme.text(p, x + 16, cy + 5, text, f, INK)
        p.end()
