"""The window's pages: Overview, Pricing, Currencies, Hotkeys and Window."""

import logging
import time
from collections.abc import Callable
from pathlib import Path

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
)
from PyQt6.QtWidgets import (
    QDoubleSpinBox,
    QFileDialog,
    QHBoxLayout,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from poemarcut import keyboard, logic, settings, sound, startup
from poemarcut.history import Entry
from poemarcut.keyboard import HotkeyEvent, currency_name
from poemarcut.ui import theme
from poemarcut.ui.controller import RECENT_LIMIT, Controller
from poemarcut.ui.dev_mode import DevModePanel
from poemarcut.ui.fmt import MINUS, clock, fmt_age, fmt_amount, short_name
from poemarcut.ui.stats import StatsRow, draw_reprice, draw_right_meta, overview_tiles
from poemarcut.ui.theme import AMBER, DANGER, INK, INK2, INK3, LIVE, font, hline
from poemarcut.ui.widgets import (
    ChevronCombo,
    CurrencyCombo,
    HotkeyField,
    IconStore,
    Label,
    Panel,
    Segmented,
    SettingRow,
    Toggle,
    button,
    draw_orb,
    guard_wheel,
    key_label,
    merchant_currency_ids,
    spin_box,
)

logger = logging.getLogger(__name__)

RECENT_ROWS = RECENT_LIMIT  # rows in the Overview's Recent list

class Page(QScrollArea):
    """A scrollable page with a title, a subtitle, an optional header control and panels."""

    def __init__(self, title: str, subtitle: str = "") -> None:
        """Create the page.

        Args:
            title (str): Page title.
            subtitle (str): Line under the title.

        Returns:
            None

        """
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWidget(body)
        self.body = QVBoxLayout(body)
        self.body.setContentsMargins(28, 22, 28, 16)
        self.body.setSpacing(12)
        header = QHBoxLayout()
        header.setSpacing(12)
        texts = QVBoxLayout()
        texts.setSpacing(3)
        self.title = Label(title, size=20, weight=QFont.Weight.Medium)
        self.title.setFont(font(20, QFont.Weight.Medium, display=True, track=-0.02))
        self.subtitle = Label(subtitle, size=12.5, color=INK3)
        self.subtitle.setWordWrap(True)
        texts.addWidget(self.title)
        texts.addWidget(self.subtitle)
        header.addLayout(texts, 1)
        self.header = header
        self.body.addLayout(header)
        self.body.addSpacing(4)

    def add(self, widget: QWidget, stretch: int = 0) -> QWidget:
        """Append a panel or other widget.

        Args:
            widget (QWidget): Widget to add.
            stretch (int): Layout stretch.

        Returns:
            QWidget: The same widget.

        """
        self.body.addWidget(widget, stretch)
        return widget

    def section(self, title: str) -> Label:
        """Add a small heading that starts a group of panels.

        Args:
            title (str): Heading text.

        Returns:
            Label: The heading.

        """
        if getattr(self, "_has_section", False):  # the first one sits right under the page title
            self.body.addSpacing(10)
        self._has_section = True
        label = Label(title, size=12, color=INK3, weight=QFont.Weight.Medium)
        label.setContentsMargins(4, 0, 4, 0)
        self.body.addWidget(label)
        return label

    def finish(self) -> None:
        """Push content to the top.

        Returns:
            None

        """
        self.body.addStretch(1)


# ----- Overview -------------------------------------------------------------------------------------


class LadderView(QWidget):
    """The user's currencies, most valuable first, with what F3 turns a price of 1 into."""

    HEAD_H = 40
    ROW_H = 50

    def __init__(self, controller: Controller) -> None:
        """Create the view.

        Args:
            controller (Controller): App state.

        Returns:
            None

        """
        super().__init__()
        self.c = controller
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        controller.prices_changed.connect(self._relayout)
        controller.event_received.connect(lambda _e: self.update())
        controller.icons.icon_ready.connect(lambda _id: self.update())
        controller.settings_manager.settings_changed.connect(lambda _f, _v: self.update())
        self._relayout()

    def _relayout(self) -> None:
        """Resize to the number of currencies and repaint.

        Returns:
            None

        """
        self.setFixedHeight(self.HEAD_H + max(1, len(self.c.ladder())) * self.ROW_H)
        self.update()

    @staticmethod
    def reason(outcome: logic.Reprice | logic.FloorStop | None, *, is_lowest: bool) -> str:
        """Say why a row shows no new price.

        Args:
            outcome (logic.Reprice | logic.FloorStop | None): What F3 does with a price of 1 in this currency.
            is_lowest (bool): The currency is the cheapest priced one in the list.

        Returns:
            str: "At your floor", "Lowest currency" or "Over your largest cut".

        """
        if isinstance(outcome, logic.FloorStop):
            return "At your floor"
        return "Lowest currency" if is_lowest else "Over your largest cut"

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # noqa: N802
        """Paint the rows.

        Args:
            _event (QPaintEvent | None): Paint event.

        Returns:
            None

        """
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        theme.panel(p, QRectF(self.rect()))
        ladder = self.c.ladder()
        highlight = self.c.last_copied.old_currency if self.c.last_copied else None
        prices = self.c.prices
        previews = {cid: self.c.preview_outcome(1, cid) for cid in ladder if cid in prices.currencies}
        priced = [cid for cid in ladder if cid in prices.currencies]
        lowest = priced[-1] if priced else None
        theme.text(p, 16, 25, "Your currencies", font(13, QFont.Weight.Medium), INK)
        theme.text(p, w - 18, 25, f"Listed at 1, {self.c.key('calcprice_key')} makes it", font(12), INK3, "r")
        hline(p, 16, w, self.HEAD_H)
        num_font = font(13.5, QFont.Weight.Medium, tnum=True)
        p.setFont(num_font)
        num_w = max((p.fontMetrics().horizontalAdvance(str(rp.price)) for rp in previews.values() if isinstance(rp, logic.Reprice)), default=0)
        for i, cid in enumerate(ladder):
            ry = self.HEAD_H + i * self.ROW_H
            cy = ry + self.ROW_H / 2
            if cid == highlight:
                band = QPainterPath()
                band.addRoundedRect(QRectF(6, ry + 5, w - 12, self.ROW_H - 10), 7, 7)
                p.fillPath(band, theme.tint(10))
            if i:
                hline(p, 16, w, ry)
            draw_orb(p, self.c.icons, cid, 31, cy, 26)
            nw = theme.text(p, 54, cy + 5, currency_name(cid), font(13.5, QFont.Weight.Medium), INK)
            if prices.is_low_volume(cid):
                theme.tag(p, 54 + nw + 8, cy, "Low volume", AMBER)
            if cid not in prices.currencies:
                theme.text(p, w - 18, cy + 4.5, "No price", font(12.5), INK3, "r")
                continue
            rp = previews.get(cid)
            if not isinstance(rp, logic.Reprice) or rp.currency is None:
                theme.text(p, w - 18, cy + 4.5, self.reason(rp, is_lowest=cid == lowest), font(12.5), INK3, "r")
                continue
            theme.text(p, w - 18, cy + 4.5, f"{MINUS}{rp.cut_percent:.0f}%", font(12, tnum=True), INK3, "r")
            unit_l = w - 150
            theme.text(p, unit_l, cy + 5, short_name(rp.currency), font(13), INK2)
            draw_orb(p, self.c.icons, rp.currency, unit_l - 12, cy, 18)
            num_r = unit_l - 25
            theme.text(p, num_r, cy + 5, str(rp.price), num_font, INK, "r")
            ax = num_r - num_w - 26  # one arrow column, clear of the widest number
            p.setPen(QPen(theme.tint(45), 1.2, cap=Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(ax, cy), QPointF(ax + 13, cy))
            p.drawLine(QPointF(ax + 9, cy - 3.5), QPointF(ax + 13, cy))
            p.drawLine(QPointF(ax + 9, cy + 3.5), QPointF(ax + 13, cy))
        if not ladder:
            theme.text(p, 16, self.HEAD_H + self.ROW_H / 2 + 4.5, "Add currencies in the Currencies tab.", font(12.5), INK3)
        p.end()


class RecentView(QWidget):
    """The last copied item and recent reprices."""

    ROW_H = 30
    HEAD_H = 40
    view_all = pyqtSignal()
    open_guide = pyqtSignal()

    def __init__(self, controller: Controller) -> None:
        """Create the view.

        Args:
            controller (Controller): App state.

        Returns:
            None

        """
        super().__init__()
        self.c = controller
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)
        self._link = QRectF()
        self._guide_link = QRectF()  # "How to use", shown while the list is empty
        self._hover_link: str | None = None
        controller.event_received.connect(lambda _e: self._relayout())
        controller.history_changed.connect(self._relayout)
        controller.icons.icon_ready.connect(lambda _id: self.update())
        self._relayout()

    def _lines(self) -> list[HotkeyEvent | Entry]:
        """Return what to show: a pending copy first, then the latest reprices.

        Returns:
            list[HotkeyEvent | Entry]: Rows.

        """
        lines: list[HotkeyEvent | Entry] = list(self.c.recent)
        if self.c.last_copied is not None:
            lines = [self.c.last_copied, *lines[: RECENT_ROWS - 1]]
        return lines[:RECENT_ROWS]

    def _relayout(self) -> None:
        """Resize to the number of lines and repaint.

        Returns:
            None

        """
        self.setFixedHeight(self.HEAD_H + max(1, len(self._lines())) * self.ROW_H + 8)
        self.update()

    def mouseMoveEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        """Show a hand over the "View all" link.

        Args:
            event (QMouseEvent | None): Mouse event.

        Returns:
            None

        """
        if event is None:
            return
        hover = self._link_at(event.position())
        if hover != self._hover_link:
            self._hover_link = hover
            self.setCursor(Qt.CursorShape.PointingHandCursor if hover else Qt.CursorShape.ArrowCursor)
            self.update()

    def _link_at(self, pos: QPointF) -> str | None:
        """Return which link is under a point.

        Args:
            pos (QPointF): Point.

        Returns:
            str | None: "history", "guide" or None.

        """
        if self._link.contains(pos):
            return "history"
        if not self._guide_link.isEmpty() and self._guide_link.contains(pos):
            return "guide"
        return None

    def leaveEvent(self, _event: object) -> None:  # noqa: N802
        """Clear the link hover.

        Args:
            _event (object): Leave event.

        Returns:
            None

        """
        if self._hover_link:
            self._hover_link = None
            self.unsetCursor()
            self.update()

    def mousePressEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        """Open the History page or the guide from their links.

        Args:
            event (QMouseEvent | None): Mouse event.

        Returns:
            None

        """
        if event is None or event.button() != Qt.MouseButton.LeftButton:
            return
        link = self._link_at(event.position())
        if link == "history":
            self.view_all.emit()
        elif link == "guide":
            self.open_guide.emit()

    def _keys(self) -> str:
        """Return the copy, open and reprice keys in order, e.g. "F1, F2, F3".

        Returns:
            str: The bound keys.

        """
        return ", ".join(self.c.key(n) for n in ("copyitem_key", "rightclick_key", "calcprice_key"))

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # noqa: N802
        """Paint the list.

        Args:
            _event (QPaintEvent | None): Paint event.

        Returns:
            None

        """
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        theme.panel(p, QRectF(self.rect()))
        theme.text(p, 16, 25, "Recent", font(13, QFont.Weight.Medium), INK)
        label = "View all history"
        f = font(12, QFont.Weight.Medium)
        lw = theme.text(p, w - 16, 25, label, f, theme.ACCENT_TEXT if self._hover_link == "history" else INK2, "r")
        self._link = QRectF(w - 16 - lw - 6, 8, lw + 12, 26)
        hline(p, 16, w, self.HEAD_H)
        lines = self._lines()
        self._guide_link = QRectF()
        if not lines:
            base = self.HEAD_H + self.ROW_H / 2 + 5
            gw = theme.text(p, w - 16, base, "How to use", f, theme.ACCENT_TEXT if self._hover_link == "guide" else INK2, "r")
            self._guide_link = QRectF(w - 16 - gw - 6, base - 17, gw + 12, 24)
            f_empty = font(12.5)
            empty = f"Hover an item in your shop and press {self._keys()}. Reprices show up here."
            empty = QFontMetricsF(f_empty).elidedText(empty, Qt.TextElideMode.ElideRight, w - 32 - gw - 16)
            theme.text(p, 16, base, empty, f_empty, INK3)
        now = time.time()
        copied_note = f"copied \u00b7 now {self.c.key('rightclick_key')}, then {self.c.key('calcprice_key')}"
        for i, ev in enumerate(lines):
            cy = self.HEAD_H + i * self.ROW_H + self.ROW_H / 2 + 4
            when = fmt_age(now - ev.at) if ev.at else ""
            left = draw_right_meta(p, w - 16, cy, ev.item_name, when, name_w=min(220.0, w * 0.3))
            draw_reprice(p, self.c.icons, 16, cy, left, ev, copied_note=copied_note)
        p.end()


class UpdatedLabel(QWidget):
    """A dot and "Updated 14:02" beside the Refresh button: green when fresh, amber when old or failed."""

    def __init__(self, controller: Controller) -> None:
        """Create the label.

        Args:
            controller (Controller): App state.

        Returns:
            None

        """
        super().__init__()
        self.c = controller
        self.setFixedHeight(28)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        controller.prices_changed.connect(self.refresh)
        controller.refreshing_changed.connect(lambda _b: self.refresh())
        self._clock = QTimer(self)  # keeps the tooltip's age current; display only
        self._clock.setInterval(60_000)
        self._clock.timeout.connect(self.refresh)
        self._clock.start()
        self.refresh()

    def text(self) -> str:
        """Return the label text.

        Returns:
            str: e.g. "Updated 14:02".

        """
        if self.c.refreshing:
            return "Updating…"
        prices = self.c.prices
        if not prices.fetched_at:
            return "Not updated yet"
        when = clock(prices.fetched_at)
        return f"Updated {when}" if when else "Updated"

    def tone(self) -> QColor:
        """Return the dot colour.

        Returns:
            QColor: Green when fresh, amber when old or the last download failed, grey while loading.

        """
        prices = self.c.prices
        if self.c.refreshing:
            return INK3
        if not prices.has_prices or prices.fetch_failed or prices.is_old():
            return AMBER
        return LIVE

    def refresh(self) -> None:
        """Resize and repaint, and update the tooltip.

        Returns:
            None

        """
        prices = self.c.prices
        age = prices.age_seconds()
        tip = f"poe.ninja prices for {prices.league}, downloaded {fmt_age(age)}." if age is not None and prices.fetched_at else "No prices downloaded yet."
        if prices.fetch_failed:
            tip += " The last download failed."
        self.setToolTip(tip)
        p_font = font(12, tnum=True)
        self.setFixedWidth(int(QFontMetricsF(p_font).horizontalAdvance(self.text()) + 18))
        self.update()

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # noqa: N802
        """Paint the dot and text.

        Args:
            _event (QPaintEvent | None): Paint event.

        Returns:
            None

        """
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.tone())
        cy = self.height() / 2
        p.drawEllipse(QPointF(4, cy), 3, 3)
        theme.text(p, 14, cy + 4, self.text(), font(12, tnum=True), INK3)
        p.end()


class TryResult(QWidget):
    """The tester's answer: an arrow, then "4 Chaos -16%" (or a short reason when F3 can't lower it)."""

    def __init__(self, icons: IconStore) -> None:
        """Create the view.

        Args:
            icons (IconStore): Currency icons.

        Returns:
            None

        """
        super().__init__()
        self.icons = icons
        self.price: int | None = None
        self.currency: str | None = None
        self.cut: float | None = None
        self.message = ""
        self.setFixedHeight(30)
        self.setMinimumWidth(180)
        icons.icon_ready.connect(lambda _id: self.update())

    def show_price(self, price: int, currency: str, cut: float) -> None:
        """Show a new price.

        Args:
            price (int): New price.
            currency (str): Its currency.
            cut (float): Real cut in percent.

        Returns:
            None

        """
        self.price, self.currency, self.cut, self.message = price, currency, cut, ""
        self.update()

    def show_message(self, message: str) -> None:
        """Show a reason instead of a price.

        Args:
            message (str): Short text.

        Returns:
            None

        """
        self.price, self.currency, self.cut, self.message = None, None, None, message
        self.update()

    def text(self) -> str:
        """Return what's shown, as plain text.

        Returns:
            str: e.g. "4 Chaos -16%".

        """
        if self.price is None or self.currency is None:
            return self.message
        return f"{self.price} {short_name(self.currency)} {MINUS}{self.cut:.0f}%"

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # noqa: N802
        """Paint the arrow and the result.

        Args:
            _event (QPaintEvent | None): Paint event.

        Returns:
            None

        """
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cy = self.height() / 2
        x = 10.0
        p.setPen(QPen(theme.tint(70), 1.3, cap=Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(x, cy), QPointF(x + 14, cy))
        p.drawLine(QPointF(x + 10, cy - 3.5), QPointF(x + 14, cy))
        p.drawLine(QPointF(x + 10, cy + 3.5), QPointF(x + 14, cy))
        x += 26
        if self.price is None or self.currency is None:
            msg = QFontMetricsF(font(12.5)).elidedText(self.message, Qt.TextElideMode.ElideRight, self.width() - x - 4)
            theme.text(p, x, cy + 4.5, msg, font(12.5), INK3)
            p.end()
            return
        draw_orb(p, self.icons, self.currency, x + 10, cy, 20)
        x += 26
        x += theme.text(p, x, cy + 5.5, str(self.price), font(16, QFont.Weight.DemiBold, tnum=True), INK) + 6
        x += theme.text(p, x, cy + 5, short_name(self.currency), font(13.5), INK2) + 10
        if self.cut is not None:
            theme.text(p, x, cy + 5, f"{MINUS}{self.cut:.0f}%", font(12.5, tnum=True), INK3)
        p.end()


class OverviewPage(Page):
    """Home: the currency ladder, a price tester and recent reprices."""

    def __init__(self, controller: Controller) -> None:
        """Create the page.

        Args:
            controller (Controller): App state.

        Returns:
            None

        """
        super().__init__("Overview")
        self.c = controller
        self.refresh_button = button("Refresh prices", on_click=lambda: controller.refresh_prices(force=True))
        self.refresh_button.setToolTip("Download the latest prices from poe.ninja")
        self.updated = UpdatedLabel(controller)
        self.header.addWidget(self.updated, 0, Qt.AlignmentFlag.AlignTop)
        self.header.addWidget(self.refresh_button, 0, Qt.AlignmentFlag.AlignTop)
        self.stats = self.add(StatsRow(lambda: overview_tiles(controller.history.stats(), controller.history.session_start)))
        controller.history_changed.connect(self.stats.update)
        self.ladder = self.add(LadderView(controller))

        tester = Panel()
        box = QWidget()
        col = QVBoxLayout(box)
        col.setContentsMargins(16, 12, 16, 14)
        col.setSpacing(10)
        head = QVBoxLayout()
        head.setSpacing(2)
        head.addWidget(Label("Try a price", size=13, weight=QFont.Weight.Medium))
        self.try_hint = Label("", size=12, color=INK3)
        head.addWidget(self.try_hint)
        col.addLayout(head)
        line = QHBoxLayout()
        line.setSpacing(8)
        line.addWidget(Label("Listed at", size=12.5, color=INK2))
        self.try_price = spin_box(1, 1, 999999)
        self.try_price.setFixedWidth(84)
        self.try_currency = CurrencyCombo(controller.icons, controller.ladder())
        self.try_currency.setMinimumWidth(170)
        self.try_result = TryResult(controller.icons)
        line.addWidget(self.try_price)
        line.addWidget(self.try_currency)
        line.addWidget(self.try_result, 1)
        col.addLayout(line)
        tester.add(box)
        self.add(tester)
        self.recent = self.add(RecentView(controller))
        self.finish()

        self.try_price.valueChanged.connect(self._update_try)
        self.try_currency.currentIndexChanged.connect(self._update_try)
        controller.prices_changed.connect(self._on_prices)
        controller.refreshing_changed.connect(self._on_refreshing)
        controller.settings_manager.settings_changed.connect(self._on_setting)
        self._on_prices()
        self._on_setting("keys.calcprice_key", None)

    def _on_setting(self, field: str, _value: object) -> None:
        """Keep texts that name a hotkey in step with its binding.

        Args:
            field (str): "section.field" that changed.
            _value (object): New value.

        Returns:
            None

        """
        if field.startswith("keys."):
            self.try_hint.setText(f"Type any price to see what {self.c.key('calcprice_key')} would change it to.")
            self.recent.update()

    def _on_refreshing(self, busy: bool) -> None:  # noqa: FBT001
        """Show that prices are loading.

        Args:
            busy (bool): Loading state.

        Returns:
            None

        """
        self.refresh_button.setEnabled(not busy)
        self.refresh_button.setText("Refreshing…" if busy else "Refresh prices")

    def _on_prices(self) -> None:
        """Update the subtitle and the price tester after prices or settings change.

        Returns:
            None

        """
        prices = self.c.prices
        league = self.c.settings_manager.settings.currency.active_league
        age = prices.age_seconds()
        if not prices.has_prices:
            msg = f"No prices for {league} yet." + (" Couldn't reach poe.ninja." if prices.fetch_failed else "")
            self.subtitle.setText(msg)
            self.subtitle.set_color(AMBER if prices.fetch_failed else INK3)
        elif prices.fetch_failed or prices.is_old():
            reason = "Couldn't reach poe.ninja, so" if prices.fetch_failed else "Heads up:"
            self.subtitle.setText(f"{reason} these {league} prices are from {fmt_age(age)}.")
            self.subtitle.set_color(AMBER)
        else:
            self.subtitle.setText(f"{league} prices from poe.ninja.")
            self.subtitle.set_color(INK3)
        selected = self.try_currency.current_currency()
        ladder = self.c.ladder()
        self.try_currency.set_currencies(ladder, selected if selected in ladder else (ladder[0] if ladder else None))
        self._update_try()

    def _update_try(self) -> None:
        """Show what F3 would do with the price in the tester.

        Returns:
            None

        """
        cur = self.try_currency.current_currency()
        price = self.try_price.value()
        if cur is None:
            self.try_result.show_message("Pick a currency")
        elif not self.c.prices.has_prices:
            self.try_result.show_message("Waiting for prices\u2026")
        elif cur not in self.c.prices.currencies:
            self.try_result.show_message(f"No price for {short_name(cur)} yet")
        else:
            rp = self.c.preview_outcome(price, cur)
            priced = [cid for cid in self.c.ladder() if cid in self.c.prices.currencies]
            if isinstance(rp, logic.FloorStop):
                self.try_result.show_message(f"Can't go lower: your floor is {rp.floor} {short_name(rp.currency)}")
            elif rp is None and priced and cur == priced[-1]:
                self.try_result.show_message(f"Can't go lower: {short_name(cur)} is your cheapest currency")
            elif rp is None:
                max_cut = self.c.settings_manager.settings.logic.max_actual_discount
                self.try_result.show_message(f"Can't go lower within your {max_cut}% largest cut")
            else:
                self.try_result.show_price(rp.price, rp.currency or cur, rp.cut_percent)


# ----- Pricing --------------------------------------------------------------------------------------

ENDING_SAMPLES = (100, 1000, 537, 250, 1200, 75, 48)  # list prices tried for the endings example
DEFAULT_FLOOR = 5  # amount shown when the price floor is first switched on ("never below 5 Exalted")


def ending_hint(endings: str, discount: int) -> str:
    """Explain a price ending style with examples worked out at the user's discount.

    Args:
        endings (str): "exact", "charm" or "round".
        discount (int): Discount percent.

    Returns:
        str: One sentence with two examples, e.g. "Ends just below a round number: 100 \u2192 89, 1000 \u2192 899."

    """
    examples = []
    for old in ENDING_SAMPLES:
        exact = max(1, round(old * (100 - discount) / 100))
        allowance = logic.ending_allowance(old)
        new = {"charm": logic.charm_price, "round": logic.round_price}.get(endings, lambda e, _a: e)(exact, allowance)
        if endings == "exact" or new != exact:
            examples.append(f"{old} \u2192 {new}")
        if len(examples) == 2:  # noqa: PLR2004
            break
    shown = ", ".join(examples)
    if endings == "charm":
        return f"Goes just below a round number when that costs at most 3% more: {shown}."
    if endings == "round":
        return f"Goes down to a round number when that costs at most 3% more: {shown}."
    return f"Uses the price closest to your {discount}% cut: {shown}."


class PricingPage(Page):
    """How big the cut is and when F3 switches currency."""

    def __init__(self, controller: Controller) -> None:  # noqa: PLR0915
        """Create the page.

        Args:
            controller (Controller): App state.

        Returns:
            None

        """
        super().__init__("Pricing", f"How {controller.key('calcprice_key')} works out the new price.")
        self.c = controller
        sm = controller.settings_manager
        lg = sm.settings.logic

        self.section("Cut")
        cut = Panel()
        self.discount = spin_box(lg.discount_percent, 1, 99, " %")
        self.switch_above = spin_box(lg.switch_currency_above, 1, 99, " %")
        self.max_cut = spin_box(lg.max_actual_discount, 1, 99, " %")
        self.discount_row = cut.add_row("Discount", "", self.discount)
        self.switch_row = cut.add_row("Switch currency above", "", self.switch_above)
        self.max_row = cut.add_row("Largest cut", "", self.max_cut)
        self._limit_ranges()
        self.add(cut)
        endings = Panel()
        self.endings = Segmented([("exact", "Exact"), ("charm", "Ends in 9"), ("round", "Round")], lg.price_endings)
        self.endings_row = endings.add_row("Price endings", ending_hint(lg.price_endings, lg.discount_percent), self.endings)
        self.add(endings)
        self.section("Limits")
        limits = Panel()
        self.min_toggle = Toggle(checked=lg.minimum_discount is not None)
        limits.add_row("Minimum cut", "Always take off at least a set amount, even past the largest cut.", self.min_toggle)
        self.min_amount = spin_box(lg.minimum_discount or 1, 1, 100000)
        self.min_currency = CurrencyCombo(controller.icons, merchant_currency_ids(), lg.minimum_discount_currency)
        self.min_currency.setMinimumWidth(170)
        min_controls = QWidget()
        mlay = QHBoxLayout(min_controls)
        mlay.setContentsMargins(0, 0, 0, 0)
        mlay.setSpacing(8)
        mlay.addWidget(self.min_amount)
        mlay.addWidget(self.min_currency)
        self.min_row = limits.add_row("Take off at least", "", min_controls)
        self.min_row.hint.setVisible(True)
        min_layout = self.min_row.layout()
        if min_layout is not None:
            min_layout.setContentsMargins(36, 9, 16, 9)  # indented under its switch
        self._add_floor_rows(limits, lg.price_floor, lg.price_floor_currency)
        self.add(limits)
        self.finish()

        def save(**changes: object) -> None:
            try:
                sm.update("logic", **changes)
            except ValueError:
                logger.warning("Invalid pricing setting: %s", changes)

        self.discount.valueChanged.connect(lambda v: save(discount_percent=v))
        self.switch_above.valueChanged.connect(lambda v: save(switch_currency_above=v))
        self.max_cut.valueChanged.connect(lambda v: save(max_actual_discount=v))
        for box in (self.discount, self.switch_above, self.max_cut):
            box.valueChanged.connect(lambda _v: self._limit_ranges())
        controller.prices_changed.connect(self._update_hints)
        sm.settings_changed.connect(lambda _f, _v: self._update_hints())
        self.min_toggle.toggled.connect(lambda _on: self._save_minimum())
        self.min_amount.valueChanged.connect(lambda _v: self._save_minimum())
        self.min_currency.currentIndexChanged.connect(
            lambda _i: save(minimum_discount_currency=self.min_currency.current_currency() or "chaos")
        )
        self.min_currency.currentIndexChanged.connect(lambda _i: self._show_minimum())
        self.floor_toggle.toggled.connect(lambda _on: self._save_floor())
        self.floor_amount.valueChanged.connect(lambda _v: self._save_floor())
        self.floor_currency.currentIndexChanged.connect(
            lambda _i: save(price_floor_currency=self.floor_currency.current_currency() or "exalted")
        )
        self.floor_currency.currentIndexChanged.connect(lambda _i: self._show_floor())
        self.endings.changed.connect(self._on_endings)
        self._save = save
        self._show_minimum()
        self._show_floor()
        sm.settings_changed.connect(self._sync)

    def _sync(self, field: str, _value: object) -> None:
        """Show pricing settings changed elsewhere: another league's settings, or an imported file.

        Args:
            field (str): "section.field" that changed.
            _value (object): New value.

        Returns:
            None

        """
        if not field.startswith("logic.") or field.removeprefix("logic.") not in settings.PRICING_FIELDS:
            return
        lg = self.c.settings_manager.settings.logic
        cut_boxes = ((self.discount, lg.discount_percent), (self.switch_above, lg.switch_currency_above), (self.max_cut, lg.max_actual_discount))
        if any(box.value() != value for box, value in cut_boxes):
            for box, value in cut_boxes:
                box.blockSignals(True)  # noqa: FBT003
                box.setRange(1, 99)  # the limits between the three come back below
                box.setValue(value)
                box.blockSignals(False)  # noqa: FBT003
            self._limit_ranges()
        for toggle, amount, combo, saved, saved_currency in (
            (self.min_toggle, self.min_amount, self.min_currency, lg.minimum_discount, lg.minimum_discount_currency),
            (self.floor_toggle, self.floor_amount, self.floor_currency, lg.price_floor, lg.price_floor_currency),
        ):
            toggle.set_checked_quietly(saved is not None)
            if saved is not None and amount.value() != saved:
                amount.blockSignals(True)  # noqa: FBT003
                amount.setValue(saved)
                amount.blockSignals(False)  # noqa: FBT003
            if combo.current_currency() != saved_currency:
                combo.blockSignals(True)  # noqa: FBT003
                combo.setCurrentIndex(max(0, combo.findData(saved_currency)))
                combo.blockSignals(False)  # noqa: FBT003
        if self.endings.value() != lg.price_endings:
            self.endings.set_value(lg.price_endings)
        self._show_minimum()
        self._show_floor()

    def _add_floor_rows(self, panel: Panel, floor: int | None, floor_currency: str) -> None:
        """Add the price floor switch and, indented under it, the floor amount and currency.

        Args:
            panel (Panel): The cut settings panel.
            floor (int | None): Saved floor, None when off.
            floor_currency (str): Saved floor currency.

        Returns:
            None

        """
        self.floor_toggle = Toggle(checked=floor is not None)
        panel.add_row("Price floor", "Never lower a price past a set value, not even for the minimum cut.", self.floor_toggle)
        self.floor_amount = spin_box(floor or DEFAULT_FLOOR, 1, 100000)
        self.floor_currency = CurrencyCombo(self.c.icons, merchant_currency_ids(), floor_currency)
        self.floor_currency.setMinimumWidth(170)
        controls = QWidget()
        lay = QHBoxLayout(controls)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        lay.addWidget(self.floor_amount)
        lay.addWidget(self.floor_currency)
        self.floor_row = panel.add_row("Never below", "", controls)
        self.floor_row.hint.setVisible(True)
        row_layout = self.floor_row.layout()
        if row_layout is not None:
            row_layout.setContentsMargins(36, 9, 16, 9)  # indented under its switch

    def _limit_ranges(self) -> None:
        """Keep the discount at or below both the switch point and the largest cut.

        A discount above the largest cut would make F3 refuse every price, and one above the
        switch point would make it switch currency on every press.

        Returns:
            None

        """
        d = self.discount.value()
        self.discount.setMaximum(min(self.switch_above.value(), self.max_cut.value()))
        self.switch_above.setMinimum(d)
        self.max_cut.setMinimum(d)

    def _save_minimum(self) -> None:
        """Save the minimum discount: the amount when switched on, nothing when off.

        Returns:
            None

        """
        self._save(minimum_discount=self.min_amount.value() if self.min_toggle.isChecked() else None)
        self._show_minimum()

    def _show_minimum(self) -> None:
        """Show the amount row only while the minimum discount is on.

        Returns:
            None

        """
        on = self.min_toggle.isChecked()
        self.min_row.setVisible(on)
        amount = self.min_amount.value()
        cid = self.min_currency.current_currency() or "chaos"
        d = self.discount.value()
        under = fmt_amount(amount * 100 / d)
        self.min_row.hint.setText(
            f"Each {self.c.key('calcprice_key')} takes off at least the value of {amount} {currency_name(cid)}, "
            f"so anything listed under {under} {short_name(cid)} drops by more than {d}%."
        )
        self._update_hints()

    def _save_floor(self) -> None:
        """Save the price floor: the amount when switched on, nothing when off.

        Returns:
            None

        """
        self._save(price_floor=self.floor_amount.value() if self.floor_toggle.isChecked() else None)
        self._show_floor()

    def _show_floor(self) -> None:
        """Show the floor amount row only while the price floor is on.

        Returns:
            None

        """
        self.floor_row.setVisible(self.floor_toggle.isChecked())
        self._update_hints()

    def _switch_example(self) -> str:
        """Find a small price that F3 moves to a cheaper currency, with today's prices.

        Returns:
            str: e.g. "2 Divine becomes 9 Chaos", or "" if none.

        """
        ladder = self.c.ladder()
        for price in (1, 2):
            for cid in ladder:
                rp = self.c.preview(price, cid, use_minimum=False, use_floor=False)
                if rp is not None and rp.currency and rp.currency != cid:
                    return f"{price} {short_name(cid)} becomes {rp.price} {short_name(rp.currency)}"
        return ""

    def _update_hints(self) -> None:
        """Explain the cut settings with the current numbers and an example from today's prices.

        Returns:
            None

        """
        d = self.discount.value()
        s = self.switch_above.value()
        m = self.max_cut.value()
        f3 = self.c.key("calcprice_key")
        self.subtitle.setText(f"How {f3} works out the new price.")
        for row in (self.discount_row, self.switch_row, self.max_row):
            row.hint.setVisible(True)
        self.discount_row.hint.setText(f"How much each {f3} press lowers a price. At {d}%, 100 becomes {100 - d}.")
        example = self._switch_example()
        self.switch_row.hint.setText(
            f"When cutting in the item's own currency would take off more than {s}%, {f3} moves to a cheaper currency "
            "on your list"
            + (f". Today, {example}." if example else ".")
            + f" Small prices need this: 2 can only drop to 1, which is 50%, not {d}%."
        )
        extra = " The minimum cut can go past this." if self.min_toggle.isChecked() else ""
        self.max_row.hint.setText(
            f"{f3} never takes more than {m}% off in one press. If none of your currencies gets that close, "
            f"it leaves the price alone. Time to vendor it.{extra}"
        )
        floor_cid = self.floor_currency.current_currency() or "exalted"
        self.floor_row.hint.setText(
            f"{f3} stops at {self.floor_amount.value()} {short_name(floor_cid)} and tells you instead of cutting further."
        )
        self.endings_row.hint.setText(ending_hint(self.endings.value(), d))

    def _on_endings(self, value: str) -> None:
        """Save the price ending style and update its hint.

        Args:
            value (str): "exact", "charm" or "round".

        Returns:
            None

        """
        self._save(price_endings=value)
        self.endings_row.hint.setText(ending_hint(value, self.discount.value()))


# ----- Currencies -----------------------------------------------------------------------------------


class CurrencyListView(QWidget):
    """The user's currencies, most valuable first, with live value and a remove button."""

    ROW_H = 50
    removed = Qt  # placeholder replaced in __init__

    def __init__(self, controller: Controller, on_remove: Callable[[str], None]) -> None:
        """Create the view.

        Args:
            controller (Controller): App state.
            on_remove (Callable[[str], None]): Called with a currency id when its x is clicked.

        Returns:
            None

        """
        super().__init__()
        self.c = controller
        self._on_remove = on_remove
        self.setMouseTracking(True)
        self._hover: int | None = None
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        controller.prices_changed.connect(self._relayout)
        controller.icons.icon_ready.connect(lambda _id: self.update())
        self._relayout()

    def _relayout(self) -> None:
        """Resize to the number of currencies and repaint.

        Returns:
            None

        """
        self.setFixedHeight(max(1, len(self.c.ladder())) * self.ROW_H)
        self.update()

    def _row_at(self, event: QMouseEvent) -> int | None:
        """Return the row index whose x button is under the mouse.

        Args:
            event (QMouseEvent): Mouse event.

        Returns:
            int | None: Row index, or None.

        """
        pos = event.position()
        if pos.x() < self.width() - 40:
            return None
        row = int(pos.y() // self.ROW_H)
        return row if 0 <= row < len(self.c.ladder()) else None

    def mouseMoveEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        """Highlight the x under the mouse.

        Args:
            event (QMouseEvent | None): Mouse event.

        Returns:
            None

        """
        if event is None:
            return
        row = self._row_at(event)
        if row != self._hover:
            self._hover = row
            self.setCursor(Qt.CursorShape.PointingHandCursor if row is not None else Qt.CursorShape.ArrowCursor)
            self.update()

    def leaveEvent(self, _event: object) -> None:  # noqa: N802
        """Clear the hover highlight.

        Args:
            _event (object): Leave event.

        Returns:
            None

        """
        self._hover = None
        self.update()

    def mousePressEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        """Remove the clicked currency.

        Args:
            event (QMouseEvent | None): Mouse event.

        Returns:
            None

        """
        if event is None:
            return
        row = self._row_at(event)
        ladder = self.c.ladder()
        if row is not None and len(ladder) > 1:
            self._on_remove(ladder[row])

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # noqa: N802
        """Paint the rows.

        Args:
            _event (QPaintEvent | None): Paint event.

        Returns:
            None

        """
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        theme.panel(p, QRectF(self.rect()))
        ladder = self.c.ladder()
        prices = self.c.prices
        for i, cid in enumerate(ladder):
            ry = i * self.ROW_H
            cy = ry + self.ROW_H / 2
            if i:
                hline(p, 16, w, ry)
            draw_orb(p, self.c.icons, cid, 30, cy, 26)
            nw = theme.text(p, 52, cy + 5, currency_name(cid), font(13.5, QFont.Weight.Medium), INK)
            if prices.is_low_volume(cid):
                theme.tag(p, 52 + nw + 8, cy, "Low volume", AMBER)
            per = self.c.value_in(cid)
            if per is None:
                value_text = "No price"
            elif cid == "divine":
                value_text = "1 divine"
            else:
                value_text = f"{fmt_amount(per)} per divine"
            theme.text(p, w - 46, cy + 4.5, value_text, font(12, tnum=True), INK3, "r")
            if len(ladder) > 1:
                color = INK if self._hover == i else INK3
                p.setPen(QPen(color, 1.2, cap=Qt.PenCapStyle.RoundCap))
                bx, by = w - 22, cy
                p.drawLine(QPointF(bx - 3.5, by - 3.5), QPointF(bx + 3.5, by + 3.5))
                p.drawLine(QPointF(bx + 3.5, by - 3.5), QPointF(bx - 3.5, by + 3.5))
        p.end()


class CurrenciesPage(Page):
    """Which currencies F3 may use, and which league's prices."""

    def __init__(self, controller: Controller) -> None:
        """Create the page.

        Args:
            controller (Controller): App state.

        Returns:
            None

        """
        super().__init__(
            "Currencies",
            f"{controller.key('calcprice_key')} only switches between the currencies on this list, most valuable first. "
            "Items priced in anything else are lowered in their own currency.",
        )
        self.c = controller
        sm = controller.settings_manager

        self.section("League")
        league = Panel()
        self.league_combo = ChevronCombo()
        self.league_combo.setFont(font(13))
        self.league_combo.setMinimumWidth(180)
        refresh = button("Refresh", on_click=lambda: (controller.refresh_leagues(), controller.refresh_prices(force=True)))
        lcontrols = QWidget()
        llay = QHBoxLayout(lcontrols)
        llay.setContentsMargins(0, 0, 0, 0)
        llay.setSpacing(8)
        llay.addWidget(self.league_combo)
        llay.addWidget(refresh)
        league.add_row("League", "Prices and the order below come from poe.ninja for this league.", lcontrols)
        self.autoupdate = Toggle(checked=sm.settings.currency.autoupdate)
        league.add_row("Update prices automatically", "Download new prices when they're over an hour old.", self.autoupdate)
        self.per_league = Toggle(checked=sm.settings.currency.separate_league_settings)
        self.per_league_row = league.add_row(
            "Separate settings for each league",
            "Each league keeps its own Pricing settings and currency list, and switching league brings them back.",
            self.per_league,
        )
        self.league_panel = self.add(league)

        self.section("Your currencies")
        self.list_view = self.add(CurrencyListView(controller, self._remove))

        adder = Panel()
        self.add_combo = CurrencyCombo(controller.icons, [])
        self.add_combo.setMinimumWidth(220)
        self.add_button = button("Add", on_click=self._add)
        controls = QWidget()
        lay = QHBoxLayout(controls)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        lay.addWidget(self.add_combo)
        lay.addWidget(self.add_button)
        self.add_row = adder.add_row("Add a currency", "", controls)
        self.add_row.hint.setVisible(True)
        self.add(adder)
        self.finish()

        self.add_combo.currentIndexChanged.connect(self._update_add_hint)
        self.league_combo.currentIndexChanged.connect(self._on_league)
        self.autoupdate.toggled.connect(lambda v: sm.update("currency", autoupdate=v))
        self.per_league.toggled.connect(lambda v: sm.update("currency", separate_league_settings=v))
        sm.league_profile_applied.connect(self._on_league_profile)
        controller.prices_changed.connect(self._refresh)
        controller.leagues_changed.connect(lambda _l: self._fill_leagues())
        self._fill_leagues()
        self._refresh()

    def _on_league_profile(self, league: str, loaded: bool) -> None:  # noqa: FBT001
        """Say which settings a league switch left in use, with separate settings per league on.

        Args:
            league (str): The league switched to.
            loaded (bool): Its saved settings were loaded (False: it starts with the current ones).

        Returns:
            None

        """
        if loaded:
            self.c.notify.emit(f"Using your {league} pricing and currencies.", "ok")
        else:
            self.c.notify.emit(f"{league} starts with your current pricing and currencies.", "ok")

    def _fill_leagues(self) -> None:
        """Fill the league dropdown from settings.

        Returns:
            None

        """
        cur = self.c.settings_manager.settings.currency
        self.league_combo.blockSignals(True)  # noqa: FBT003
        self.league_combo.clear()
        self.league_combo.addItems(cur.leagues)
        self.league_combo.setCurrentText(cur.active_league)
        self.league_combo.blockSignals(False)  # noqa: FBT003

    def _on_league(self, _index: int) -> None:
        """Switch league.

        Args:
            _index (int): Selected index.

        Returns:
            None

        """
        league = self.league_combo.currentText()
        if league and league != self.c.settings_manager.settings.currency.active_league:
            self.c.choose_league(league)

    def _available(self) -> list[str]:
        """Return currencies that can be added, most valuable first.

        Returns:
            list[str]: Currency ids.

        """
        chosen = set(self.c.settings_manager.settings.currency.currencies)
        options = [c for c in merchant_currency_ids() if c not in chosen]
        prices = self.c.prices.currencies
        return sorted(options, key=lambda c: (c not in prices, -(prices[c].value if c in prices else 0)))

    def _refresh(self) -> None:
        """Refill the add dropdown and its hint.

        Returns:
            None

        """
        selected = self.add_combo.current_currency()
        options = self._available()
        self.add_combo.set_currencies(options, selected if selected in options else None)
        self.add_button.setEnabled(bool(options))
        self._update_add_hint()

    def _update_add_hint(self) -> None:
        """Explain where the selected currency would go and whether F3 would use it.

        Returns:
            None

        """
        new = self.add_combo.current_currency()
        if new is None:
            self.add_row.hint.setText("Every merchant currency is already in your list.")
            return
        if new not in self.c.prices.currencies:
            self.add_row.hint.setText(f"No live price for this currency, so {self.c.key('calcprice_key')} can't convert into it.")
            return
        trial = [*self.c.ladder(), new]
        trial.sort(key=lambda c: -(self.c.prices.currencies[c].value if c in self.c.prices.currencies else 0))
        pos = trial.index(new)
        above = trial[pos - 1] if pos > 0 else None
        below = trial[pos + 1] if pos + 1 < len(trial) else None
        if above and below:
            where = f"Goes between {short_name(above)} and {short_name(below)}."
        elif above:
            where = f"Goes after {short_name(above)}, as your cheapest currency."
        else:
            where = "Goes first, as your most valuable currency."
        if above is None:
            self.add_row.hint.setText(where)
            return
        rp = self.c.preview(1, above, trial)
        if rp is not None and rp.currency == new:
            effect = f" At price 1, a {short_name(above)} would become {rp.price} {short_name(new)}."
        elif rp is not None:
            effect = (
                f" {self.c.key('calcprice_key')} wouldn't use it at price 1: "
                f"{short_name(above)} still goes to {rp.price} {short_name(rp.currency)}."
            )
        else:
            effect = ""
        low = " It barely trades, so its price is less reliable." if self.c.prices.is_low_volume(new) else ""
        self.add_row.hint.setText(where + effect + low)

    def _add(self) -> None:
        """Add the selected currency.

        Returns:
            None

        """
        new = self.add_combo.current_currency()
        if new is None:
            return
        cur = self.c.settings_manager.settings.currency
        self.c.settings_manager.update("currency", currencies=[*cur.currencies, new])

    def _remove(self, currency_id: str) -> None:
        """Remove a currency (the last one can't be removed).

        Args:
            currency_id (str): Currency to remove.

        Returns:
            None

        """
        cur = self.c.settings_manager.settings.currency
        remaining = [c for c in cur.currencies if c != currency_id]
        if remaining:
            self.c.settings_manager.update("currency", currencies=remaining)


# ----- Hotkeys --------------------------------------------------------------------------------------

HOTKEYS = (
    ("copyitem_key", "Copy item", "Reads the hovered item's price and currency."),
    ("rightclick_key", "Open price", "Right-clicks the item to open its price dialog."),
    ("calcprice_key", "Reprice", "Pastes the new price, switches currency if needed, and confirms."),
    ("enter_key", "Confirm", ""),  # hint set by HotkeysPage._update_confirm
    ("stop_key", "Pause hotkeys", "Turns the hotkeys off. Switch them back on at the bottom of the sidebar."),
)
APP_KEYS = frozenset({"stop_key"})  # PoEMarcut's own keys, shown apart from the ones that act in the game


HOTKEYS_SUBTITLE = (
    "Hover an item in your shop, then press them in order. Keys only work while Path of Exile 2 is the active window. "
    "Click a key to change it."
)


class HotkeysPage(Page):
    """Key bindings, plus how the reprice key confirms and pastes."""

    open_guide = pyqtSignal()

    def __init__(self, controller: Controller) -> None:
        """Create the page.

        Args:
            controller (Controller): App state.

        Returns:
            None

        """
        super().__init__("Hotkeys", HOTKEYS_SUBTITLE)
        self.guide_button = button("How to use", on_click=self.open_guide.emit)
        self.header.addWidget(self.guide_button, 0, Qt.AlignmentFlag.AlignTop)
        sm = controller.settings_manager
        lg = sm.settings.logic
        self.section("In the game")
        keys = Panel()
        app_keys = Panel()
        self.fields: dict[str, HotkeyField] = {}
        self.rows: dict[str, SettingRow] = {}
        for name, label, hint in HOTKEYS:
            field = HotkeyField(getattr(sm.settings.keys, name))
            field.captured.connect(lambda value, n=name: self._save(sm, n, value))
            self.rows[name] = (app_keys if name in APP_KEYS else keys).add_row(label, hint, field)
            self.fields[name] = field
            if name == "calcprice_key":
                self._add_reprice_options(keys, lg.enter_after_calcprice, lg.price_delay)
        self.add(keys)
        self._sm = sm

        def save(**changes: object) -> None:
            try:
                sm.update("logic", **changes)
            except ValueError:
                logger.warning("Invalid reprice setting: %s", changes)

        self.enter_toggle.toggled.connect(lambda v: save(enter_after_calcprice=v))
        self.delay.valueChanged.connect(lambda v: save(price_delay=round(v, 2)))
        self._update_confirm()
        note = Label(
            "Each key does one thing in the game, as GGG's third-party rules require, so copy, open and reprice stay separate.",
            size=12,
            color=INK3,
        )
        note.setWordWrap(True)
        note.setContentsMargins(4, 0, 4, 0)
        self.add(note)
        self.section("PoEMarcut")
        self._add_show_window_key(sm, app_keys)
        self.section("At your own risk")
        self.dev = DevModePanel(controller, lambda value: self._save(sm, "combo_key", value))
        self.fields["combo_key"] = self.dev.key_field  # clash checks and outside changes, like the other keys
        self.add(self.dev)
        self.finish()
        sm.settings_changed.connect(self._on_setting)

    def _add_show_window_key(self, sm: object, panel: Panel) -> None:
        """Add the show window key to the app keys: it doesn't touch the game, so it works anywhere.

        Args:
            sm (object): Settings manager.
            panel (Panel): The panel with PoEMarcut's own keys.

        Returns:
            None

        """
        field = HotkeyField(sm.settings.keys.show_window_key)  # type: ignore[attr-defined]
        field.captured.connect(lambda value: self._save(sm, "show_window_key", value))
        self.clear_show_window = button("Clear", on_click=lambda: self._save(sm, "show_window_key", ""))
        self.clear_show_window.setToolTip("Turn the show window key off")
        controls = QWidget()
        lay = QHBoxLayout(controls)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        lay.addWidget(self.clear_show_window)
        lay.addWidget(field)
        self.rows["show_window_key"] = panel.add_row(
            "Show PoEMarcut",
            "Brings this window to the front from any app, the game included. Leave it unset if you don't need it.",
            controls,
        )
        self.fields["show_window_key"] = field
        self.clear_show_window.setVisible(bool(sm.settings.keys.show_window_key))  # type: ignore[attr-defined]
        self.add(panel)

    def _add_reprice_options(self, panel: Panel, confirms: bool, delay: float) -> None:  # noqa: FBT001
        """Add the reprice key's own options under it: confirm with Enter, and the paste delay.

        Args:
            panel (Panel): The hotkeys panel.
            confirms (bool): Whether the reprice key also presses Enter.
            delay (float): Seconds to wait before pasting.

        Returns:
            None

        """
        self.enter_toggle = Toggle(checked=confirms)
        self.confirm_row = panel.add_row("Reprice also confirms", "Presses Enter after pasting, so you don't need the Confirm key.", self.enter_toggle)
        self.delay = QDoubleSpinBox()
        self.delay.setRange(0.1, 5.0)
        self.delay.setSingleStep(0.05)
        self.delay.setDecimals(2)
        self.delay.setSuffix(" s")
        self.delay.setValue(delay)
        self.delay.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        self.delay.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.delay.setFont(font(13, tnum=True))
        self.delay.setFixedWidth(92)
        self.delay.setKeyboardTracking(False)
        guard_wheel(self.delay)
        self.delay_row = panel.add_row("Paste delay", "Wait before pasting. Raise it if prices sometimes don't paste.", self.delay)
        for row in (self.confirm_row, self.delay_row):
            lay = row.layout()
            if lay is not None:
                lay.setContentsMargins(36, 9, 16, 9)  # indented: options of the reprice key

    def _save(self, sm: object, name: str, value: str) -> None:
        """Save a new binding, refusing one that another hotkey already uses.

        Args:
            sm (object): Settings manager.
            name (str): Setting name.
            value (str): New key.

        Returns:
            None

        """
        keys = sm.settings.keys.model_dump()  # type: ignore[attr-defined]
        clash = next((n for n, v in keys.items() if v == value and n != name), None) if value else None
        if clash is not None:
            self.subtitle.setText(f"{value.upper()} is already used. Pick another key.")
            self.subtitle.set_color(DANGER)
            self.fields[name].set_key(keys[name])
            return
        self.subtitle.setText(HOTKEYS_SUBTITLE)
        self.subtitle.set_color(INK3)
        sm.update("keys", **{name: value})  # type: ignore[attr-defined]

    def _on_setting(self, field: str, value: object) -> None:
        """Show bindings changed elsewhere.

        Args:
            field (str): "section.field".
            value (object): New value.

        Returns:
            None

        """
        section, _, name = field.partition(".")
        if section == "keys" and name in self.fields:
            self.fields[name].set_key(str(value))
        if field == "keys.show_window_key":
            self.clear_show_window.setVisible(bool(value))
        if field == "logic.enter_after_calcprice":
            self.enter_toggle.set_checked_quietly(bool(value))
        if field in {"logic.enter_after_calcprice", "keys.calcprice_key"}:
            self._update_confirm()

    def _update_confirm(self) -> None:
        """Turn the Confirm key off while the reprice key already presses Enter.

        Returns:
            None

        """
        keys = self._sm.settings.keys
        f3_confirms = self._sm.settings.logic.enter_after_calcprice
        row = self.rows["enter_key"]
        field = self.fields["enter_key"]
        if f3_confirms:
            row.hint.setText(f"Not needed: {key_label(keys.calcprice_key)} already presses Enter (\u201cReprice also confirms\u201d is on).")
            field.setToolTip("Off while \u201cReprice also confirms\u201d is on.")
        else:
            row.hint.setText("Presses Enter in the price dialog to save the new price.")
            field.setToolTip("Click, then press the new key. Esc cancels.")
        row.hint.setVisible(True)
        field.setEnabled(not f3_confirms)
        row.label.set_color(INK3 if f3_confirms else INK)
        self.rows["calcprice_key"].hint.setText(
            "Pastes the new price, switches currency if needed, and confirms."
            if f3_confirms
            else "Pastes the new price and switches currency if needed."
        )


# ----- Window ---------------------------------------------------------------------------------------


class WindowPage(Page):
    """General app behaviour: start-up, the window, feedback and the settings file."""

    def __init__(self, controller: Controller) -> None:
        """Create the page.

        Args:
            controller (Controller): App state.

        Returns:
            None

        """
        super().__init__("General", "How PoEMarcut starts, sits on your desktop and lets you know what happened.")
        self.c = controller
        sm = controller.settings_manager
        g = sm.settings.gui
        self.on_top = Toggle(checked=g.always_on_top)
        self.to_tray = Toggle(checked=g.minimize_to_tray)
        self.start_min = Toggle(checked=g.start_minimized)
        self.autostart = Toggle(checked=g.start_with_windows)
        self.toast = Toggle(checked=g.show_toast)
        self.rows: dict[str, SettingRow] = {}
        auto_hint = "Open PoEMarcut in the tray, hotkeys on, when you sign in to Windows."
        if not startup.is_supported():
            auto_hint = "Only available on Windows."
            self.autostart.setEnabled(False)
        self.sounds = Toggle(checked=g.sounds)

        self.section("Start-up")
        start = Panel()
        self.rows["start_with_windows"] = start.add_row("Start with Windows", auto_hint, self.autostart)
        self.rows["start_minimized"] = start.add_row(
            "Start in the tray",
            "Open hidden, with hotkeys on. Click the tray icon when you want the window.",
            self.start_min,
        )
        self.add(start)

        self.section("Window")
        window = Panel()
        self.rows["always_on_top"] = window.add_row(
            "Always on top",
            "Keep this window above the others. Over the game this only works in windowed or borderless mode.",
            self.on_top,
        )
        self.rows["minimize_to_tray"] = window.add_row(
            "Minimize to tray",
            "The \u2013 button tucks PoEMarcut into the tray instead of the taskbar. \u00d7 still quits.",
            self.to_tray,
        )
        self.add(window)

        self.section("Feedback")
        feedback = Panel()
        self.rows["show_toast"] = feedback.add_row(
            "Pop-ups",
            "A small note by the cursor after each copy and new price. Problems pop up even with this off.",
            self.toast,
        )
        self.rows["sounds"] = feedback.add_row(
            "Sounds",
            "A soft click when a key worked and a low tone when it didn't. Useful in fullscreen, where pop-ups can't show.",
            self.sounds,
        )
        self.add(feedback)
        self._add_settings_file()
        self.finish()

        def save(**changes: object) -> None:
            sm.update("gui", **changes)

        self.on_top.toggled.connect(lambda v: save(always_on_top=v))
        self.to_tray.toggled.connect(lambda v: save(minimize_to_tray=v))
        self.start_min.toggled.connect(lambda v: save(start_minimized=v))
        self.toast.toggled.connect(lambda v: save(show_toast=v))
        self.sounds.toggled.connect(self._on_sounds)
        self.autostart.toggled.connect(self._on_autostart)
        self._sm = sm
        sm.settings_changed.connect(self._on_setting)

    def _on_sounds(self, enabled: bool) -> None:  # noqa: FBT001
        """Save the sounds switch, and play the copy click when it turns on so the volume can be checked.

        Args:
            enabled (bool): Desired state.

        Returns:
            None

        """
        self._sm.update("gui", sounds=enabled)
        if enabled:
            sound.play("copied")

    def _on_autostart(self, enabled: bool) -> None:  # noqa: FBT001
        """Register or unregister start with Windows.

        Args:
            enabled (bool): Desired state.

        Returns:
            None

        """
        if startup.set_start_with_windows(enabled=enabled):
            self._sm.update("gui", start_with_windows=enabled)
        else:
            self.autostart.set_checked_quietly(not enabled)

    def _on_setting(self, field: str, value: object) -> None:
        """Show window choices changed elsewhere, e.g. by an imported settings file.

        Args:
            field (str): "section.field" that changed.
            value (object): New value.

        Returns:
            None

        """
        toggles = {
            "gui.always_on_top": self.on_top,
            "gui.minimize_to_tray": self.to_tray,
            "gui.start_minimized": self.start_min,
            "gui.show_toast": self.toast,
            "gui.sounds": self.sounds,
        }
        if field in toggles:
            toggles[field].set_checked_quietly(bool(value))

    def _add_settings_file(self) -> None:
        """Add the panel that exports settings to a file a friend can import, and imports one.

        Returns:
            None

        """
        self.section("Settings file")
        panel = Panel()
        self.export_button = button("Export…", on_click=self._export_settings)
        self.export_button.setToolTip("Save your settings to a file")
        self.import_button = button("Import…", on_click=self._import_settings)
        self.import_button.setToolTip("Load settings from a file, e.g. one a friend exported")
        controls = QWidget()
        lay = QHBoxLayout(controls)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        lay.addWidget(self.export_button)
        lay.addWidget(self.import_button)
        self.rows["settings_file"] = panel.add_row(
            "Share with a friend",
            "Save your pricing, currencies, hotkeys and window choices to a file, or load someone else's. "
            "League, delays, start-up and developer mode stay as they are.",
            controls,
        )
        self.add(panel)

    def _export_settings(self) -> None:
        """Ask where to save, then export the shareable settings.

        Returns:
            None

        """
        default = str(Path.home() / "poemarcut-settings.yaml")
        name, _filter = QFileDialog.getSaveFileName(self, "Export settings", default, "Settings files (*.yaml *.json)")
        if not name:
            return
        path = Path(name) if Path(name).suffix else Path(name).with_suffix(".yaml")
        try:
            self._sm.export_shared(path)
        except OSError:
            logger.exception("Couldn't export settings to %s.", path)
            self.c.notify.emit(f"Couldn't save {path.name}.", "warn")
            return
        self.c.notify.emit(f"Settings saved to {path.name}.", "ok")

    def _import_settings(self) -> None:
        """Ask for a settings file and import it; a bad file is refused and changes nothing.

        Returns:
            None

        """
        name, _filter = QFileDialog.getOpenFileName(
            self, "Import settings", str(Path.home()), "Settings files (*.yaml *.yml *.json);;All files (*)"
        )
        if not name:
            return
        path = Path(name)
        try:
            self._sm.import_shared(path)
        except settings.SharedSettingsError as e:
            logger.warning("Couldn't import settings from %s: %s", path, e)
            self.c.notify.emit(f"Couldn't import {path.name}: {e}.", "warn")
            return
        self.c.notify.emit(f"Settings imported from {path.name}.", "ok")


__all__ = [
    "CurrenciesPage",
    "HotkeysPage",
    "OverviewPage",
    "PricingPage",
    "WindowPage",
    "keyboard",
]
