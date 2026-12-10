"""Developer mode: the opt-in one-key reprice, its settings panel and the confirmation it needs.

Developer mode lets one key copy the item, open its price dialog and reprice it. That breaks GGG's
third-party policy (one game action and one clipboard read per key press), so it is off by default,
only turns on after the user confirms a warning that quotes the rules, and stays visible while on.
"""

import logging
from collections.abc import Callable

from PyQt6.QtCore import QEvent, QObject, QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QFont,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
)
from PyQt6.QtWidgets import QDoubleSpinBox, QHBoxLayout, QVBoxLayout, QWidget

from poemarcut.hotkeys import key_label
from poemarcut.i18n import tr
from poemarcut.ui import theme
from poemarcut.ui.controller import Controller
from poemarcut.ui.theme import AMBER, HAIR2, INK, INK2, INK3, font
from poemarcut.ui.widgets import HotkeyField, Label, Panel, Toggle, button, guard_wheel

logger = logging.getLogger(__name__)

# GGG's third-party policy, word for word (https://www.pathofexile.com/developer/docs#policy). Always in English:
# never pass these to tr.
BROKEN_RULES = (
    (
        "The resulting function may only perform one action that interacts with the game "
        "(sending a single chat message or command counts as one action)."
    ),
    "Reading from the screen or clipboard may only be performed once per manual key press.",
)


def draw_warning_icon(p: QPainter, cx: float, cy: float, color: QColor, size: float = 16) -> None:
    """Draw an outlined warning triangle with an exclamation mark.

    Args:
        p (QPainter): Painter.
        cx (float): Centre x.
        cy (float): Centre y.
        color (QColor): Stroke colour.
        size (float): Width of the triangle.

    Returns:
        None

    """
    h = size * 0.88
    path = QPainterPath()
    path.moveTo(cx, cy - h / 2)
    path.lineTo(cx + size / 2, cy + h / 2)
    path.lineTo(cx - size / 2, cy + h / 2)
    path.closeSubpath()
    pen = QPen(color, 1.5)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)
    p.drawLine(QPointF(cx, cy - h * 0.12), QPointF(cx, cy + h * 0.16))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)
    p.drawEllipse(QPointF(cx, cy + h * 0.33), 1.0, 1.0)


class _WarningIcon(QWidget):
    """A small amber warning triangle."""

    def __init__(self) -> None:
        """Create the icon.

        Returns:
            None

        """
        super().__init__()
        self.setFixedSize(20, 20)

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # noqa: N802
        """Paint the triangle.

        Args:
            _event (QPaintEvent | None): Paint event.

        Returns:
            None

        """
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        draw_warning_icon(p, 10, 10.5, AMBER, 17)
        p.end()


class _Quote(QWidget):
    """A quoted rule with a thin bar on its left."""

    def __init__(self, quote: str) -> None:
        """Create the quote.

        Args:
            quote (str): The quoted text.

        Returns:
            None

        """
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(13, 1, 0, 1)
        self.label = Label(f"“{quote}”", size=12.5, color=INK)
        self.label.setWordWrap(True)
        lay.addWidget(self.label)

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # noqa: N802
        """Paint the bar.

        Args:
            _event (QPaintEvent | None): Paint event.

        Returns:
            None

        """
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        theme.rrect(p, QRectF(0, 2, 2, self.height() - 4), 1, theme.with_alpha(AMBER, 150))
        p.end()


class _Card(QWidget):
    """The dialog's card."""

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # noqa: N802
        """Paint the card background.

        Args:
            _event (QPaintEvent | None): Paint event.

        Returns:
            None

        """
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        theme.rrect(p, QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 14, theme.CARD, HAIR2)
        p.end()


class ConfirmOverlay(QWidget):
    """A warning dialog drawn inside the app window, over a dimmed backdrop.

    It is a child of the window rather than a separate window, so it looks the same on every
    system (separate translucent windows draw black corners without a compositor).
    """

    accepted = pyqtSignal()
    rejected = pyqtSignal()

    CARD_W = 452
    CORNER = 12  # the app window's corner radius

    def __init__(self, host: QWidget, title: str, body: str, quotes: tuple[str, ...], footer: str, confirm_label: str) -> None:  # noqa: PLR0913, PLR0917
        """Create the dialog (hidden until `open`).

        Args:
            host (QWidget): The app window to cover.
            title (str): Heading.
            body (str): Text above the quotes.
            quotes (tuple[str, ...]): Quoted rules.
            footer (str): Text under the quotes.
            confirm_label (str): Text of the confirm button.

        Returns:
            None

        """
        super().__init__(host)
        self.hide()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 24, 24, 24)
        outer.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        self.card = _Card()
        self.card.setFixedWidth(self.CARD_W)
        row.addWidget(self.card)
        row.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(1)

        lay = QVBoxLayout(self.card)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(10)
        head = QHBoxLayout()
        head.setSpacing(10)
        head.addWidget(_WarningIcon(), 0, Qt.AlignmentFlag.AlignVCenter)
        self.title = Label(title, size=15, weight=QFont.Weight.Medium)
        self.title.setFont(font(15, QFont.Weight.Medium, display=True, track=-0.01))
        head.addWidget(self.title, 1)
        lay.addLayout(head)
        self.body = Label(body, size=12.5, color=INK2)
        self.body.setWordWrap(True)
        lay.addWidget(self.body)
        self.quotes = [_Quote(q) for q in quotes]
        for quote in self.quotes:
            lay.addWidget(quote)
        self.footer = Label(footer, size=12.5, color=INK2)
        self.footer.setWordWrap(True)
        lay.addWidget(self.footer)
        lay.addSpacing(6)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch(1)
        self.cancel_button = button(tr("Cancel"), on_click=self._reject)
        self.confirm_button = button(confirm_label, on_click=self._accept)
        self.confirm_button.setStyleSheet(theme.danger_button_style())
        theme.changes.changed.connect(self._restyle)
        for b in (self.cancel_button, self.confirm_button):
            b.setAutoDefault(True)
            buttons.addWidget(b)
        lay.addLayout(buttons)
        host.installEventFilter(self)

    def _restyle(self) -> None:
        """Recolour the confirm button after a theme switch.

        Returns:
            None

        """
        self.confirm_button.setStyleSheet(theme.danger_button_style())

    def open(self) -> None:
        """Show the dialog over the window, with Cancel focused.

        Returns:
            None

        """
        self._fit()
        self.show()
        self.raise_()
        self.cancel_button.setFocus()

    def _fit(self) -> None:
        """Cover the window's visible area (inside its shadow margin).

        Returns:
            None

        """
        host = self.parentWidget()
        if host is None:
            return
        rect = host.rect()
        lay = host.layout()
        if lay is not None:
            m = lay.contentsMargins()
            rect = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        self.setGeometry(rect)

    def eventFilter(self, watched: QObject | None, event: QEvent | None) -> bool:  # noqa: N802
        """Follow the window's size.

        Args:
            watched (QObject | None): The window.
            event (QEvent | None): Its event.

        Returns:
            bool: Always False, so the window still gets the event.

        """
        if event is not None and event.type() == QEvent.Type.Resize and watched is self.parentWidget() and self.isVisible():
            self._fit()
        return False

    def _close(self) -> None:
        """Hide and dispose of the dialog.

        Returns:
            None

        """
        host = self.parentWidget()
        if host is not None:
            host.removeEventFilter(self)
        self.hide()
        self.deleteLater()

    def _accept(self) -> None:
        """Confirm.

        Returns:
            None

        """
        self._close()
        self.accepted.emit()

    def _reject(self) -> None:
        """Cancel.

        Returns:
            None

        """
        self._close()
        self.rejected.emit()

    def keyPressEvent(self, event: QKeyEvent | None) -> None:  # noqa: N802
        """Cancel on Escape.

        Args:
            event (QKeyEvent | None): Key press.

        Returns:
            None

        """
        if event is not None and event.key() == Qt.Key.Key_Escape:
            self._reject()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        """Cancel on a click outside the card.

        Args:
            event (QMouseEvent | None): Mouse press.

        Returns:
            None

        """
        if event is not None and not self.card.geometry().contains(event.position().toPoint()):
            self._reject()

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # noqa: N802
        """Dim the window behind the card.

        Args:
            _event (QPaintEvent | None): Paint event.

        Returns:
            None

        """
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        theme.rrect(p, QRectF(self.rect()), self.CORNER, theme.SCRIM)
        p.end()


def confirm_dev_mode(host: QWidget, combo_key: str) -> ConfirmOverlay:
    """Create the warning shown before developer mode turns on.

    Args:
        host (QWidget): The app window.
        combo_key (str): The one-key reprice key, e.g. "F5".

    Returns:
        ConfirmOverlay: The dialog, not yet open.

    """
    return ConfirmOverlay(
        host,
        tr("Turn on developer mode?"),
        tr(
            "{key} would copy the item, open its price dialog and reprice it in one press: three game actions "
            "and two clipboard reads. GGG's third-party policy says:",
            key=combo_key,
        ),
        BROKEN_RULES,
        tr("Breaking these rules can get your account banned, and GGG hasn't approved this tool. Only turn it on if you accept that risk."),
        tr("Turn on anyway"),
    )


class DevModePanel(Panel):
    """The Hotkeys page's developer mode switch, with the one-key reprice key and its wait under it."""

    def __init__(self, controller: Controller, on_capture: Callable[[str], None]) -> None:
        """Create the panel.

        Args:
            controller (Controller): App state.
            on_capture (Callable[[str], None]): Saves a new one-key reprice key (checks clashes).

        Returns:
            None

        """
        super().__init__()
        self.c = controller
        self.sm = controller.settings_manager
        lg = self.sm.settings.logic
        self.overlay: ConfirmOverlay | None = None
        self.toggle = Toggle(checked=lg.dev_mode)
        self.main_row = self.add_row(tr("Developer mode"), "", self.toggle)
        self.key_field = HotkeyField(self.sm.settings.keys.combo_key)
        self.key_field.captured.connect(on_capture)
        self.key_row = self.add_row(
            tr("One-key reprice"),
            tr("Copies the hovered item, opens its price dialog and reprices it. Press it with the dialog closed."),
            self.key_field,
        )
        self.wait = QDoubleSpinBox()
        self.wait.setRange(0.1, 3.0)
        self.wait.setSingleStep(0.05)
        self.wait.setDecimals(2)
        self.wait.setSuffix(" s")
        self.wait.setValue(lg.combo_open_delay)
        self.wait.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        self.wait.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.wait.setFont(font(13, tnum=True))
        self.wait.setFixedWidth(92)
        self.wait.setKeyboardTracking(False)
        guard_wheel(self.wait)
        self.wait_row = self.add_row(
            tr("Dialog wait"),
            tr("Time the price dialog gets to open before repricing. Raise it if the price sometimes isn't pasted."),
            self.wait,
        )
        for row in (self.key_row, self.wait_row):
            lay = row.layout()
            if lay is not None:
                lay.setContentsMargins(36, 9, 16, 9)  # indented: options of developer mode
        self.toggle.toggled.connect(self._on_toggled)
        self.wait.valueChanged.connect(self._save_wait)
        self.sm.settings_changed.connect(self._on_setting)
        self._sync()

    def _combo_key(self) -> str:
        """Return the one-key reprice key for texts, e.g. "F5".

        Returns:
            str: The key as it is shown everywhere else (see `hotkeys.key_label`).

        """
        return key_label(str(self.sm.settings.keys.combo_key))

    def _on_toggled(self, on: bool) -> None:  # noqa: FBT001
        """Turn developer mode off at once, or ask before turning it on.

        Args:
            on (bool): The switch's new state.

        Returns:
            None

        """
        if not on:
            self.sm.update("logic", dev_mode=False)
            return
        if self.sm.settings.logic.dev_mode:
            return
        self.toggle.set_checked_quietly(False)  # stays off until the user confirms
        self.ask()

    def ask(self) -> ConfirmOverlay:
        """Open the warning; developer mode turns on only if the user confirms it.

        Returns:
            ConfirmOverlay: The open dialog.

        """
        if self.overlay is not None:
            self.overlay.deleteLater()
        self.overlay = confirm_dev_mode(self.window(), self._combo_key())
        self.overlay.accepted.connect(self._turn_on)
        self.overlay.destroyed.connect(self._forget_overlay)
        self.overlay.open()
        return self.overlay

    def _forget_overlay(self) -> None:
        """Drop the reference to a closed dialog.

        Returns:
            None

        """
        self.overlay = None

    def _turn_on(self) -> None:
        """Turn developer mode on after the user confirmed.

        Returns:
            None

        """
        logger.warning("Developer mode turned on by the user (one-key reprice breaks GGG's one-action rule).")
        self.sm.update("logic", dev_mode=True)

    def _save_wait(self, value: float) -> None:
        """Save the dialog wait.

        Args:
            value (float): Seconds.

        Returns:
            None

        """
        try:
            self.sm.update("logic", combo_open_delay=round(value, 2))
        except ValueError:
            logger.warning("Invalid developer mode wait: %s", value)

    def _on_setting(self, field: str, value: object) -> None:
        """Follow changes made elsewhere.

        Args:
            field (str): "section.field".
            value (object): New value.

        Returns:
            None

        """
        if field == "logic.dev_mode":
            self.toggle.set_checked_quietly(bool(value))
            self._sync()
        elif field == "logic.combo_open_delay":
            self.wait.blockSignals(True)  # noqa: FBT003
            self.wait.setValue(float(value))  # type: ignore[arg-type]
            self.wait.blockSignals(False)  # noqa: FBT003
        elif field == "keys.combo_key":
            self._sync()

    def _sync(self) -> None:
        """Show the options and the right warning for the current state.

        Returns:
            None

        """
        on = bool(self.sm.settings.logic.dev_mode)
        self.key_row.setVisible(on)
        self.wait_row.setVisible(on)
        if on:
            self.main_row.hint.setText(
                tr("On. {key} does three game actions in one press, which GGG's rules don't allow. Use at your own risk.", key=self._combo_key())
            )
            self.main_row.hint.set_color(AMBER)
        else:
            self.main_row.hint.setText(
                tr("Adds a key that copies, opens and reprices in one press. That breaks GGG's one-action rule and can get your account banned.")
            )
            self.main_row.hint.set_color(INK3)
        self.main_row.hint.setVisible(True)
        self.update()

