"""A short message at the bottom of the window ("Prices updated", "History cleared"), then it fades away."""

from PyQt6.QtCore import (
    QEasingCurve,
    QEvent,
    QObject,
    QPointF,
    QRectF,
    Qt,
    QTimer,
    QVariantAnimation,
)
from PyQt6.QtGui import QColor, QFontMetricsF, QPainter, QPaintEvent, QPen
from PyQt6.QtWidgets import QWidget

from poemarcut.ui import theme
from poemarcut.ui.theme import AMBER, INK, LIVE, font

SHOW_MS = 3200
SHOW_MS_WARN = 5000
FADE_MS = 220
HEIGHT = 38
MARGIN_BOTTOM = 18


class Snackbar(QWidget):
    """A pill-shaped message floating over the bottom of its parent. It ignores the mouse."""

    def __init__(self, parent: QWidget) -> None:
        """Create the (hidden) snackbar.

        Args:
            parent (QWidget): Widget to float over.

        Returns:
            None

        """
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.message = ""
        self.tone = "ok"
        self._opacity = 0.0
        self._hide_timer = QTimer(self)  # hides the message; display only
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._fade_out)
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(FADE_MS)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._set_opacity)
        self._anim.finished.connect(self._on_anim_done)
        parent.installEventFilter(self)
        self.hide()

    def eventFilter(self, obj: QObject | None, event: QEvent | None) -> bool:  # noqa: N802
        """Stay centred when the parent resizes.

        Args:
            obj (QObject | None): Watched object.
            event (QEvent | None): Event.

        Returns:
            bool: False (never consumes the event).

        """
        if obj is self.parentWidget() and event is not None and event.type() == QEvent.Type.Resize and self.isVisible():
            self.reposition()
        return False

    def show_message(self, message: str, tone: str = "ok") -> None:
        """Show a message.

        Args:
            message (str): Text.
            tone (str): "ok" (green tick) or "warn" (amber mark).

        Returns:
            None

        """
        self.message = message
        self.tone = tone
        self.reposition()
        self.show()
        self.raise_()
        self._anim.stop()
        self._anim.setStartValue(self._opacity)
        self._anim.setEndValue(1.0)
        self._anim.start()
        self._hide_timer.start(SHOW_MS_WARN if tone == "warn" else SHOW_MS)
        self.update()

    def reposition(self) -> None:
        """Size to the text and centre at the bottom of the parent.

        Returns:
            None

        """
        parent = self.parentWidget()
        if parent is None:
            return
        max_w = max(200.0, parent.width() - 48.0)
        text_w = QFontMetricsF(font(12.5)).horizontalAdvance(self.message)
        w = min(max_w, text_w + 52.0)
        self.setGeometry(int((parent.width() - w) / 2), int(parent.height() - HEIGHT - MARGIN_BOTTOM), int(w), HEIGHT)

    def _fade_out(self) -> None:
        """Start fading out.

        Returns:
            None

        """
        self._anim.stop()
        self._anim.setStartValue(self._opacity)
        self._anim.setEndValue(0.0)
        self._anim.start()

    def _set_opacity(self, value: object) -> None:
        """Animation step.

        Args:
            value (object): Opacity 0-1.

        Returns:
            None

        """
        self._opacity = float(value)  # type: ignore[arg-type]
        self.update()

    def _on_anim_done(self) -> None:
        """Hide once faded out.

        Returns:
            None

        """
        if self._opacity <= 0.01:  # noqa: PLR2004
            self.hide()

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # noqa: N802
        """Paint the pill.

        Args:
            _event (QPaintEvent | None): Paint event.

        Returns:
            None

        """
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(self._opacity)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        theme.rrect(p, r, r.height() / 2, QColor("#1b1b1e"), QColor(255, 255, 255, 30))
        cy = r.center().y()
        accent = AMBER if self.tone == "warn" else LIVE
        p.setPen(QPen(accent, 1.4, cap=Qt.PenCapStyle.RoundCap, join=Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        cx = 20.0
        p.drawEllipse(QPointF(cx, cy), 6.5, 6.5)
        if self.tone == "warn":
            p.drawLine(QPointF(cx, cy - 3), QPointF(cx, cy + 0.5))
            p.drawPoint(QPointF(cx, cy + 3))
        else:
            p.drawLine(QPointF(cx - 3, cy), QPointF(cx - 1, cy + 2.2))
            p.drawLine(QPointF(cx - 1, cy + 2.2), QPointF(cx + 3, cy - 2))
        text = QFontMetricsF(font(12.5)).elidedText(self.message, Qt.TextElideMode.ElideRight, r.width() - 50)
        theme.text(p, 34, cy + 4.5, text, font(12.5), INK)
        p.end()
