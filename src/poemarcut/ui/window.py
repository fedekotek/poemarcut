"""The main window: a frameless, rounded window with a sidebar, the pages, a tray icon and the pop-up."""

import logging
import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from PyQt6.QtCore import (
    QEvent,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QBrush,
    QCloseEvent,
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
from PyQt6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QMenu,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from poemarcut import focus, settings, sound
from poemarcut.keyboard import HotkeyEvent
from poemarcut.ui import theme
from poemarcut.ui.about_page import AboutPage
from poemarcut.ui.appearance_page import AppearancePage
from poemarcut.ui.controller import Controller
from poemarcut.ui.guide_page import GuidePage
from poemarcut.ui.history_page import HistoryPage
from poemarcut.ui.pages import (
    CurrenciesPage,
    HotkeysPage,
    OverviewPage,
    Page,
    PricingPage,
    WindowPage,
)
from poemarcut.ui.snackbar import Snackbar
from poemarcut.ui.theme import AMBER, HAIR, INK, INK2, INK3, LIVE, WIN, font, hline
from poemarcut.ui.toast import SessionSummary, Toast
from poemarcut.ui.widgets import Toggle

logger = logging.getLogger(__name__)

SHADOW = 16  # transparent margin around the window for its shadow (and edge resizing)
CORNER = 12
TITLE_H = 44
SIDEBAR_W = 196
# Hotkey events whose pop-up the "show pop-up" setting may turn off; warnings and errors always show.
TOAST_OPTIONAL_KINDS = frozenset({"copied", "repriced"})
RESIZE_BAND = 8
MIN_SIZE = QSize(780, 560)


@dataclass(frozen=True)
class PageSpec:
    """One page of the window: its id, its sidebar label and group, and how to make it."""

    id: str  # names the page for MainWindow.open_page and picks its sidebar icon
    label: str
    section: str  # "main", "settings" (under the "Settings" heading) or "help" (set apart at the end)
    factory: Callable[[Controller], Page]


# The window's pages in sidebar order: the one place that order lives.
PAGES: tuple[PageSpec, ...] = (
    PageSpec("overview", "Overview", "main", OverviewPage),
    PageSpec("history", "History", "main", HistoryPage),
    PageSpec("pricing", "Pricing", "settings", PricingPage),
    PageSpec("currencies", "Currencies", "settings", CurrenciesPage),
    PageSpec("hotkeys", "Hotkeys", "settings", HotkeysPage),
    PageSpec("general", "General", "settings", WindowPage),
    PageSpec("appearance", "Appearance", "settings", AppearancePage),
    PageSpec("guide", "Guide", "help", GuidePage),
    PageSpec("about", "About", "help", AboutPage),
)
SECTION_LABELS = {"settings": "Settings"}  # sidebar groups with a heading; the others are set apart by a small gap


def _grain() -> QPixmap:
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


def draw_mark(p: QPainter, x: float, y: float, s: float = 18) -> None:
    """Draw the app mark: three descending steps (the price ladder) on a light tile (a dark one in light mode).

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


def app_icon() -> QIcon:
    """Return the app icon (the bundled .ico, or the drawn mark).

    Returns:
        QIcon: Icon.

    """
    ico = theme.assets_dir() / "icon.ico"
    if ico.exists():
        return QIcon(str(ico))
    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    draw_mark(p, 4, 4, 56)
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
        self.toggle.setToolTip("Turn the hotkeys on or off")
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
                theme.text(p, 22, r.top() - 11, SECTION_LABELS[spec.section], font(11.5, QFont.Weight.Medium), INK3)
            previous = spec.section
        for i, (spec, r) in enumerate(zip(self.specs, rects, strict=True)):
            active = i == self.current
            if active:
                theme.rrect(p, r, 8, theme.tint(14), HAIR)
            elif i == self._hover:
                theme.rrect(p, r, 8, theme.tint(7))
            draw_nav_icon(p, spec.id, r.left() + 11, r.top() + 9, theme.ACCENT_TEXT if active else INK3)
            weight = QFont.Weight.Medium if active else QFont.Weight.Normal
            lw = theme.text(p, r.left() + 34, r.top() + 21, spec.label, font(13, weight), INK if active else INK2)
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
            return "Hotkeys on", "Dev mode on"
        if self.c.hotkeys_enabled:
            if not self.c.game_running:
                return "Waiting for PoE2", "Hotkeys on"
            stop = self.c.key("stop_key")
            return "Hotkeys on", f"{stop} to pause" if stop else "Switch off to pause"
        return "Hotkeys paused", "Switch on to use"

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


class MainWindow(QWidget):
    """The app window."""

    SUMMARY_MS = 3000  # how long the session summary shows before the app quits (tests set 0)

    def __init__(self, controller: Controller) -> None:  # noqa: PLR0915
        """Create the window and its pages.

        Args:
            controller (Controller): App state.

        Returns:
            None

        """
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.c = controller
        self.sm = controller.settings_manager
        self.setWindowTitle("PoEMarcut")
        self.setWindowIcon(app_icon())
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.setMinimumSize(MIN_SIZE + QSize(2 * SHADOW, 2 * SHADOW))
        self._grain = _grain()
        self._quitting = False
        self._quit_done = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(SHADOW, SHADOW, SHADOW, SHADOW)
        outer.setSpacing(0)
        self.title_bar = TitleBar()
        outer.addWidget(self.title_bar)
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self.sidebar = Sidebar(controller, PAGES)
        body.addWidget(self.sidebar)
        self.stack = QStackedWidget()
        self.pages: list[Page] = [spec.factory(controller) for spec in PAGES]  # in sidebar order
        for page in self.pages:
            self.stack.addWidget(page)
        self.overview = self._page("overview", OverviewPage)
        self.history = self._page("history", HistoryPage)
        self.pricing = self._page("pricing", PricingPage)
        self.currencies = self._page("currencies", CurrenciesPage)
        self.hotkeys = self._page("hotkeys", HotkeysPage)
        self.window_page = self._page("general", WindowPage)
        self.appearance = self._page("appearance", AppearancePage)
        self.guide = self._page("guide", GuidePage)
        self.about = self._page("about", AboutPage)
        self.snackbar = Snackbar(self.stack)
        body.addWidget(self.stack, 1)
        outer.addLayout(body, 1)

        self.toast = Toast(controller.icons)
        self.summary = SessionSummary()
        self.summary.clicked.connect(self._finish_quit)
        self._quit_timer = QTimer(self)
        self._quit_timer.setSingleShot(True)
        self._quit_timer.timeout.connect(self._finish_quit)
        self.tray_menu = self._make_tray_menu()
        self.tray = self._make_tray(self.tray_menu)

        self.title_bar.close_clicked.connect(self.quit)
        self.title_bar.minimize_clicked.connect(self.minimize)
        self.sidebar.page_selected.connect(self.show_page)
        self.overview.recent.view_all.connect(lambda: self.open_page("history"))
        self.overview.recent.open_guide.connect(self.open_guide)
        self.hotkeys.open_guide.connect(self.open_guide)
        self.sidebar.dev_mode_clicked.connect(self.show_dev_mode)
        self.guide.finished.connect(lambda: self.open_page("overview"))
        controller.notify.connect(self.snackbar.show_message)
        controller.update_available.connect(lambda _v: self.sidebar.set_update_ready())
        controller.event_received.connect(self._on_event)
        controller.show_window_requested.connect(self.bring_to_front)
        self.sm.settings_changed.connect(self._on_setting)

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(500)
        self._save_timer.timeout.connect(self._save_geometry)
        self._restore_geometry()
        self._apply_on_top(self.sm.settings.gui.always_on_top)
        if not self.sm.settings.gui.guide_seen:
            self.open_guide()  # first run: start with how to use it

    # ----- pages, tray and pop-up ----------------------------------------------------------------

    @staticmethod
    def page_index(page_id: str) -> int:
        """Return where a page sits in the sidebar and the page stack.

        Args:
            page_id (str): Page id from PAGES, e.g. "history".

        Returns:
            int: Its index.

        Raises:
            ValueError: No page has that id.

        """
        ids = [spec.id for spec in PAGES]
        if page_id not in ids:
            msg = f"No page {page_id!r}"
            raise ValueError(msg)
        return ids.index(page_id)

    def _page[P: Page](self, page_id: str, kind: type[P]) -> P:
        """Return a page made from PAGES, as its own class.

        Args:
            page_id (str): Page id.
            kind (type[P]): The class it is made with.

        Returns:
            P: The page.

        Raises:
            TypeError: The page isn't of that class (PAGES and MainWindow disagree).

        """
        page = self.pages[self.page_index(page_id)]
        if not isinstance(page, kind):
            msg = f"Page {page_id!r} is a {type(page).__name__}, not a {kind.__name__}"
            raise TypeError(msg)
        return page

    def open_page(self, page_id: str) -> None:
        """Switch to a page by its id.

        Args:
            page_id (str): Page id from PAGES, e.g. "history".

        Returns:
            None

        """
        self.show_page(self.page_index(page_id))

    def show_page(self, index: int) -> None:
        """Switch to a page.

        Args:
            index (int): Page index (the order of PAGES).

        Returns:
            None

        """
        if self.stack.currentWidget() is self.guide and self.pages[index] is not self.guide:
            self.guide.mark_seen()  # left the guide: don't open it at start any more
        self.stack.setCurrentIndex(index)
        self.snackbar.raise_()  # switching raises the new page, which would cover a message still showing
        self.sidebar.set_current(index)

    def show_dev_mode(self) -> None:
        """Show the Hotkeys page scrolled to the developer mode switch.

        Returns:
            None

        """
        self.open_page("hotkeys")
        self.hotkeys.ensureWidgetVisible(self.hotkeys.dev)

    def open_guide(self) -> None:
        """Show the how-to guide.

        Returns:
            None

        """
        self.open_page("guide")

    def _make_tray_menu(self) -> QMenu:
        """Create the tray icon's menu: open, the hotkeys and developer mode switches, and quit.

        The checks follow the app both ways: a change made in the window (or by F6) shows in the menu.
        The menu is made even without a system tray, so it is always there to test.

        Returns:
            QMenu: The menu.

        """
        menu = QMenu(self)  # styled by the app style sheet (theme.style_sheet), separators included
        self.tray_open = menu.addAction("Open PoEMarcut")
        self.tray_open.triggered.connect(self.restore)
        menu.addSeparator()
        self.tray_hotkeys = menu.addAction("Hotkeys on")
        self.tray_hotkeys.setCheckable(True)
        self.tray_hotkeys.setChecked(self.c.hotkeys_enabled)
        # `triggered` only fires for the user's clicks, so setting the check to follow the app doesn't loop back.
        self.tray_hotkeys.triggered.connect(lambda on: self.c.set_hotkeys(enabled=on))
        self.c.hotkeys_changed.connect(self.tray_hotkeys.setChecked)
        self.tray_dev = menu.addAction("Developer mode")
        self.tray_dev.setCheckable(True)
        self.tray_dev.setChecked(bool(self.sm.settings.logic.dev_mode))
        self.tray_dev.triggered.connect(self._on_tray_dev_mode)
        menu.addSeparator()
        self.tray_quit = menu.addAction("Quit")
        self.tray_quit.triggered.connect(self.quit)
        return menu

    def _make_tray(self, menu: QMenu) -> QSystemTrayIcon | None:
        """Create the tray icon.

        Args:
            menu (QMenu): Its right-click menu.

        Returns:
            QSystemTrayIcon | None: The tray icon, or None without a system tray.

        """
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return None
        tray = QSystemTrayIcon(app_icon(), self)
        tray.setToolTip("PoEMarcut")
        tray.setContextMenu(menu)
        tray.activated.connect(lambda reason: self.restore() if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
        tray.show()
        return tray

    def _on_tray_dev_mode(self, on: bool) -> None:  # noqa: FBT001
        """Turn developer mode off at once from the tray, or show its warning in the window before turning it on.

        Args:
            on (bool): The menu check's new state.

        Returns:
            None

        """
        if not on:
            self.sm.update("logic", dev_mode=False)
            return
        self.tray_dev.setChecked(bool(self.sm.settings.logic.dev_mode))  # stays off until the user confirms
        if self.sm.settings.logic.dev_mode:
            return
        self.restore()
        self.show_dev_mode()
        self.hotkeys.dev.ask()

    def _on_event(self, event: HotkeyEvent) -> None:
        """Play the sound and show the pop-up for a hotkey event.

        Args:
            event (HotkeyEvent): What happened.

        Returns:
            None

        """
        if self.sm.settings.gui.sounds:  # independent of the pop-up switch: it's for when the pop-up can't be seen
            sound.play(event.kind)
        # The pop-up switch only covers the routine "copied"/"repriced" confirmations; warnings and errors
        # (dialog not open, price not readable, ...) always show, or the hotkey would seem to do nothing.
        if event.kind in TOAST_OPTIONAL_KINDS and not self.sm.settings.gui.show_toast:
            return
        if event.kind == "repriced":
            self.toast.show_event(event, times_lowered=self.c.times_lowered(event))
        elif event.kind == "copied":
            times, last = self.c.item_memory(event)
            self.toast.show_event(event, times_lowered=times, last_lowered=last)
        else:
            self.toast.show_event(event)

    def _on_setting(self, field: str, value: object) -> None:
        """Apply window settings.

        Args:
            field (str): "section.field".
            value (object): New value.

        Returns:
            None

        """
        if field == "gui.always_on_top":
            self._apply_on_top(bool(value))
        elif field == "logic.dev_mode":
            self.tray_dev.setChecked(bool(value))
        elif field == "keys.stop_key":
            self.sidebar.update()  # the card names the pause key

    def _apply_on_top(self, on_top: bool) -> None:  # noqa: FBT001
        """Keep the window above others, or not.

        Args:
            on_top (bool): Desired state.

        Returns:
            None

        """
        if bool(self.windowFlags() & Qt.WindowType.WindowStaysOnTopHint) == on_top:
            return
        visible = self.isVisible()
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, on_top)
        if visible:
            self.show()

    # ----- show, hide and quit -------------------------------------------------------------------

    def minimize(self) -> None:
        """Minimize to the taskbar, or hide in the tray if that's on.

        Returns:
            None

        """
        if self.sm.settings.gui.minimize_to_tray and self.tray is not None:
            self.hide()
        else:
            self.showMinimized()

    def restore(self) -> None:
        """Show and focus the window.

        Returns:
            None

        """
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def bring_to_front(self) -> None:
        """Show the window for the show window key: out of the tray or taskbar, raised and focused.

        The key is pressed in another app (often the game), and Windows doesn't let a background app
        take the focus on its own, so `focus.bring_to_front` helps on Windows.

        Returns:
            None

        """
        if self._quitting:
            return
        self.restore()
        focus.bring_to_front(int(self.winId()))

    def quit(self, *, summary: bool = True) -> None:
        """Save, stop the hotkeys and quit; after a session with reprices, sum it up for a moment first.

        Calling it again while quitting does nothing.

        Args:
            summary (bool): Show the session summary first (False when restarting for an update).

        Returns:
            None

        """
        if self._quitting:
            return
        self._quitting = True
        self._save_geometry()
        self.toast.hide()
        self.c.shutdown()
        stats = self.c.history.stats()
        area = self._summary_area()  # before hiding the tray icon, whose screen it uses
        if self.tray is not None:
            self.tray.hide()
        if stats.session < 1 or not summary:
            self._finish_quit()
            return
        self.hide()
        self.summary.show_stats(stats, area)
        self._quit_timer.start(self.SUMMARY_MS)

    def _summary_area(self) -> QRect:
        """Return the screen area for the quit summary: the screen with the tray icon, else the window's.

        Returns:
            QRect: Available geometry (without the taskbar) of that screen.

        """
        tray = self.tray.geometry() if self.tray is not None else QRect()
        screen = QApplication.screenAt(tray.center()) if tray.isValid() else None
        screen = screen or self.screen() or QApplication.primaryScreen()
        return screen.availableGeometry() if screen is not None else QRect(0, 0, 1280, 720)

    def _finish_quit(self) -> None:
        """Really quit: close the summary and the window, and end the app (only once).

        Returns:
            None

        """
        if self._quit_done:
            return
        self._quit_done = True
        self._quit_timer.stop()
        self.summary.hide()
        self.close()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def closeEvent(self, event: QCloseEvent | None) -> None:  # noqa: N802
        """Quit when the window is closed (e.g. Alt+F4).

        Args:
            event (QCloseEvent | None): Close event.

        Returns:
            None

        """
        if not self._quitting:
            self.quit()
        if event is not None:
            event.accept()

    # ----- geometry ------------------------------------------------------------------------------

    def _restore_geometry(self) -> None:
        """Place the window where it was last time (on a visible screen).

        Returns:
            None

        """
        g = self.sm.settings.gui
        width = max(g.size.width, MIN_SIZE.width()) + 2 * SHADOW
        height = max(g.size.height, MIN_SIZE.height()) + 2 * SHADOW
        rect = QRect(g.position.x - SHADOW, g.position.y - SHADOW, width, height)
        screens = [s.availableGeometry() for s in QApplication.screens()]
        if screens and not any(s.intersects(rect.adjusted(SHADOW + 40, SHADOW + 20, -SHADOW - 40, -SHADOW - 20)) for s in screens):
            first = screens[0]
            rect.moveCenter(first.center())
        self.setGeometry(rect)

    def _save_geometry(self) -> None:
        """Save the window position and size.

        Returns:
            None

        """
        if self.isMinimized() or not self.isVisible():
            return
        g = self.geometry()
        gui = self.sm.settings.gui
        position = settings.WindowPosition(x=g.x() + SHADOW, y=g.y() + SHADOW)
        size = settings.WindowSize(width=g.width() - 2 * SHADOW, height=g.height() - 2 * SHADOW)
        if position != gui.position or size != gui.size:
            self.sm.update("gui", position=position, size=size)

    def moveEvent(self, event: object) -> None:  # noqa: N802
        """Save the position shortly after moving.

        Args:
            event (object): Move event.

        Returns:
            None

        """
        super().moveEvent(event)  # type: ignore[arg-type]
        self._save_timer.start()

    def resizeEvent(self, event: object) -> None:  # noqa: N802
        """Save the size shortly after resizing.

        Args:
            event (object): Resize event.

        Returns:
            None

        """
        super().resizeEvent(event)  # type: ignore[arg-type]
        self._save_timer.start()

    # ----- edge resizing -------------------------------------------------------------------------

    def _edges_at(self, pos: QPoint) -> Qt.Edge | None:
        """Return the window edges under a point in the shadow margin.

        Args:
            pos (QPoint): Point in window coordinates.

        Returns:
            Qt.Edge | None: Edges to resize, or None.

        """
        inner = self.rect().adjusted(SHADOW - RESIZE_BAND, SHADOW - RESIZE_BAND, RESIZE_BAND - SHADOW, RESIZE_BAND - SHADOW)
        if not inner.contains(pos):
            return None
        edges = Qt.Edge(0)
        if pos.x() <= SHADOW:
            edges |= Qt.Edge.LeftEdge
        elif pos.x() >= self.width() - SHADOW:
            edges |= Qt.Edge.RightEdge
        if pos.y() <= SHADOW:
            edges |= Qt.Edge.TopEdge
        elif pos.y() >= self.height() - SHADOW:
            edges |= Qt.Edge.BottomEdge
        return edges if edges != Qt.Edge(0) else None

    def mouseMoveEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        """Show a resize cursor over the edges.

        Args:
            event (QMouseEvent | None): Mouse event.

        Returns:
            None

        """
        if event is None:
            return
        edges = self._edges_at(event.position().toPoint())
        cursors = {
            Qt.Edge.LeftEdge: Qt.CursorShape.SizeHorCursor,
            Qt.Edge.RightEdge: Qt.CursorShape.SizeHorCursor,
            Qt.Edge.TopEdge: Qt.CursorShape.SizeVerCursor,
            Qt.Edge.BottomEdge: Qt.CursorShape.SizeVerCursor,
            Qt.Edge.LeftEdge | Qt.Edge.TopEdge: Qt.CursorShape.SizeFDiagCursor,
            Qt.Edge.RightEdge | Qt.Edge.BottomEdge: Qt.CursorShape.SizeFDiagCursor,
            Qt.Edge.RightEdge | Qt.Edge.TopEdge: Qt.CursorShape.SizeBDiagCursor,
            Qt.Edge.LeftEdge | Qt.Edge.BottomEdge: Qt.CursorShape.SizeBDiagCursor,
        }
        self.setCursor(cursors.get(edges, Qt.CursorShape.ArrowCursor) if edges is not None else Qt.CursorShape.ArrowCursor)

    def mousePressEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        """Start resizing from an edge.

        Args:
            event (QMouseEvent | None): Mouse event.

        Returns:
            None

        """
        if event is None or event.button() != Qt.MouseButton.LeftButton:
            return
        edges = self._edges_at(event.position().toPoint())
        handle = self.windowHandle()
        if edges is not None and handle is not None:
            handle.startSystemResize(edges)

    # ----- painting ------------------------------------------------------------------------------

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # noqa: N802
        """Paint the shadow, the rounded window, its sheen, grain, edge light and the sidebar.

        Args:
            _event (QPaintEvent | None): Paint event.

        Returns:
            None

        """
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(SHADOW, SHADOW, -SHADOW, -SHADOW)
        for i in range(SHADOW, 0, -1):
            alpha = int(4 + (SHADOW - i) * 0.9)
            theme.rrect(p, r.adjusted(-i, -i + 4, i, i + 4).intersected(QRectF(self.rect())), CORNER + i, theme.shadow(alpha, light=0.6))
        path = QPainterPath()
        path.addRoundedRect(r, CORNER, CORNER)
        p.save()
        p.setClipPath(path)
        p.fillRect(r, WIN)
        glow = QRadialGradient(QPointF(r.center().x(), r.top() - 40), r.width() * 0.75)
        glow.setColorAt(0, theme.sheen(16))
        glow.setColorAt(1, theme.sheen(0))
        p.fillRect(r, QBrush(glow))
        side = QRectF(r.left(), r.top() + TITLE_H, SIDEBAR_W, r.height() - TITLE_H)
        p.fillRect(side, theme.SHADE)
        p.setOpacity(theme.grain_opacity())
        p.drawTiledPixmap(r.toRect(), self._grain)
        p.setOpacity(1)
        p.restore()
        p.setPen(QPen(HAIR, 1))
        p.drawLine(QPointF(side.right() + 0.5, side.top()), QPointF(side.right() + 0.5, side.bottom()))
        edge = QLinearGradient(0, r.top(), 0, r.bottom())
        edge.setColorAt(0, theme.RIM_TOP)
        edge.setColorAt(0.25, theme.RIM_MID)
        edge.setColorAt(1, theme.RIM_BOTTOM)
        p.setPen(QPen(QBrush(edge), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), CORNER, CORNER)
        p.end()


__all__ = ["MainWindow", "app_icon", "settings"]
