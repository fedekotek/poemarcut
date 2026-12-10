"""The window's pages: Overview, Pricing, Currencies, Hotkeys and Window."""

import logging
import time
from collections.abc import Callable

from PyQt6.QtCore import QPointF, QRectF, Qt, QUrl
from PyQt6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
)
from PyQt6.QtWidgets import (
    QDoubleSpinBox,
    QHBoxLayout,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from poemarcut import __version__, keyboard, paths, startup, update
from poemarcut.keyboard import HotkeyEvent, currency_name
from poemarcut.ui import theme
from poemarcut.ui.controller import Controller
from poemarcut.ui.fmt import MINUS, fmt_age, fmt_amount, short_name
from poemarcut.ui.theme import AMBER, DANGER, INK, INK2, INK3, font, hline
from poemarcut.ui.widgets import (
    ChevronCombo,
    CurrencyCombo,
    HotkeyField,
    Label,
    Panel,
    Segmented,
    Toggle,
    button,
    draw_keycap,
    draw_orb,
    merchant_currency_ids,
    spin_box,
)

logger = logging.getLogger(__name__)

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

    def finish(self) -> None:
        """Push content to the top.

        Returns:
            None

        """
        self.body.addStretch(1)


# ----- Overview -------------------------------------------------------------------------------------


class LadderView(QWidget):
    """The user's currencies, most valuable first, with what F3 turns a price of 1 into."""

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
        self._relayout()

    def _relayout(self) -> None:
        """Resize to the number of currencies and repaint.

        Returns:
            None

        """
        self.setFixedHeight(max(1, len(self.c.ladder())) * self.ROW_H)
        self.update()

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
        for i, cid in enumerate(ladder):
            ry = i * self.ROW_H
            cy = ry + self.ROW_H / 2
            if cid == highlight:
                band = QPainterPath()
                band.addRoundedRect(QRectF(6, ry + 5, w - 12, self.ROW_H - 10), 7, 7)
                p.fillPath(band, QColor(255, 255, 255, 10))
            if i:
                hline(p, 16, w, ry)
            theme.text(p, 18, cy + 4.5, f"{i + 1}", font(12, tnum=True), INK3)
            draw_orb(p, self.c.icons, cid, 46, cy, 26)
            nw = theme.text(p, 68, cy + 5, currency_name(cid), font(13.5, QFont.Weight.Medium), INK)
            if prices.is_low_volume(cid):
                theme.tag(p, 68 + nw + 8, cy, "Low volume", AMBER)
            if cid not in prices.currencies:
                theme.text(p, w - 18, cy + 4.5, "No price", font(12.5), INK3, "r")
                continue
            rp = self.c.preview(1, cid)
            if rp is None or rp.currency is None:
                theme.text(p, w - 18, cy + 4.5, "Nothing lower", font(12.5), INK3, "r")
                continue
            theme.text(p, w - 18, cy + 4.5, f"{MINUS}{rp.cut_percent:.0f}%", font(12, tnum=True), INK3, "r")
            unit_l = w - 150
            theme.text(p, unit_l, cy + 5, short_name(rp.currency), font(13), INK2)
            draw_orb(p, self.c.icons, rp.currency, unit_l - 12, cy, 18)
            num_r = unit_l - 25
            theme.text(p, num_r, cy + 5, str(rp.price), font(13.5, QFont.Weight.Medium, tnum=True), INK, "r")
            ax = num_r - 44
            p.setPen(QPen(QColor(255, 255, 255, 45), 1.2, cap=Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(ax, cy), QPointF(ax + 13, cy))
            p.drawLine(QPointF(ax + 9, cy - 3.5), QPointF(ax + 13, cy))
            p.drawLine(QPointF(ax + 9, cy + 3.5), QPointF(ax + 13, cy))
        if not ladder:
            theme.text(p, 18, self.ROW_H / 2 + 4.5, "Add currencies in the Currencies tab.", font(12.5), INK3)
        p.end()


class RecentView(QWidget):
    """The last copied item and recent reprices."""

    ROW_H = 30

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
        controller.event_received.connect(lambda _e: self._relayout())
        controller.icons.icon_ready.connect(lambda _id: self.update())
        self._relayout()

    def _lines(self) -> list[HotkeyEvent]:
        """Return the events to show: a pending copy first, then reprices.

        Returns:
            list[HotkeyEvent]: Events.

        """
        lines = list(self.c.recent)[:4]
        if self.c.last_copied is not None:
            lines = [self.c.last_copied, *lines[:3]]
        return lines

    def _relayout(self) -> None:
        """Resize to the number of lines and repaint.

        Returns:
            None

        """
        self.setFixedHeight(40 + max(1, len(self._lines())) * self.ROW_H + 8)
        self.update()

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
        x = w - 16
        for key in reversed(("F1", "F2", "F3")):
            f = font(11, QFont.Weight.Medium, track=0)
            p.setFont(f)
            kw = max(26.0, p.fontMetrics().horizontalAdvance(key) + 14.0)
            x -= kw
            draw_keycap(p, x, 9, key)
            x -= 6
        hline(p, 16, w, 40)
        lines = self._lines()
        if not lines:
            theme.text(
                p, 16, 40 + self.ROW_H / 2 + 5, "Hover an item in your shop and press F1, F2, F3. Reprices show up here.", font(12.5), INK3
            )
        now = time.time()
        for i, ev in enumerate(lines):
            cy = 40 + i * self.ROW_H + self.ROW_H / 2 + 4
            stamp = ev.at
            if ev.kind == "copied":
                draw_orb(p, self.c.icons, ev.old_currency or "", 24, cy, 16)
                tw = theme.text(p, 38, cy + 4.5, f"{ev.old_price} {short_name(ev.old_currency)}", font(12.5, QFont.Weight.Medium, tnum=True), INK)
                theme.text(p, 38 + tw + 8, cy + 4.5, "copied, waiting for F3", font(12.5), INK3)
            else:
                draw_orb(p, self.c.icons, ev.old_currency or "", 24, cy, 16)
                tw = theme.text(p, 38, cy + 4.5, f"{ev.old_price} {short_name(ev.old_currency)}", font(12.5, tnum=True), INK2)
                p.setPen(QPen(QColor(255, 255, 255, 45), 1.2, cap=Qt.PenCapStyle.RoundCap))
                ax = 38 + tw + 8
                p.drawLine(QPointF(ax, cy), QPointF(ax + 10, cy))
                p.drawLine(QPointF(ax + 7, cy - 3), QPointF(ax + 10, cy))
                p.drawLine(QPointF(ax + 7, cy + 3), QPointF(ax + 10, cy))
                draw_orb(p, self.c.icons, ev.new_currency or "", ax + 26, cy, 16)
                nw = theme.text(
                    p, ax + 38, cy + 4.5, f"{ev.new_price} {short_name(ev.new_currency)}", font(12.5, QFont.Weight.Medium, tnum=True), INK
                )
                if ev.cut_percent is not None:
                    theme.text(p, ax + 38 + nw + 8, cy + 4.5, f"{MINUS}{ev.cut_percent:.0f}%", font(12, tnum=True), INK3)
            if ev.item_name:
                name = p.fontMetrics().elidedText(ev.item_name, Qt.TextElideMode.ElideRight, 190)
                theme.text(p, w - 80, cy + 4.5, name, font(12), INK3, "r")
            if stamp:
                theme.text(p, w - 16, cy + 4.5, fmt_age(now - stamp), font(12, tnum=True), INK3, "r")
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
        self.header.addWidget(self.refresh_button, 0, Qt.AlignmentFlag.AlignTop)
        self.ladder = self.add(LadderView(controller))

        tester = Panel()
        self.try_price = spin_box(1, 1, 999999)
        self.try_price.setFixedWidth(84)
        self.try_currency = CurrencyCombo(controller.icons, controller.ladder())
        self.try_currency.setMinimumWidth(170)
        controls = QWidget()
        lay = QHBoxLayout(controls)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        lay.addWidget(self.try_price)
        lay.addWidget(self.try_currency)
        self.try_row = tester.add_row("Try a price", "", controls)
        self.try_row.hint.setVisible(True)
        self.add(tester)
        self.recent = self.add(RecentView(controller))
        self.finish()

        self.try_price.valueChanged.connect(self._update_try)
        self.try_currency.currentIndexChanged.connect(self._update_try)
        controller.prices_changed.connect(self._on_prices)
        controller.refreshing_changed.connect(self._on_refreshing)
        self._on_prices()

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
            self.subtitle.setText(f"What F3 turns a price of 1 into, with {league} prices from {fmt_age(age)}.")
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
            self.try_row.hint.setText("Pick a currency.")
            return
        rp = self.c.preview(price, cur) if self.c.prices.has_prices else None
        if not self.c.prices.has_prices:
            self.try_row.hint.setText("Waiting for prices…")
        elif rp is None:
            self.try_row.hint.setText(f"F3 can't lower {price} {short_name(cur)} within your max cut.")
        else:
            self.try_row.hint.setText(
                f"F3 makes it {rp.price} {short_name(rp.currency or cur)} ({MINUS}{rp.cut_percent:.0f}%)."
            )


# ----- Pricing --------------------------------------------------------------------------------------

ENDING_HINTS = {
    "exact": "Uses the price closest to your cut, e.g. 100 \u2192 90.",
    "charm": "Then drops just below a round number if that costs at most 3% more, e.g. 90 \u2192 89, 1000 \u2192 999.",
    "round": "Then drops to a round number if that costs at most 3% more, e.g. 484 \u2192 480, 1080 \u2192 1050.",
}


class PricingPage(Page):
    """How big the cut is and when F3 switches currency."""

    def __init__(self, controller: Controller) -> None:  # noqa: PLR0915
        """Create the page.

        Args:
            controller (Controller): App state.

        Returns:
            None

        """
        super().__init__("Pricing", "How F3 works out the new price.")
        self.c = controller
        sm = controller.settings_manager
        lg = sm.settings.logic

        cut = Panel()
        self.discount = spin_box(lg.discount_percent, 1, 99, " %")
        self.switch_above = spin_box(lg.switch_currency_above, 1, 99, " %")
        self.max_cut = spin_box(lg.max_actual_discount, 1, 99, " %")
        cut.add_row("Discount", "The cut F3 aims for on each press.", self.discount)
        cut.add_row(
            "Switch currency above",
            "If the cut in the item's currency would be bigger, F3 moves to a cheaper currency in your list.",
            self.switch_above,
        )
        cut.add_row("Largest cut", "F3 never cuts more than this, except for the minimum discount.", self.max_cut)
        self.min_amount = spin_box(lg.minimum_discount or 0, 0, 100000, special="Off")
        self.min_currency = CurrencyCombo(controller.icons, merchant_currency_ids(), lg.minimum_discount_currency)
        self.min_currency.setMinimumWidth(170)
        min_controls = QWidget()
        mlay = QHBoxLayout(min_controls)
        mlay.setContentsMargins(0, 0, 0, 0)
        mlay.setSpacing(8)
        mlay.addWidget(self.min_amount)
        mlay.addWidget(self.min_currency)
        cut.add_row("Minimum discount", "Always take off at least this much.", min_controls)
        self.add(cut)

        endings = Panel()
        self.endings = Segmented([("exact", "Exact"), ("charm", "Charm …9"), ("round", "Round")], lg.price_endings)
        self.endings_row = endings.add_row("Price endings", ENDING_HINTS[lg.price_endings], self.endings)
        self.add(endings)

        confirm = Panel()
        self.enter_toggle = Toggle(checked=lg.enter_after_calcprice)
        confirm.add_row("Confirm with F3", "Press Enter after pasting, so F4 isn't needed.", self.enter_toggle)
        self.delay = QDoubleSpinBox()
        self.delay.setRange(0.1, 5.0)
        self.delay.setSingleStep(0.05)
        self.delay.setDecimals(2)
        self.delay.setSuffix(" s")
        self.delay.setValue(lg.price_delay)
        self.delay.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        self.delay.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.delay.setFont(font(13, tnum=True))
        self.delay.setFixedWidth(92)
        self.delay.setKeyboardTracking(False)
        confirm.add_row("Paste delay", "Wait before pasting. Raise it if prices sometimes don't paste.", self.delay)
        self.add(confirm)
        self.finish()

        def save(**changes: object) -> None:
            try:
                sm.update("logic", **changes)
            except ValueError:
                logger.warning("Invalid pricing setting: %s", changes)

        self.discount.valueChanged.connect(lambda v: save(discount_percent=v))
        self.switch_above.valueChanged.connect(lambda v: save(switch_currency_above=v))
        self.max_cut.valueChanged.connect(lambda v: save(max_actual_discount=v))
        self.min_amount.valueChanged.connect(lambda v: save(minimum_discount=v or None))
        self.min_currency.currentIndexChanged.connect(
            lambda _i: save(minimum_discount_currency=self.min_currency.current_currency() or "chaos")
        )
        self.endings.changed.connect(self._on_endings)
        self.enter_toggle.toggled.connect(lambda v: save(enter_after_calcprice=v))
        self.delay.valueChanged.connect(lambda v: save(price_delay=round(v, 2)))
        self._save = save

    def _on_endings(self, value: str) -> None:
        """Save the price ending style and update its hint.

        Args:
            value (str): "exact", "charm" or "round".

        Returns:
            None

        """
        self.endings_row.hint.setText(ENDING_HINTS[value])
        self._save(price_endings=value)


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
            theme.text(p, 18, cy + 4.5, f"{i + 1}", font(12, tnum=True), INK3)
            draw_orb(p, self.c.icons, cid, 46, cy, 26)
            nw = theme.text(p, 68, cy + 5, currency_name(cid), font(13.5, QFont.Weight.Medium), INK)
            if prices.is_low_volume(cid):
                theme.tag(p, 68 + nw + 8, cy, "Low volume", AMBER)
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
            "Currencies", "Sorted by live price, most valuable first. F3 can convert down this list."
        )
        self.c = controller
        sm = controller.settings_manager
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
        league.add_row("League", "Prices come from poe.ninja.", lcontrols)
        self.autoupdate = Toggle(checked=sm.settings.currency.autoupdate)
        league.add_row("Update prices automatically", "Download new prices when they're over an hour old.", self.autoupdate)
        self.add(league)
        self.finish()

        self.add_combo.currentIndexChanged.connect(self._update_add_hint)
        self.league_combo.currentIndexChanged.connect(self._on_league)
        self.autoupdate.toggled.connect(lambda v: sm.update("currency", autoupdate=v))
        controller.prices_changed.connect(self._refresh)
        controller.leagues_changed.connect(lambda _l: self._fill_leagues())
        self._fill_leagues()
        self._refresh()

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
            self.c.settings_manager.update("currency", active_league=league)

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
            self.add_row.hint.setText("No live price for this currency, so F3 can't convert into it.")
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
            effect = f" F3 wouldn't use it at price 1: {short_name(above)} still goes to {rp.price} {short_name(rp.currency)}."
        else:
            effect = ""
        low = " Few trades, so its rate is less reliable." if self.c.prices.is_low_volume(new) else ""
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
    ("enter_key", "Confirm", "Presses Enter. Only needed if “Confirm with F3” is off."),
    ("stop_key", "Pause hotkeys", "Turns the hotkeys off until you turn them back on."),
)


class HotkeysPage(Page):
    """Key bindings."""

    def __init__(self, controller: Controller) -> None:
        """Create the page.

        Args:
            controller (Controller): App state.

        Returns:
            None

        """
        super().__init__("Hotkeys", "Hover an item in your shop, then press them in order. Click a key to change it.")
        sm = controller.settings_manager
        keys = Panel()
        self.fields: dict[str, HotkeyField] = {}
        for name, label, hint in HOTKEYS:
            field = HotkeyField(getattr(sm.settings.keys, name))
            field.captured.connect(lambda value, n=name: self._save(sm, n, value))
            keys.add_row(label, hint, field)
            self.fields[name] = field
        self.add(keys)
        note = Label(
            "Each key does one thing in the game, as GGG's third-party rules require, so copy, open and reprice stay separate.",
            size=12,
            color=INK3,
        )
        note.setWordWrap(True)
        note.setContentsMargins(4, 0, 4, 0)
        self.add(note)
        self.finish()
        sm.settings_changed.connect(self._on_setting)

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
        clash = next((n for n, v in keys.items() if v == value and n != name), None)
        if clash is not None:
            self.subtitle.setText(f"{value.upper()} is already used. Pick another key.")
            self.subtitle.set_color(DANGER)
            self.fields[name].set_key(keys[name])
            return
        self.subtitle.setText("Hover an item in your shop, then press them in order. Click a key to change it.")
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


# ----- Window ---------------------------------------------------------------------------------------


class WindowPage(Page):
    """Window behaviour and app info."""

    def __init__(self, controller: Controller) -> None:
        """Create the page.

        Args:
            controller (Controller): App state.

        Returns:
            None

        """
        super().__init__("Window", "How PoEMarcut behaves on your desktop.")
        sm = controller.settings_manager
        g = sm.settings.gui
        behaviour = Panel()
        self.on_top = Toggle(checked=g.always_on_top)
        self.to_tray = Toggle(checked=g.minimize_to_tray)
        self.start_min = Toggle(checked=g.start_minimized)
        self.autostart = Toggle(checked=g.start_with_windows)
        self.toast = Toggle(checked=g.show_toast)
        behaviour.add_row("Always on top", "Keep this window above the game and other windows.", self.on_top)
        behaviour.add_row("Minimize to tray", "Hide in the system tray instead of the taskbar.", self.to_tray)
        behaviour.add_row("Start minimized", "Start hidden in the tray, with hotkeys on.", self.start_min)
        auto_hint = "Start PoEMarcut when you sign in to Windows."
        if not startup.is_supported():
            auto_hint = "Only available on Windows."
            self.autostart.setEnabled(False)
        behaviour.add_row("Start with Windows", auto_hint, self.autostart)
        behaviour.add_row("Pop-up after reprice", "Show the new price near the cursor for a moment.", self.toast)
        self.add(behaviour)

        about = Panel()
        self.version_row = about.add_row("Version", f"PoEMarcut {__version__}", None)
        self.update_button = button("Download update", primary=True, on_click=self._open_release)
        self.update_button.setVisible(False)
        self.version_row.layout().addWidget(self.update_button)  # type: ignore[union-attr]
        folder = button("Open folder", on_click=lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(paths.app_dir()))))
        about.add_row("Settings and log", str(paths.app_dir()), folder)
        self.add(about)
        self.finish()

        def save(**changes: object) -> None:
            sm.update("gui", **changes)

        self.on_top.toggled.connect(lambda v: save(always_on_top=v))
        self.to_tray.toggled.connect(lambda v: save(minimize_to_tray=v))
        self.start_min.toggled.connect(lambda v: save(start_minimized=v))
        self.toast.toggled.connect(lambda v: save(show_toast=v))
        self.autostart.toggled.connect(self._on_autostart)
        controller.update_available.connect(self._on_update)
        self._sm = sm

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

    def _on_update(self, version: str) -> None:
        """Show that a newer version is available.

        Args:
            version (str): Newer version.

        Returns:
            None

        """
        self.version_row.hint.setText(f"PoEMarcut {__version__}. Version {version} is available.")
        self.update_button.setVisible(True)

    @staticmethod
    def _open_release() -> None:
        """Open the latest release page.

        Returns:
            None

        """
        QDesktopServices.openUrl(QUrl(update.GITHUB_RELEASE_URL))


__all__ = [
    "CurrenciesPage",
    "HotkeysPage",
    "OverviewPage",
    "PricingPage",
    "WindowPage",
    "keyboard",
]
