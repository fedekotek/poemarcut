"""Reusable painted widgets: panels with setting rows, switches, segmented controls, key caps and icons."""

import logging
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor

from PyQt6.QtCore import (
    QEasingCurve,
    QEvent,
    QObject,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    QVariantAnimation,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetricsF,
    QIcon,
    QKeyEvent,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
)
from PyQt6.QtWidgets import (
    QAbstractButton,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from poemarcut import constants, currency, hotkeys, keyboard
from poemarcut.i18n import tr
from poemarcut.ui import theme
from poemarcut.ui.theme import HAIR, HAIR2, INK, INK2, INK3, font, hline, rrect

logger = logging.getLogger(__name__)


class IconStore(QObject):
    """Loads currency icons in the background and caches them as pixmaps.

    Emits `icon_ready(currency_id)` when an icon becomes available so widgets can repaint.
    """

    icon_ready = pyqtSignal(str)
    _loaded = pyqtSignal(str, str)

    def __init__(self) -> None:
        """Create an empty store with two download threads.

        Returns:
            None

        """
        super().__init__()
        self._pixmaps: dict[str, QPixmap] = {}
        self._pending: set[str] = set()
        self._images: dict[str, str | None] = {}
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="poemarcut-icons")
        self._loaded.connect(self._on_loaded)

    def set_image_paths(self, images: dict[str, str | None]) -> None:
        """Remember where each currency's icon can be downloaded from.

        Args:
            images (dict[str, str | None]): Currency id to GGG image path.

        Returns:
            None

        """
        self._images.update(images)

    def pixmap(self, currency_id: str) -> QPixmap | None:
        """Return a currency's icon, starting a background load if it isn't ready yet.

        Args:
            currency_id (str): Currency id.

        Returns:
            QPixmap | None: The icon, or None until it has loaded.

        """
        pm = self._pixmaps.get(currency_id)
        if pm is not None:
            return pm
        if currency_id not in self._pending:
            self._pending.add(currency_id)
            image = self._images.get(currency_id)
            self._executor.submit(self._load, currency_id, image)
        return None

    def icon(self, currency_id: str) -> QIcon:
        """Return a currency's icon as a QIcon (empty until loaded).

        Args:
            currency_id (str): Currency id.

        Returns:
            QIcon: The icon.

        """
        pm = self.pixmap(currency_id)
        return QIcon(pm) if pm is not None else QIcon()

    def _load(self, currency_id: str, image: str | None) -> None:
        """Find or download an icon file (runs on a worker thread).

        Args:
            currency_id (str): Currency id.
            image (str | None): GGG image path.

        Returns:
            None

        """
        try:
            path = currency.icon_file(currency_id, image)
        except OSError:
            logger.exception("Icon lookup failed for %s", currency_id)
            path = None
        self._loaded.emit(currency_id, str(path) if path else "")

    def _on_loaded(self, currency_id: str, path: str) -> None:
        """Turn a loaded file into a pixmap on the GUI thread.

        Args:
            currency_id (str): Currency id.
            path (str): Icon file path, or "" if unavailable.

        Returns:
            None

        """
        if not path:
            # Try again later (e.g. once prices with image paths have loaded).
            self._pending.discard(currency_id)
            return
        pm = QPixmap(path)
        if pm.isNull():
            return
        self._pixmaps[currency_id] = pm
        self.icon_ready.emit(currency_id)


def draw_orb(p: QPainter, store: IconStore | None, currency_id: str, cx: float, cy: float, size: float) -> None:  # noqa: PLR0913, PLR0917
    """Draw a currency icon centred at (cx, cy), or a faint disc while it loads.

    Args:
        p (QPainter): Painter.
        store (IconStore | None): Icon store.
        currency_id (str): Currency id.
        cx (float): Centre x.
        cy (float): Centre y.
        size (float): Icon size in pixels.

    Returns:
        None

    """
    pm = store.pixmap(currency_id) if store is not None else None
    if pm is None:
        p.setPen(QPen(HAIR2, 1))
        p.setBrush(theme.tint(8))
        p.drawEllipse(QPointF(cx, cy), size * 0.32, size * 0.32)
        return
    p.save()
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.drawPixmap(QRectF(cx - size / 2, cy - size / 2, size, size), pm, QRectF(pm.rect()))
    p.restore()


def draw_keycap(p: QPainter, x: float, y: float, label: str) -> float:
    """Draw a keyboard key cap with its top-left at (x, y).

    Args:
        p (QPainter): Painter.
        x (float): Left edge.
        y (float): Top edge.
        label (str): Key label, e.g. "F3".

    Returns:
        float: The key's width.

    """
    f = font(11, QFont.Weight.Medium, track=0)
    p.setFont(f)
    w = max(26.0, p.fontMetrics().horizontalAdvance(label) + 14.0)
    r = QRectF(x, y, w, 22)
    rrect(p, r.translated(0, 1.5), 6, theme.KEY_WALL)  # key wall
    g = QLinearGradient(0, y, 0, y + 22)
    g.setColorAt(0, theme.KEY_TOP)
    g.setColorAt(1, theme.KEY_BOTTOM)
    rrect(p, r, 6, QBrush(g), HAIR2)
    hline(p, x + 5, x + w - 5, y + 1, theme.sheen(22))  # top light
    theme.text(p, x + w / 2, y + 15, label, f, INK, "c")
    return w


def key_label(key_str: str) -> str:
    """Return a short display label for a hotkey setting string.

    Args:
        key_str (str): Setting value, e.g. "f3", "a", "vk:65".

    Returns:
        str: Label such as "F3" or "A".

    """
    return hotkeys.key_label(key_str)


class PointerTip(QWidget):
    """A tooltip with a small arrow pointing at the thing it explains.

    It is drawn inside the app window (not as a separate window), so its rounded corners and
    arrow blend with what is under them on every system. It sits below its anchor (above it near
    the bottom of the window), centred on it where the window allows, and the arrow always points
    at the anchor's centre.
    """

    ARROW = 6.0
    GAP = 3.0  # anchor edge to the arrow's tip
    PAD_X = 11.0
    PAD_Y = 8.0
    RADIUS = 7.0
    MAX_TEXT_W = 260.0
    FILL = theme.POINTER_TIP
    BORDER = theme.POINTER_TIP_BORDER

    def __init__(self, parent: QWidget | None = None) -> None:
        """Create the (hidden) tip.

        Args:
            parent (QWidget | None): Initial owner; `show_for` moves the tip into the anchor's window.

        Returns:
            None

        """
        super().__init__(parent)
        self.hide()
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.text = ""
        self.title: str | None = None
        self.below = True
        self.arrow_x = 0.0  # arrow tip, in tip coordinates
        self._font = font(12.5)
        self._title_font = font(12.5, QFont.Weight.Medium)
        self._body_font = font(12)
        self._text_rect = QRectF()
        self._title_rect = QRectF()

    def show_for(self, owner: QWidget, anchor: QRect, text: str, *, title: str | None = None, width: float | None = None) -> None:
        """Show `text` pointing at `anchor`.

        Args:
            owner (QWidget): Widget the anchor belongs to; the tip is shown in its window.
            anchor (QRect): What the tip explains, in `owner`'s coordinates.
            text (str): Tip text; wraps at a comfortable width.
            title (str | None): A heading above the text, e.g. an item's name (the text is then a little smaller).
            width (float | None): Widest the text may get before wrapping; defaults to `MAX_TEXT_W`.

        Returns:
            None

        """
        host = owner.window()
        if self.parentWidget() is not host:
            self.setParent(host)
        anchor = QRect(owner.mapTo(host, anchor.topLeft()), anchor.size())
        self.text = text
        self.title = title or None
        max_w = width or self.MAX_TEXT_W
        wrap = Qt.TextFlag.TextWordWrap
        body_font = self._body_font if self.title else self._font
        bounds = QFontMetricsF(body_font).boundingRect(QRectF(0, 0, max_w, 10_000), wrap, text) if text else QRectF()
        head = QFontMetricsF(self._title_font).boundingRect(QRectF(0, 0, max_w, 10_000), wrap, self.title) if self.title else QRectF()
        gap = 6.0 if self.title and text else 0.0
        content_w = max(bounds.width(), head.width())
        content_h = head.height() + gap + bounds.height()
        w = round(content_w + 2 * self.PAD_X) + 1
        h = round(content_h + 2 * self.PAD_Y + self.ARROW) + 1
        layout = host.layout()
        m = layout.contentsMargins() if layout is not None else None  # e.g. the window's shadow margin
        area = host.rect().adjusted(m.left(), m.top(), -m.right(), -m.bottom()) if m is not None else host.rect()
        area = area.adjusted(4, 4, -4, -4)
        room_below = area.bottom() - anchor.bottom() - self.GAP
        room_above = anchor.top() - self.GAP - area.top()
        self.below = room_below >= h or (room_above < h and room_below >= room_above)  # a tall tip goes where it fits best
        cx = anchor.center().x() + (anchor.width() % 2) / 2
        x = round(min(max(cx - w / 2, area.left() + 4), area.right() - 4 - w))
        y = round(anchor.bottom() + 1 + self.GAP if self.below else max(area.top(), anchor.top() - self.GAP - h))
        self.arrow_x = min(max(cx - x, self.RADIUS + self.ARROW), w - self.RADIUS - self.ARROW)
        top = (self.ARROW if self.below else 0.0) + self.PAD_Y
        self._title_rect = QRectF(self.PAD_X, top, head.width() + 1, head.height())
        self._text_rect = QRectF(self.PAD_X, top + head.height() + gap, bounds.width() + 1, bounds.height())
        self.setGeometry(x, y, w, h)
        self.show()
        self.raise_()
        self.update()

    def arrow_tip(self) -> QPoint:
        """Return where the arrow points, in global coordinates.

        Returns:
            QPoint: The arrow's tip.

        """
        y = 0 if self.below else self.height()
        return self.mapToGlobal(QPoint(round(self.arrow_x), y))

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # noqa: N802
        """Paint the bubble, its arrow and the text.

        Args:
            _event (QPaintEvent | None): Paint event.

        Returns:
            None

        """
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h, a = float(self.width()), float(self.height()), self.ARROW
        body = QRectF(0.5, a + 0.5, w - 1, h - a - 1) if self.below else QRectF(0.5, 0.5, w - 1, h - a - 1)
        shape = QPainterPath()
        shape.addRoundedRect(body, self.RADIUS, self.RADIUS)
        arrow = QPainterPath()
        ax = self.arrow_x
        if self.below:
            arrow.moveTo(ax - a, a + 1)
            arrow.lineTo(ax, 0.5)
            arrow.lineTo(ax + a, a + 1)
        else:
            arrow.moveTo(ax - a, h - a - 1)
            arrow.lineTo(ax, h - 0.5)
            arrow.lineTo(ax + a, h - a - 1)
        arrow.closeSubpath()
        shape = shape.united(arrow)
        p.fillPath(shape, self.FILL)
        p.setPen(QPen(self.BORDER, 1))
        p.drawPath(shape)
        wrap = int(Qt.TextFlag.TextWordWrap)
        if self.title:
            p.setFont(self._title_font)
            p.setPen(theme.TIP_INK)
            p.drawText(self._title_rect, wrap, self.title)
            body = QColor(theme.TIP_INK)
            body.setAlpha(190)
            p.setFont(self._body_font)
            p.setPen(body)
        else:
            p.setFont(self._font)
            p.setPen(theme.TIP_INK)
        p.drawText(self._text_rect, wrap, self.text)
        p.end()


class Label(QLabel):
    """A QLabel using theme fonts and colours."""

    def __init__(self, text: str = "", *, size: float = 13, color: QColor = INK, weight: QFont.Weight = QFont.Weight.Normal) -> None:
        """Create the label.

        Args:
            text (str): Text.
            size (float): Pixel size.
            color (QColor): Colour.
            weight (QFont.Weight): Weight.

        Returns:
            None

        """
        super().__init__(text)
        self.setFont(font(size, weight))
        self._color = color
        self.set_color(color)
        theme.changes.changed.connect(self._restyle)

    def set_color(self, color: QColor) -> None:
        """Change the text colour.

        Args:
            color (QColor): New colour; a theme token keeps following the theme.

        Returns:
            None

        """
        self._color = color
        self._restyle()

    def _restyle(self) -> None:
        """Write the colour into the style sheet again (after a theme switch recoloured the token).

        Returns:
            None

        """
        self.setStyleSheet(f"color: {self._color.name(QColor.NameFormat.HexArgb)}; background: transparent;")


class Panel(QWidget):
    """A rounded group of rows separated by hairlines (like macOS/shadcn grouped settings)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        """Create an empty panel.

        Args:
            parent (QWidget | None): Parent widget.

        Returns:
            None

        """
        super().__init__(parent)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, on=False)

    def add(self, widget: QWidget) -> QWidget:
        """Append a row widget.

        Args:
            widget (QWidget): Row to add.

        Returns:
            QWidget: The same widget.

        """
        self._layout.addWidget(widget)
        return widget

    def add_row(self, label: str, hint: str, control: QWidget | None) -> "SettingRow":
        """Append a setting row with a label, a hint and a control on the right.

        Args:
            label (str): Setting name.
            hint (str): One-line explanation.
            control (QWidget | None): Control widget.

        Returns:
            SettingRow: The new row.

        """
        row = SettingRow(label, hint, control)
        self._layout.addWidget(row)
        return row

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # noqa: N802
        """Paint the panel background and the separators between visible rows.

        Args:
            _event (QPaintEvent | None): Paint event.

        Returns:
            None

        """
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        theme.panel(p, QRectF(self.rect()))
        rows = [self._layout.itemAt(i).widget() for i in range(self._layout.count())]
        visible = [w for w in rows if w is not None and w.isVisible()]
        for w in visible[1:]:
            hline(p, 16, self.width(), w.y())
        p.end()


class SettingRow(QWidget):
    """A row with a label and a hint on the left and a control on the right."""

    def __init__(self, label: str, hint: str, control: QWidget | None) -> None:
        """Create the row.

        Args:
            label (str): Setting name.
            hint (str): One-line explanation.
            control (QWidget | None): Control widget.

        Returns:
            None

        """
        super().__init__()
        self.setMinimumHeight(56)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 9, 16, 9)
        lay.setSpacing(16)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        self.label = Label(label, size=13, weight=QFont.Weight.Medium)
        self.hint = Label(hint, size=12, color=INK3)
        self.hint.setWordWrap(True)
        self.hint.setVisible(bool(hint))
        texts.addWidget(self.label)
        texts.addWidget(self.hint)
        lay.addLayout(texts, 1)
        if control is not None:
            lay.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
        self.control = control


class Toggle(QAbstractButton):
    """An animated on/off switch."""

    def __init__(self, *, checked: bool = False) -> None:
        """Create the switch.

        Args:
            checked (bool): Initial state.

        Returns:
            None

        """
        super().__init__()
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(34, 20)
        self._pos = 1.0 if checked else 0.0
        self._anim = QVariantAnimation(self, duration=140, easingCurve=QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._set_pos)
        self.toggled.connect(self._animate)

    def _set_pos(self, value: object) -> None:
        """Move the knob (animation callback).

        Args:
            value (object): Knob position from 0 (off) to 1 (on).

        Returns:
            None

        """
        self._pos = float(value)  # type: ignore[arg-type]
        self.update()

    def _animate(self, checked: bool) -> None:  # noqa: FBT001
        """Animate the knob to the new state.

        Args:
            checked (bool): New state.

        Returns:
            None

        """
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def set_checked_quietly(self, checked: bool) -> None:  # noqa: FBT001
        """Set the state without emitting `toggled`.

        Args:
            checked (bool): New state.

        Returns:
            None

        """
        self._anim.stop()  # a click's animation would otherwise carry the knob to the old target
        self.blockSignals(True)  # noqa: FBT003
        self.setChecked(checked)
        self.blockSignals(False)  # noqa: FBT003
        self._pos = 1.0 if checked else 0.0
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802
        """Return the switch size.

        Returns:
            QSize: 34x20.

        """
        return QSize(34, 20)

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # noqa: N802
        """Paint the track and knob.

        Args:
            _event (QPaintEvent | None): Paint event.

        Returns:
            None

        """
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(0.5, 1.5, 33, 17)
        off = QColor(theme.TOGGLE_OFF)
        on = QColor(theme.ACCENT)
        track = QColor(
            round(off.red() + (on.red() - off.red()) * self._pos),
            round(off.green() + (on.green() - off.green()) * self._pos),
            round(off.blue() + (on.blue() - off.blue()) * self._pos),
            round(off.alpha() + (on.alpha() - off.alpha()) * self._pos),
        )
        if not self.isEnabled():
            track.setAlpha(track.alpha() // 2)
        rrect(p, r, 8.5, track, HAIR if self._pos < 0.5 else None)  # noqa: PLR2004
        knob_x = 2 + self._pos * 16  # same 2 px gap at both ends of the 33 px track
        p.setPen(Qt.PenStyle.NoPen)
        if theme.LIFT.alpha():
            p.setBrush(theme.LIFT)
            p.drawEllipse(QRectF(knob_x + 0.5, 4.0, 13, 13))
        p.setBrush(theme.KNOB_ON if self._pos > 0.5 else theme.KNOB_OFF)  # noqa: PLR2004
        p.drawEllipse(QRectF(knob_x + 0.5, 3.5, 13, 13))
        p.end()


class Segmented(QWidget):
    """A segmented control (one option selected), e.g. Exact / Charm / Round."""

    changed = pyqtSignal(str)

    def __init__(self, options: Sequence[tuple[str, str]], value: str) -> None:
        """Create the control.

        Args:
            options (Sequence[tuple[str, str]]): (value, label) pairs.
            value (str): Selected value.

        Returns:
            None

        """
        super().__init__()
        self._options = list(options)
        self._value = value
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(30)
        f = font(12.5, QFont.Weight.Medium)
        self.setFont(f)
        widths = [self.fontMetrics().horizontalAdvance(label) + 26 for _, label in self._options]
        self._widths = widths
        self.setFixedWidth(sum(widths) + 6)

    def value(self) -> str:
        """Return the selected value.

        Returns:
            str: Selected value.

        """
        return self._value

    def set_value(self, value: str) -> None:
        """Select a value without emitting `changed`.

        Args:
            value (str): Value to select.

        Returns:
            None

        """
        self._value = value
        self.update()

    def mousePressEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        """Select the clicked option.

        Args:
            event (QMouseEvent | None): Mouse event.

        Returns:
            None

        """
        if event is None:
            return
        x = 3.0
        for (value, _label), w in zip(self._options, self._widths, strict=True):
            if x <= event.position().x() < x + w:
                if value != self._value:
                    self._value = value
                    self.update()
                    self.changed.emit(value)
                return
            x += w

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # noqa: N802
        """Paint the track and options.

        Args:
            _event (QPaintEvent | None): Paint event.

        Returns:
            None

        """
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rrect(p, QRectF(self.rect()), 8, theme.SEG_TRACK, HAIR2)
        x = 3.0
        f = font(12.5, QFont.Weight.Medium)
        for (value, label), w in zip(self._options, self._widths, strict=True):
            selected = value == self._value
            if selected:
                if theme.LIFT.alpha():
                    rrect(p, QRectF(x, 4, w, 24), 6, theme.LIFT)
                g = QLinearGradient(0, 3, 0, 27)
                g.setColorAt(0, theme.SEG_TOP)
                g.setColorAt(1, theme.SEG_BOTTOM)
                rrect(p, QRectF(x, 3, w, 24), 6, QBrush(g), HAIR2)
            theme.text(p, x + w / 2, 19.5, label, f, theme.ACCENT_TEXT if selected else INK2, "c")
            x += w
        p.end()


class _WheelGuard(QObject):
    """Event filter that stops the mouse wheel from changing a field unless it has keyboard focus."""

    def eventFilter(self, obj: QObject | None, event: QEvent | None) -> bool:  # noqa: N802
        """Swallow wheel events for an unfocused field and pass them on to its parent.

        Args:
            obj (QObject | None): The guarded field.
            event (QEvent | None): The event.

        Returns:
            bool: True when the field must not see the event.

        """
        if event is not None and event.type() == QEvent.Type.Wheel and isinstance(obj, QWidget) and not obj.hasFocus():
            # Returning True keeps the field from handling it; ignore() lets Qt hand it to the parent, so
            # the page scrolls instead of the value changing under the cursor.
            event.ignore()
            return True
        return False


def guard_wheel(widget: QWidget) -> QWidget:
    """Make a number box or dropdown ignore the mouse wheel until it is clicked or tabbed into.

    Scrolling a page over a field then scrolls the page instead of changing the setting.

    Args:
        widget (QWidget): Field to guard (QSpinBox, QDoubleSpinBox, QComboBox, ...).

    Returns:
        QWidget: The same widget, for chaining.

    """
    widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus)  # WheelFocus would let the wheel itself focus it
    widget.installEventFilter(_WheelGuard(widget))
    return widget


def spin_box(value: int, minimum: int, maximum: int, suffix: str = "", *, special: str = "") -> QSpinBox:
    """Create a right-aligned integer field without arrows.

    Args:
        value (int): Initial value.
        minimum (int): Smallest value.
        maximum (int): Largest value.
        suffix (str): Unit shown after the number, e.g. " %".
        special (str): Text shown at the minimum value (e.g. "Off").

    Returns:
        QSpinBox: The field.

    """
    box = QSpinBox()
    box.setRange(minimum, maximum)
    box.setValue(value)
    box.setSuffix(suffix)
    if special:
        box.setSpecialValueText(special)
    box.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
    box.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    box.setFont(font(13, tnum=True))
    box.setFixedWidth(92)
    box.setKeyboardTracking(False)
    guard_wheel(box)
    return box


class CurrencyCombo(QComboBox):
    """A dropdown of currencies with their icons."""

    def __init__(self, store: IconStore, currency_ids: Sequence[str], selected: str | None = None) -> None:
        """Create the dropdown.

        Args:
            store (IconStore): Icon store.
            currency_ids (Sequence[str]): Currencies to list.
            selected (str | None): Currency to select.

        Returns:
            None

        """
        super().__init__()
        self._store = store
        self.setFont(font(13))
        self.setIconSize(QSize(18, 18))
        self.setMinimumWidth(200)
        self.set_currencies(currency_ids, selected)
        store.icon_ready.connect(self._refresh_icon)
        guard_wheel(self)

    def set_currencies(self, currency_ids: Sequence[str], selected: str | None = None) -> None:
        """Replace the listed currencies.

        Args:
            currency_ids (Sequence[str]): Currencies to list.
            selected (str | None): Currency to select.

        Returns:
            None

        """
        self.blockSignals(True)  # noqa: FBT003
        self.clear()
        for cur in currency_ids:
            self.addItem(self._store.icon(cur), keyboard.currency_name(cur), cur)
        if selected is not None:
            idx = self.findData(selected)
            if idx >= 0:
                self.setCurrentIndex(idx)
        self.blockSignals(False)  # noqa: FBT003

    def current_currency(self) -> str | None:
        """Return the selected currency id.

        Returns:
            str | None: Selected id, or None if empty.

        """
        data = self.currentData()
        return str(data) if data is not None else None

    def _refresh_icon(self, currency_id: str) -> None:
        """Set an icon that finished loading.

        Args:
            currency_id (str): Currency id.

        Returns:
            None

        """
        idx = self.findData(currency_id)
        if idx >= 0:
            self.setItemIcon(idx, self._store.icon(currency_id))

    def paintEvent(self, event: QPaintEvent | None) -> None:  # noqa: N802
        """Paint the normal combo box plus a chevron.

        Args:
            event (QPaintEvent | None): Paint event.

        Returns:
            None

        """
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        draw_chevron(p, self.width() - 14, self.height() / 2)
        p.end()


class ChevronCombo(QComboBox):
    """A plain dropdown with a painted chevron."""

    def __init__(self, parent: QWidget | None = None) -> None:
        """Create the dropdown.

        Args:
            parent (QWidget | None): Parent widget.

        Returns:
            None

        """
        super().__init__(parent)
        guard_wheel(self)

    def paintEvent(self, event: QPaintEvent | None) -> None:  # noqa: N802
        """Paint the normal combo box plus a chevron.

        Args:
            event (QPaintEvent | None): Paint event.

        Returns:
            None

        """
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        draw_chevron(p, self.width() - 14, self.height() / 2)
        p.end()


def draw_chevron(p: QPainter, cx: float, cy: float, color: QColor = INK3, s: float = 3.5) -> None:
    """Draw a small downward chevron.

    Args:
        p (QPainter): Painter.
        cx (float): Centre x.
        cy (float): Centre y.
        color (QColor): Colour.
        s (float): Half width.

    Returns:
        None

    """
    p.setPen(QPen(color, 1.3, cap=Qt.PenCapStyle.RoundCap, join=Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPolyline([QPointF(cx - s, cy - s / 2), QPointF(cx, cy + s / 2), QPointF(cx + s, cy - s / 2)])


def button(label: str, *, primary: bool = False, on_click: Callable[[], None] | None = None) -> QPushButton:
    """Create a themed push button.

    Args:
        label (str): Button text.
        primary (bool): Use the white primary style.
        on_click (Callable[[], None] | None): Click handler.

    Returns:
        QPushButton: The button.

    """
    b = QPushButton(label)
    b.setFont(font(12.5, QFont.Weight.Medium))
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setProperty("primary", "true" if primary else "false")
    b.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
    if on_click is not None:
        b.clicked.connect(lambda _checked=False: on_click())
    return b


# Qt key -> pynput key name for keys a hotkey can use.
_QT_KEY_NAMES: dict[int, str] = {
    **{getattr(Qt.Key, f"Key_F{i}").value: f"f{i}" for i in range(1, 21)},
    Qt.Key.Key_Insert.value: "insert",
    Qt.Key.Key_Delete.value: "delete",
    Qt.Key.Key_Home.value: "home",
    Qt.Key.Key_End.value: "end",
    Qt.Key.Key_PageUp.value: "page_up",
    Qt.Key.Key_PageDown.value: "page_down",
    Qt.Key.Key_Pause.value: "pause",
    Qt.Key.Key_ScrollLock.value: "scroll_lock",
}


def qt_key_to_setting(event: QKeyEvent) -> str | None:
    """Convert a Qt key press to a hotkey setting string.

    Args:
        event (QKeyEvent): Key press.

    Returns:
        str | None: Setting string (e.g. "f3", "x") or None if the key can't be used.

    """
    name = _QT_KEY_NAMES.get(event.key())
    if name is not None:
        return name
    text = event.text()
    if len(text) == 1 and text.isprintable() and not text.isspace():
        return text.lower()
    return None


class HotkeyField(QPushButton):
    """A button that shows a hotkey and records a new one when clicked."""

    captured = pyqtSignal(str)

    def __init__(self, key_str: str) -> None:
        """Create the field.

        Args:
            key_str (str): Current hotkey setting.

        Returns:
            None

        """
        super().__init__()
        self._key = key_str
        self._listening = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedWidth(130)
        self.setFont(font(12.5, QFont.Weight.Medium))
        self.clicked.connect(self._start)
        self.setToolTip(tr("Click, then press the new key. Esc cancels."))
        self._refresh()

    def set_key(self, key_str: str) -> None:
        """Show a hotkey.

        Args:
            key_str (str): Hotkey setting.

        Returns:
            None

        """
        self._key = key_str
        self._listening = False
        self._refresh()

    def _refresh(self) -> None:
        """Update the label.

        Returns:
            None

        """
        self.setText(tr("Press a key…") if self._listening else key_label(self._key) or tr("Not set"))

    def _start(self) -> None:
        """Start listening for the next key press.

        Returns:
            None

        """
        self._listening = True
        self._refresh()
        self.setFocus()
        self.grabKeyboard()

    def _finish(self) -> None:
        """Stop listening.

        Returns:
            None

        """
        self._listening = False
        self.releaseKeyboard()
        self._refresh()

    def keyPressEvent(self, event: QKeyEvent | None) -> None:  # noqa: N802
        """Record the pressed key while listening.

        Args:
            event (QKeyEvent | None): Key press.

        Returns:
            None

        """
        if event is None or not self._listening:
            super().keyPressEvent(event)
            return
        if event.key() == Qt.Key.Key_Escape:
            self._finish()
            return
        setting = qt_key_to_setting(event)
        if setting is None:
            return
        try:
            keyboard.keyorkeycode_from_str(setting)
        except ValueError:
            return
        self._key = setting
        self._finish()
        self.captured.emit(setting)

    def focusOutEvent(self, event: object) -> None:  # noqa: N802
        """Cancel listening when focus leaves.

        Args:
            event (object): Focus event.

        Returns:
            None

        """
        if self._listening:
            self._finish()
        super().focusOutEvent(event)  # type: ignore[arg-type]


def merchant_currency_ids() -> list[str]:
    """Return all currencies the merchant price dialog offers, in dropdown order.

    Returns:
        list[str]: Currency ids.

    """
    return list(constants.MERCHANT_CURRENCIES)


def controls(*widgets: QWidget) -> QWidget:
    """Put several controls side by side, e.g. an amount and its currency, for one setting row.

    Args:
        *widgets (QWidget): Controls, left to right.

    Returns:
        QWidget: A row holding them, without margins and 8 px apart.

    """
    box = QWidget()
    lay = QHBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(8)
    for widget in widgets:
        lay.addWidget(widget)
    return box


def indent[W: QWidget](row: W) -> W:
    """Indent a setting row under the switch above it, as one of that switch's options.

    Args:
        row (W): The row (a SettingRow).

    Returns:
        W: The same row.

    """
    lay = row.layout()
    if lay is not None:
        lay.setContentsMargins(36, 9, 16, 9)
    return row
