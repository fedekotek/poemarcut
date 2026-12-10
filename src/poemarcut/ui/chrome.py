"""The window's chrome: the title bar, the sidebar with its page list and hotkeys card, the app mark and icon."""

import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from PyQt6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetricsF,
    QIcon,
    QImage,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PyQt6.QtWidgets import QWidget

from poemarcut.i18n import N_, tr
from poemarcut.ui import theme
from poemarcut.ui.controller import Controller
from poemarcut.ui.pages import Page
from poemarcut.ui.theme import AMBER, HAIR, INK, INK2, INK3, LIVE, WIN, font, hline
from poemarcut.ui.widgets import Toggle

TITLE_H = 44
SIDEBAR_W = 196


@dataclass(frozen=True)
class PageSpec:
    """One page of the window: its id, its sidebar label and group, and how to make it."""

    id: str  # names the page for MainWindow.open_page and picks its sidebar icon
    label: str  # English, marked with N_; the sidebar shows tr(label)
    section: str  # "main", "settings" (under the "Settings" heading) or "help" (set apart at the end)
    factory: Callable[[Controller], Page]


SECTION_LABELS = {"settings": N_("Settings")}  # sidebar groups with a heading; the others are set apart by a small gap


def grain_tile() -> QPixmap:
    """Return a tile of film grain for the window background.

    Returns:
        QPixmap: 128x128 noise tile.

    """
    rnd = random.Random(7)  # noqa: S311 - texture, not security
    img = QImage(128, 128, QImage.Format.Format_ARGB32)
    for y in range(128):
        for x in range(128):
            v = rnd.randint(0, 255)
            img.setPixelColor(x, y, QColor(v, v, v, 255))
    return QPixmap.fromImage(img)


_ICON: QIcon | None = None


def _bundled_icon() -> QIcon | None:
    """Return the bundled icon.ico (cached), or None when it's missing.

    Returns:
        QIcon | None: The icon.

    """
    global _ICON  # noqa: PLW0603 - loaded once, on first use
    if _ICON is None:
        ico = theme.assets_dir() / "icon.ico"
        if ico.exists():
            _ICON = QIcon(str(ico))
    return _ICON


def _draw_ladder(p: QPainter, x: float, y: float, s: float) -> None:
    """Draw the mark by hand (used only if icon.ico is missing): three falling bars on a tile.

    Args:
        p (QPainter): Painter.
        x (float): Left.
        y (float): Top.
        s (float): Size.

    Returns:
        None

    """
    g = QLinearGradient(0, y, 0, y + s)
    g.setColorAt(0, theme.MARK_TOP)
    g.setColorAt(1, theme.MARK_BOTTOM)
    theme.rrect(p, QRectF(x, y, s, s), s * 0.28, QBrush(g))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(theme.MARK_INK)
    for i in range(3):
        bw = s * 0.16
        bh = s * (0.52 - i * 0.14)
        bx = x + s * 0.24 + i * (bw + s * 0.06)
        p.drawRoundedRect(QRectF(bx, y + s * 0.76 - bh, bw, bh), 1, 1)


def draw_mark(p: QPainter, x: float, y: float, s: float = 18) -> None:
    """Draw the app mark (the same picture as the app icon: three falling price bars, the last one gold).

    Args:
        p (QPainter): Painter.
        x (float): Left.
        y (float): Top.
        s (float): Size.

    Returns:
        None

    """
    icon = _bundled_icon()
    if icon is None:
        _draw_ladder(p, x, y, s)
        return
    device = p.device()
    dpr = device.devicePixelRatioF() if device is not None else 1.0
    scale = abs(p.transform().m11()) or 1.0  # the Guide paints its scene scaled up
    side = max(1, round(s * scale))
    pm = icon.pixmap(QSize(side, side), dpr)
    p.save()
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.drawPixmap(QRectF(x, y, s, s), pm, QRectF(pm.rect()))
    p.restore()


def app_icon() -> QIcon:
    """Return the app icon (the bundled .ico, or the drawn mark).

    Returns:
        QIcon: Icon.

    """
    icon = _bundled_icon()
    if icon is not None:
        return icon
    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    _draw_ladder(p, 4, 4, 56)
    p.end()
    return QIcon(pm)


def draw_nav_icon(p: QPainter, kind: str, x: float, y: float, c: QColor) -> None:  # noqa: C901, PLR0912
    """Draw a small line icon for a sidebar item.

    Args:
        p (QPainter): Painter.
        kind (str): Page id.
        x (float): Left.
        y (float): Top.
        c (QColor): Colour.

    Returns:
        None

    """
    p.setPen(QPen(c, 1.3, cap=Qt.PenCapStyle.RoundCap, join=Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)
    if kind == "pricing":
        for i, k in enumerate((4, 10, 6)):
            yy = y + 3 + i * 5
            p.drawLine(QPointF(x, yy), QPointF(x + 14, yy))
            p.setBrush(WIN)
            p.drawEllipse(QPointF(x + k, yy), 1.8, 1.8)
            p.setBrush(Qt.BrushStyle.NoBrush)
    elif kind == "currencies":
        for i in range(3):
            p.drawEllipse(QRectF(x + 1, y + 9 - i * 4, 12, 5))
    elif kind == "hotkeys":
        p.drawRoundedRect(QRectF(x, y + 2, 14, 10), 2, 2)
        for i in range(3):
            p.drawPoint(QPointF(x + 4 + i * 3, y + 5.5))
        p.drawLine(QPointF(x + 4, y + 9), QPointF(x + 10, y + 9))
    elif kind == "overview":
        for dx in (0, 8):
            for dy in (0, 8):
                p.drawRoundedRect(QRectF(x + dx, y + dy, 6, 6), 1.5, 1.5)
    elif kind == "general":  # three sliders
        for row, knob in ((2.5, 9.5), (7, 4.5), (11.5, 8)):
            p.drawLine(QPointF(x, y + row), QPointF(x + 14, y + row))
            p.setBrush(QBrush(c))
            p.drawEllipse(QPointF(x + knob, y + row), 2, 2)
            p.setBrush(Qt.BrushStyle.NoBrush)
    elif kind == "history":
        p.drawEllipse(QPointF(x + 7, y + 7), 6.5, 6.5)
        p.drawLine(QPointF(x + 7, y + 3.5), QPointF(x + 7, y + 7))
        p.drawLine(QPointF(x + 7, y + 7), QPointF(x + 9.5, y + 8.8))
    elif kind == "guide":  # an open book
        p.drawPolyline([QPointF(x + 7, y + 4), QPointF(x + 1, y + 2.5), QPointF(x + 1, y + 11.5), QPointF(x + 7, y + 13)])
        p.drawPolyline([QPointF(x + 7, y + 4), QPointF(x + 13, y + 2.5), QPointF(x + 13, y + 11.5), QPointF(x + 7, y + 13)])
        p.drawLine(QPointF(x + 7, y + 4), QPointF(x + 7, y + 13))
    elif kind == "appearance":  # a half-filled circle: dark and light
        p.drawEllipse(QPointF(x + 7, y + 7), 6.5, 6.5)
        half = QPainterPath()
        half.moveTo(x + 7, y + 0.5)
        half.arcTo(QRectF(x + 0.5, y + 0.5, 13, 13), 90, 180)
        half.closeSubpath()
        p.fillPath(half, c)
    elif kind == "about":
        p.drawEllipse(QPointF(x + 7, y + 7), 6.5, 6.5)
        p.drawLine(QPointF(x + 7, y + 6.2), QPointF(x + 7, y + 10))
        p.drawPoint(QPointF(x + 7, y + 3.8))


class TitleBar(QWidget):
    """The top strip: app name on the left, minimize and close on the right; drag to move."""

    minimize_clicked = pyqtSignal()
    close_clicked = pyqtSignal()

    def __init__(self) -> None:
        """Create the title bar.

        Returns:
            None

        """
        super().__init__()
        self.setFixedHeight(TITLE_H)
        self.setMouseTracking(True)
        self._hover: str | None = None

    def _button_at(self, pos: QPointF) -> str | None:
        """Return which window button is under a point.

        Args:
            pos (QPointF): Point in widget coordinates.

        Returns:
            str | None: "min", "close" or None.

        """
        if pos.y() > TITLE_H - 4:
            return None
        if self.width() - 40 <= pos.x() <= self.width() - 4:
            return "close"
        if self.width() - 74 <= pos.x() < self.width() - 40:
            return "min"
        return None

    def mouseMoveEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        """Track the hovered button.

        Args:
            event (QMouseEvent | None): Mouse event.

        Returns:
            None

        """
        if event is None:
            return
        hover = self._button_at(event.position())
        if hover != self._hover:
            self._hover = hover
            self.update()

    def leaveEvent(self, _event: QEvent | None) -> None:  # noqa: N802
        """Clear the hover state.

        Args:
            _event (QEvent | None): Leave event.

        Returns:
            None

        """
        self._hover = None
        self.update()

    def mousePressEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        """Click a button, or start moving the window.

        Args:
            event (QMouseEvent | None): Mouse event.

        Returns:
            None

        """
        if event is None or event.button() != Qt.MouseButton.LeftButton:
            return
        button = self._button_at(event.position())
        if button == "close":
            self.close_clicked.emit()
        elif button == "min":
            self.minimize_clicked.emit()
        else:
            handle = self.window().windowHandle()
            if handle is not None:
                handle.startSystemMove()

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # noqa: N802
        """Paint the title bar.

        Args:
            _event (QPaintEvent | None): Paint event.

        Returns:
            None

        """
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        draw_mark(p, 16, 13, 18)
        theme.text(p, 43, 26.5, "PoEMarcut", font(13, QFont.Weight.DemiBold, track=-0.01), INK)
        for name, cx in (("min", w - 57), ("close", w - 22)):
            if self._hover == name:
                bg = theme.CLOSE_HOVER if name == "close" else theme.tint(16)
                theme.rrect(p, QRectF(cx - 15, 9, 30, 26), 7, bg)
            color = (theme.ON_DANGER if name == "close" else INK) if self._hover == name else INK3
            p.setPen(QPen(color, 1.2, cap=Qt.PenCapStyle.RoundCap))
            if name == "min":
                p.drawLine(QPointF(cx - 4.5, 22.5), QPointF(cx + 4.5, 22.5))
            else:
                p.drawLine(QPointF(cx - 4, 18), QPointF(cx + 4, 26))
                p.drawLine(QPointF(cx + 4, 18), QPointF(cx - 4, 26))
        hline(p, 0, w, TITLE_H - 0.5)
        p.end()


class Sidebar(QWidget):
    """Page navigation and the hotkeys on/off card."""

    page_selected = pyqtSignal(int)
    dev_mode_clicked = pyqtSignal()

    ITEM_H = 32
    ITEM_GAP = 4

    def __init__(self, controller: Controller, pages: Sequence[PageSpec]) -> None:
        """Create the sidebar.

        Args:
            controller (Controller): App state.
            pages (Sequence[PageSpec]): The pages to list, in order.

        Returns:
            None

        """
        super().__init__()
        self.c = controller
        self.specs = tuple(pages)
        self.setFixedWidth(SIDEBAR_W)
        self.setMouseTracking(True)
        self.current = 0
        self.update_ready = False
        self._hover: int | None = None
        self.toggle = Toggle(checked=controller.hotkeys_enabled)
        self.toggle.setParent(self)
        self.toggle.setToolTip(tr("Turn the hotkeys on or off"))
        self.toggle.toggled.connect(lambda on: controller.set_hotkeys(enabled=on))
        controller.hotkeys_changed.connect(self._on_hotkeys)
        controller.game_running_changed.connect(lambda _running: self.update())
        controller.settings_manager.settings_changed.connect(
            lambda field, _v: self.update() if field.startswith("keys.") or field == "logic.dev_mode" else None
        )

    def _on_hotkeys(self, enabled: bool) -> None:  # noqa: FBT001
        """Show the hotkeys state.

        Args:
            enabled (bool): Current state.

        Returns:
            None

        """
        self.toggle.set_checked_quietly(enabled)
        self.update()

    def labels(self) -> list[str]:
        """Return the page names as the sidebar shows them, in the window's language.

        Returns:
            list[str]: e.g. ["Overview", "History", ...].

        """
        return [tr(spec.label) for spec in self.specs]

    def _item_rects(self) -> list[QRectF]:
        """Return the clickable rectangle of each page item.

        Returns:
            list[QRectF]: One per page.

        """
        rects = []
        y = 14.0
        previous: str | None = None
        for spec in self.specs:
            if previous is not None and spec.section != previous:
                y += 30 if spec.section in SECTION_LABELS else 10  # room for the group's heading, or a small gap
            previous = spec.section
            rects.append(QRectF(10, y, SIDEBAR_W - 20, self.ITEM_H))
            y += self.ITEM_H + self.ITEM_GAP
        return rects

    def _card_rect(self) -> QRectF:
        """Return the hotkeys card rectangle.

        Returns:
            QRectF: Card.

        """
        return QRectF(10, self.height() - 62, SIDEBAR_W - 20, 50)

    def resizeEvent(self, event: object) -> None:  # noqa: N802
        """Keep the toggle inside the card.

        Args:
            event (object): Resize event.

        Returns:
            None

        """
        super().resizeEvent(event)  # type: ignore[arg-type]
        card = self._card_rect()
        hint = self.toggle.sizeHint()
        self.toggle.setGeometry(int(card.right() - hint.width() - 12), int(card.center().y() - hint.height() / 2), hint.width(), hint.height())

    def set_update_ready(self) -> None:
        """Put a dot next to About: a newer version is out.

        Returns:
            None

        """
        self.update_ready = True
        self.update()

    def set_current(self, index: int) -> None:
        """Highlight a page.

        Args:
            index (int): Page index.

        Returns:
            None

        """
        self.current = index
        self.update()

    def _index_at(self, pos: QPointF) -> int | None:
        """Return the page item under a point.

        Args:
            pos (QPointF): Point.

        Returns:
            int | None: Page index, or None.

        """
        return next((i for i, r in enumerate(self._item_rects()) if r.contains(pos)), None)

    def mouseMoveEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        """Track the hovered item.

        Args:
            event (QMouseEvent | None): Mouse event.

        Returns:
            None

        """
        if event is None:
            return
        hover = self._index_at(event.position())
        if hover != self._hover:
            self._hover = hover
            self.setCursor(Qt.CursorShape.PointingHandCursor if hover is not None else Qt.CursorShape.ArrowCursor)
            self.update()

    def leaveEvent(self, _event: QEvent | None) -> None:  # noqa: N802
        """Clear the hover state.

        Args:
            _event (QEvent | None): Leave event.

        Returns:
            None

        """
        self._hover = None
        self.update()

    def mousePressEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        """Select the clicked page.

        Args:
            event (QMouseEvent | None): Mouse event.

        Returns:
            None

        """
        if event is None:
            return
        index = self._index_at(event.position())
        if index is not None:
            self.page_selected.emit(index)
        elif self.dev_mode_on() and self._card_rect().contains(event.position()) and not self.toggle.geometry().contains(event.position().toPoint()):
            self.dev_mode_clicked.emit()

    def dev_mode_on(self) -> bool:
        """Whether developer mode's one-key reprice is live (on, with the hotkeys on).

        Returns:
            bool: True while the card shows the developer mode warning.

        """
        return self.c.hotkeys_enabled and bool(self.c.settings_manager.settings.logic.dev_mode)

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # noqa: N802
        """Paint the sidebar.

        Args:
            _event (QPaintEvent | None): Paint event.

        Returns:
            None

        """
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rects = self._item_rects()
        previous: str | None = None
        for spec, r in zip(self.specs, rects, strict=True):
            if spec.section != previous and spec.section in SECTION_LABELS:
                theme.text(p, 22, r.top() - 11, tr(SECTION_LABELS[spec.section]), font(11.5, QFont.Weight.Medium), INK3)
            previous = spec.section
        for i, (spec, r, label) in enumerate(zip(self.specs, rects, self.labels(), strict=True)):
            active = i == self.current
            if active:
                theme.rrect(p, r, 8, theme.tint(14), HAIR)
            elif i == self._hover:
                theme.rrect(p, r, 8, theme.tint(7))
            draw_nav_icon(p, spec.id, r.left() + 11, r.top() + 9, theme.ACCENT_TEXT if active else INK3)
            weight = QFont.Weight.Medium if active else QFont.Weight.Normal
            lw = theme.text(p, r.left() + 34, r.top() + 21, label, font(13, weight), INK if active else INK2)
            if spec.id == "about" and self.update_ready:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(LIVE)
                p.drawEllipse(QPointF(r.left() + 34 + lw + 8, r.top() + 16), 3, 3)

        card = self._card_rect()
        theme.rrect(p, card, 10, theme.tint(8), HAIR)
        dev = self.dev_mode_on()
        accent, glow = self.status_dot()
        dot = QPointF(card.left() + 16, card.top() + 18)
        if glow:
            halo = QRadialGradient(dot, 7)
            halo.setColorAt(0, theme.with_alpha(accent, 110))
            halo.setColorAt(1, theme.with_alpha(accent, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(halo))
            p.drawEllipse(dot, 7, 7)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(accent)
        p.drawEllipse(dot, 3, 3)
        title, sub = self.status_text()
        left = card.left() + 27
        room = max(0.0, self.toggle.geometry().left() - 8 - left)  # the text stops before the toggle
        f_title = font(12.5, QFont.Weight.Medium)
        f_sub = font(11.5, QFont.Weight.Medium if dev else QFont.Weight.Normal)
        title = QFontMetricsF(f_title).elidedText(title, Qt.TextElideMode.ElideRight, room)
        sub = QFontMetricsF(f_sub).elidedText(sub, Qt.TextElideMode.ElideRight, room)
        theme.text(p, left, card.top() + 22, title, f_title, INK)
        theme.text(p, left, card.top() + 38, sub, f_sub, AMBER if dev else INK3)
        p.end()

    def status_text(self) -> tuple[str, str]:
        """Return the hotkey card's two lines.

        Returns:
            tuple[str, str]: Title and sub line, e.g. ("Hotkeys on", "F6 to pause").

        """
        if self.dev_mode_on():
            return tr("Hotkeys on"), tr("Dev mode on")
        if self.c.hotkeys_enabled:
            if not self.c.game_running:
                return tr("Waiting for PoE2"), tr("Hotkeys on")
            stop = self.c.key("stop_key")
            return tr("Hotkeys on"), tr("{key} to pause", key=stop) if stop else tr("Switch to pause")
        return tr("Hotkeys paused"), tr("Switch on to use")

    def status_dot(self) -> tuple[QColor, bool]:
        """Return the hotkey card's dot colour and whether it glows.

        Returns:
            tuple[QColor, bool]: Amber while developer mode is live (one key breaks GGG's one-action
            rule), green while the hotkeys are on and the game runs, grey while waiting for the game
            (lighter) or paused.

        """
        if self.dev_mode_on():
            return AMBER, True
        if not self.c.hotkeys_enabled:
            return INK3, False
        if not self.c.game_running:
            return INK2, False
        return LIVE, True


__all__ = [
    "SECTION_LABELS",
    "SIDEBAR_W",
    "TITLE_H",
    "PageSpec",
    "Sidebar",
    "TitleBar",
    "app_icon",
    "draw_mark",
    "draw_nav_icon",
    "grain_tile",
]
