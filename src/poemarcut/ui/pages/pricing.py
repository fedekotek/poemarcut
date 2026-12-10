"""The Pricing page: how big each cut is, when the reprice key switches currency, price endings and limits."""

import logging

from PyQt6.QtWidgets import QHBoxLayout, QWidget

from poemarcut import logic, settings
from poemarcut.keyboard import currency_name
from poemarcut.ui.controller import Controller
from poemarcut.ui.fmt import fmt_amount, short_name
from poemarcut.ui.pages.base import Page
from poemarcut.ui.widgets import (
    CurrencyCombo,
    Panel,
    Segmented,
    Toggle,
    merchant_currency_ids,
    spin_box,
)

logger = logging.getLogger(__name__)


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


__all__ = ["DEFAULT_FLOOR", "ENDING_SAMPLES", "PricingPage", "ending_hint"]
