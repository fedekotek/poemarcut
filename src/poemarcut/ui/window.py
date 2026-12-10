"""The main window: a frameless, rounded window with a sidebar, the pages, a tray icon and the pop-up."""

import logging

from PyQt6.QtCore import (
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
)
from PyQt6.QtGui import (
    QBrush,
    QCloseEvent,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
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

from poemarcut import focus, restart, settings, sound
from poemarcut.i18n import N_, tr
from poemarcut.keyboard import HotkeyEvent
from poemarcut.single_instance import SingleInstance
from poemarcut.ui import theme
from poemarcut.ui.about_page import AboutPage
from poemarcut.ui.appearance_page import AppearancePage
from poemarcut.ui.chrome import (
    SIDEBAR_W,
    TITLE_H,
    PageSpec,
    Sidebar,
    TitleBar,
    app_icon,
    draw_mark,
    draw_nav_icon,
    grain_tile,
)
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
from poemarcut.ui.theme import HAIR, WIN
from poemarcut.ui.toast import SessionSummary, Toast

logger = logging.getLogger(__name__)

SHADOW = 16  # transparent margin around the window for its shadow (and edge resizing)
CORNER = 12
# Hotkey events whose pop-up the "show pop-up" setting may turn off; warnings and errors always show.
TOAST_OPTIONAL_KINDS = frozenset({"copied", "repriced"})
RESIZE_BAND = 8
MIN_SIZE = QSize(780, 560)


# The window's pages in sidebar order: the one place that order lives.
PAGES: tuple[PageSpec, ...] = (
    PageSpec("overview", N_("Overview"), "main", OverviewPage),
    PageSpec("history", N_("History"), "main", HistoryPage),
    PageSpec("pricing", N_("Pricing"), "settings", PricingPage),
    PageSpec("currencies", N_("Currencies"), "settings", CurrenciesPage),
    PageSpec("hotkeys", N_("Hotkeys"), "settings", HotkeysPage),
    PageSpec("general", N_("General"), "settings", WindowPage),
    PageSpec("appearance", N_("Appearance"), "settings", AppearancePage),
    PageSpec("guide", N_("Guide"), "help", GuidePage),
    PageSpec("about", N_("About"), "help", AboutPage),
)


class MainWindow(QWidget):
    """The app window."""

    SUMMARY_MS = 3000  # how long the session summary shows before the app quits (tests set 0)

    def __init__(self, controller: Controller, *, instance: SingleInstance | None = None) -> None:  # noqa: PLR0915
        """Create the window and its pages.

        Args:
            controller (Controller): App state.
            instance (SingleInstance | None): The single-instance lock, released by `restart` before the new copy starts.

        Returns:
            None

        """
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.c = controller
        self.instance = instance
        self.sm = controller.settings_manager
        self.setWindowTitle("PoEMarcut")
        self.setWindowIcon(app_icon())
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.setMinimumSize(MIN_SIZE + QSize(2 * SHADOW, 2 * SHADOW))
        self._grain = grain_tile()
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
        self.appearance.restart_requested.connect(self.restart)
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
        self.tray_open = menu.addAction(tr("Open PoEMarcut"))
        self.tray_open.triggered.connect(self.restore)
        menu.addSeparator()
        self.tray_hotkeys = menu.addAction(tr("Hotkeys on"))
        self.tray_hotkeys.setCheckable(True)
        self.tray_hotkeys.setChecked(self.c.hotkeys_enabled)
        # `triggered` only fires for the user's clicks, so setting the check to follow the app doesn't loop back.
        self.tray_hotkeys.triggered.connect(lambda on: self.c.set_hotkeys(enabled=on))
        self.c.hotkeys_changed.connect(self.tray_hotkeys.setChecked)
        self.tray_dev = menu.addAction(tr("Developer mode"))
        self.tray_dev.setCheckable(True)
        self.tray_dev.setChecked(bool(self.sm.settings.logic.dev_mode))
        self.tray_dev.triggered.connect(self._on_tray_dev_mode)
        menu.addSeparator()
        self.tray_quit = menu.addAction(tr("Quit"))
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
            summary (bool): Show the session summary first (False when restarting for an update or a new language).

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

    def restart(self) -> bool:
        """Start a new copy of the app and quit this one, e.g. to show a new language.

        The hotkeys go off first and the lock is released (`restart.start_new_copy`), so the two copies never
        both listen to the keyboard. If the new copy can't start, this one carries on as it was.

        Returns:
            bool: True if the new copy started and this one is quitting.

        """
        if self._quitting:
            return False
        hotkeys_on = self.c.hotkeys_enabled
        self.c.set_hotkeys(enabled=False)
        self._save_geometry()  # before the new copy reads the settings, so it opens where this window is
        if not restart.start_new_copy(self.instance):
            if hotkeys_on:
                self.c.set_hotkeys(enabled=True)
            self.snackbar.show_message(tr("Couldn't restart. Close PoEMarcut and open it again."), "warn")
            return False
        self.quit(summary=False)
        return True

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


__all__ = [  # the chrome's names stay importable from here
    "PAGES",
    "SHADOW",
    "MainWindow",
    "PageSpec",
    "Sidebar",
    "TitleBar",
    "app_icon",
    "draw_mark",
    "draw_nav_icon",
]
