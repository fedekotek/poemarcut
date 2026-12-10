"""The Overview page: the currency ladder, a price tester and recent reprices."""

import time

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
from PyQt6.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from poemarcut import logic
from poemarcut.history import Entry
from poemarcut.i18n import tr
from poemarcut.keyboard import HotkeyEvent, currency_name
from poemarcut.ui import theme
from poemarcut.ui.controller import RECENT_LIMIT, Controller
from poemarcut.ui.fmt import MINUS, clock, fmt_age, short_name
from poemarcut.ui.pages.base import Page
from poemarcut.ui.stats import (
    RowHit,
    RowHover,
    StatsRow,
    draw_entry_row,
    overview_tiles,
)
from poemarcut.ui.theme import AMBER, INK, INK2, INK3, LIVE, font, hline
from poemarcut.ui.widgets import (
    CurrencyCombo,
    IconStore,
    Label,
    Panel,
    button,
    draw_orb,
    spin_box,
)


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
            return tr("At your floor")
        return tr("Lowest currency") if is_lowest else tr("Over your largest cut")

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
        theme.text(p, 16, 25, tr("Your currencies"), font(13, QFont.Weight.Medium), INK)
        theme.text(p, w - 18, 25, tr("What {key} does to a price of 1", key=self.c.key("calcprice_key")), font(12), INK3, "r")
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
                theme.tag(p, 54 + nw + 8, cy, tr("Low volume"), AMBER)
            if cid not in prices.currencies:
                theme.text(p, w - 18, cy + 4.5, tr("No price"), font(12.5), INK3, "r")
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
            theme.text(p, 16, self.HEAD_H + self.ROW_H / 2 + 4.5, tr("Add currencies in the Currencies tab."), font(12.5), INK3)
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
        self.rows = RowHover(self, self._row_at, controller.remove_entry)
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
            lines = [self.c.last_copied, *lines[: RECENT_LIMIT - 1]]
        return lines[:RECENT_LIMIT]

    def _relayout(self) -> None:
        """Resize to the number of lines and repaint.

        Returns:
            None

        """
        self.setFixedHeight(self.HEAD_H + max(1, len(self._lines())) * self.ROW_H + 8)
        self.update()

    def _row_at(self, pos: QPointF) -> RowHit | None:
        """Return the row under a point.

        Args:
            pos (QPointF): Point.

        Returns:
            RowHit | None: The row's box, what it shows and whether it can be removed.

        """
        lines = self._lines()
        i = int((pos.y() - self.HEAD_H - 4) // self.ROW_H)
        if not 0 <= i < len(lines) or pos.y() < self.HEAD_H:
            return None
        ev = lines[i]
        return QRectF(0, self.HEAD_H + 4 + i * self.ROW_H, self.width(), self.ROW_H), ev, isinstance(ev, Entry)

    def mouseMoveEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        """Show a hand over the links and follow the mouse over the rows.

        Args:
            event (QMouseEvent | None): Mouse event.

        Returns:
            None

        """
        if event is None:
            return
        self.rows.move(event.position())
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
        """Clear the link and row hover.

        Args:
            _event (object): Leave event.

        Returns:
            None

        """
        self.rows.leave()
        if self._hover_link:
            self._hover_link = None
            self.unsetCursor()
            self.update()

    def mousePressEvent(self, event: QMouseEvent | None) -> None:  # noqa: N802
        """Open the History page or the guide from their links, or remove a row with its remove button.

        Args:
            event (QMouseEvent | None): Mouse event.

        Returns:
            None

        """
        if event is None or event.button() != Qt.MouseButton.LeftButton:
            return
        if self.rows.press(event.position()):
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
        theme.text(p, 16, 25, tr("Recent"), font(13, QFont.Weight.Medium), INK)
        label = tr("View all history")
        f = font(12, QFont.Weight.Medium)
        lw = theme.text(p, w - 16, 25, label, f, theme.ACCENT_TEXT if self._hover_link == "history" else INK2, "r")
        self._link = QRectF(w - 16 - lw - 6, 8, lw + 12, 26)
        hline(p, 16, w, self.HEAD_H)
        lines = self._lines()
        self._guide_link = QRectF()
        if not lines:
            base = self.HEAD_H + self.ROW_H / 2 + 5
            gw = theme.text(p, w - 16, base, tr("How to use"), f, theme.ACCENT_TEXT if self._hover_link == "guide" else INK2, "r")
            self._guide_link = QRectF(w - 16 - gw - 6, base - 17, gw + 12, 24)
            f_empty = font(12.5)
            empty = tr("Hover an item in your shop and press {keys}. Reprices show up here.", keys=self._keys())
            empty = QFontMetricsF(f_empty).elidedText(empty, Qt.TextElideMode.ElideRight, w - 32 - gw - 16)
            theme.text(p, 16, base, empty, f_empty, INK3)
        now = time.time()
        copied_note = tr("copied \u00b7 now {open_key}, then {reprice_key}", open_key=self.c.key("rightclick_key"), reprice_key=self.c.key("calcprice_key"))
        for i, ev in enumerate(lines):
            top = self.HEAD_H + 4 + i * self.ROW_H
            when = fmt_age(now - ev.at) if ev.at else ""
            draw_entry_row(
                p, self.c.icons, w, top, self.ROW_H, ev, when, removable=True, hovered=self.rows.part_for(ev), copied_note=copied_note
            )
        p.end()

    def hideEvent(self, _event: object) -> None:  # noqa: N802
        """Hide the item tooltip with the page.

        Args:
            _event (object): Hide event.

        Returns:
            None

        """
        self.rows.leave()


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
            return tr("Updating…")
        prices = self.c.prices
        if not prices.fetched_at:
            return tr("Not updated yet")
        when = clock(prices.fetched_at)
        return tr("Updated {time}", time=when) if when else tr("Updated")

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
        if age is not None and prices.fetched_at:
            tip = tr("poe.ninja prices for {league}, downloaded {age}.", league=prices.league, age=fmt_age(age))
        else:
            tip = tr("No prices downloaded yet.")
        if prices.fetch_failed:
            tip += " " + tr("The last download failed.")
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
        super().__init__(tr("Overview"))
        self.c = controller
        self.refresh_button = button(tr("Refresh prices"), on_click=lambda: controller.refresh_prices(force=True))
        self.refresh_button.setToolTip(tr("Download the latest prices from poe.ninja"))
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
        head.addWidget(Label(tr("Try a price"), size=13, weight=QFont.Weight.Medium))
        self.try_hint = Label("", size=12, color=INK3)
        head.addWidget(self.try_hint)
        col.addLayout(head)
        line = QHBoxLayout()
        line.setSpacing(8)
        line.addWidget(Label(tr("Listed at"), size=12.5, color=INK2))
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
            self.try_hint.setText(tr("Type any price to see what {key} would change it to.", key=self.c.key("calcprice_key")))
            self.recent.update()

    def _on_refreshing(self, busy: bool) -> None:  # noqa: FBT001
        """Show that prices are loading.

        Args:
            busy (bool): Loading state.

        Returns:
            None

        """
        self.refresh_button.setEnabled(not busy)
        self.refresh_button.setText(tr("Refreshing…") if busy else tr("Refresh prices"))

    def _on_prices(self) -> None:
        """Update the subtitle and the price tester after prices or settings change.

        Returns:
            None

        """
        prices = self.c.prices
        league = self.c.settings_manager.settings.currency.active_league
        age = prices.age_seconds()
        if not prices.has_prices:
            msg = tr("No prices for {league} yet.", league=league)
            if prices.fetch_failed:
                msg += " " + tr("Couldn't reach poe.ninja.")
            self.subtitle.setText(msg)
            self.subtitle.set_color(AMBER if prices.fetch_failed else INK3)
        elif prices.fetch_failed or prices.is_old():
            if prices.fetch_failed:
                self.subtitle.setText(tr("Couldn't reach poe.ninja, so these {league} prices are from {age}.", league=league, age=fmt_age(age)))
            else:
                self.subtitle.setText(tr("Heads up: these {league} prices are from {age}.", league=league, age=fmt_age(age)))
            self.subtitle.set_color(AMBER)
        else:
            self.subtitle.setText(tr("{league} prices from poe.ninja.", league=league))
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
            self.try_result.show_message(tr("Pick a currency"))
        elif not self.c.prices.has_prices:
            self.try_result.show_message(tr("Waiting for prices\u2026"))
        elif cur not in self.c.prices.currencies:
            self.try_result.show_message(tr("No price for {currency} yet", currency=short_name(cur)))
        else:
            rp = self.c.preview_outcome(price, cur)
            priced = [cid for cid in self.c.ladder() if cid in self.c.prices.currencies]
            if isinstance(rp, logic.FloorStop):
                self.try_result.show_message(tr("Can't go lower: your floor is {floor} {currency}", floor=rp.floor, currency=short_name(rp.currency)))
            elif rp is None and priced and cur == priced[-1]:
                self.try_result.show_message(tr("Can't go lower: {currency} is your cheapest currency", currency=short_name(cur)))
            elif rp is None:
                max_cut = self.c.settings_manager.settings.logic.max_actual_discount
                self.try_result.show_message(tr("Can't go lower within your {cut}% largest cut", cut=max_cut))
            else:
                self.try_result.show_price(rp.price, rp.currency or cur, rp.cut_percent)


__all__ = ["LadderView", "OverviewPage", "RecentView", "TryResult", "UpdatedLabel"]
