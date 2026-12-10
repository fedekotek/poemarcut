"""The Currencies page: the league, and which currencies the reprice key may switch between."""

from collections.abc import Callable

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QFont, QMouseEvent, QPainter, QPaintEvent, QPen
from PyQt6.QtWidgets import QSizePolicy, QWidget

from poemarcut.i18n import tr
from poemarcut.keyboard import currency_name
from poemarcut.ui import theme
from poemarcut.ui.controller import Controller
from poemarcut.ui.fmt import fmt_amount, short_name
from poemarcut.ui.pages.base import Page
from poemarcut.ui.theme import AMBER, INK, INK3, font, hline
from poemarcut.ui.widgets import (
    ChevronCombo,
    CurrencyCombo,
    Panel,
    Toggle,
    button,
    controls,
    draw_orb,
    merchant_currency_ids,
)


class CurrencyListView(QWidget):
    """The user's currencies, most valuable first, with live value and a remove button."""

    ROW_H = 50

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
                theme.tag(p, 52 + nw + 8, cy, tr("Low volume"), AMBER)
            per = self.c.value_in(cid)
            if per is None:
                value_text = tr("No price")
            elif cid == "divine":
                value_text = tr("1 divine")
            else:
                value_text = tr("{amount} per divine", amount=fmt_amount(per))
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
            tr("Currencies"),
            tr(
                "{key} only switches between the currencies on this list, most valuable first. Items priced in anything else are lowered in their own currency.",
                key=controller.key("calcprice_key"),
            ),
        )
        self.c = controller
        sm = controller.settings_manager

        self.section(tr("League"))
        league = Panel()
        self.league_combo = ChevronCombo()
        self.league_combo.setFont(font(13))
        self.league_combo.setMinimumWidth(180)
        refresh = button(tr("Refresh"), on_click=lambda: (controller.refresh_leagues(), controller.refresh_prices(force=True)))
        league.add_row(tr("League"), tr("Prices and the order below come from poe.ninja for this league."), controls(self.league_combo, refresh))
        self.autoupdate = Toggle(checked=sm.settings.currency.autoupdate)
        league.add_row(tr("Update prices automatically"), tr("Download new prices when they're over an hour old."), self.autoupdate)
        self.per_league = Toggle(checked=sm.settings.currency.separate_league_settings)
        self.per_league_row = league.add_row(
            tr("Separate settings for each league"),
            tr("Each league keeps its own Pricing settings and currency list, and switching league brings them back."),
            self.per_league,
        )
        self.league_panel = self.add(league)

        self.section(tr("Your currencies"))
        self.list_view = self.add(CurrencyListView(controller, self._remove))

        adder = Panel()
        self.add_combo = CurrencyCombo(controller.icons, [])
        self.add_combo.setMinimumWidth(220)
        self.add_button = button(tr("Add"), on_click=self._add)
        self.add_row = adder.add_row(tr("Add a currency"), "", controls(self.add_combo, self.add_button))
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
            self.c.notify.emit(tr("Using your {league} pricing and currencies.", league=league), "ok")
        else:
            self.c.notify.emit(tr("{league} starts with your current pricing and currencies.", league=league), "ok")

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
            self.add_row.hint.setText(tr("Every merchant currency is already in your list."))
            return
        if new not in self.c.prices.currencies:
            self.add_row.hint.setText(tr("No live price for this currency, so {key} can't convert into it.", key=self.c.key("calcprice_key")))
            return
        trial = [*self.c.ladder(), new]
        trial.sort(key=lambda c: -(self.c.prices.currencies[c].value if c in self.c.prices.currencies else 0))
        pos = trial.index(new)
        above = trial[pos - 1] if pos > 0 else None
        below = trial[pos + 1] if pos + 1 < len(trial) else None
        if above and below:
            where = tr("Goes between {above} and {below}.", above=short_name(above), below=short_name(below))
        elif above:
            where = tr("Goes after {above}, as your cheapest currency.", above=short_name(above))
        else:
            where = tr("Goes first, as your most valuable currency.")
        if above is None:
            self.add_row.hint.setText(where)
            return
        rp = self.c.preview(1, above, trial)
        parts = [where]
        if rp is not None and rp.currency == new:
            parts.append(tr("At price 1, a {above} would become {price} {currency}.", above=short_name(above), price=rp.price, currency=short_name(new)))
        elif rp is not None:
            parts.append(
                tr(
                    "{key} wouldn't use it at price 1: {above} still goes to {price} {currency}.",
                    key=self.c.key("calcprice_key"),
                    above=short_name(above),
                    price=rp.price,
                    currency=short_name(rp.currency),
                )
            )
        if self.c.prices.is_low_volume(new):
            parts.append(tr("It barely trades, so its price is less reliable."))
        self.add_row.hint.setText(" ".join(parts))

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


__all__ = ["CurrenciesPage", "CurrencyListView"]
