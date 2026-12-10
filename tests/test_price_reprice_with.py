"""Tests for `logic.reprice_with`, the one pricing call F3 and the window's previews share."""

import pytest

from poemarcut import logic, settings

# Values in divines, as in test_price_floor.py: 1 divine = 5.14 chaos = 538 exalted.
VALUES = {"divine": 1.0, "chaos": 0.1947, "exalted": 0.001858}
CURRENCIES = ["divine", "chaos", "exalted"]


def rate(*, from_currency: str, to_currency: str) -> float:
    return VALUES[from_currency] / VALUES[to_currency]


class _Recorder:
    """Pricing settings that remember which fields were read."""

    def __init__(self, pricing: settings.PricingSettings) -> None:
        self._pricing = pricing
        self.read: set[str] = set()

    def __getattr__(self, name: str) -> object:
        self.read.add(name)
        return getattr(self._pricing, name)


def test_every_pricing_setting_reaches_the_price() -> None:
    """A new Pricing setting must be passed on here, or F3 and "Try a price" would ignore it alike."""
    recorder = _Recorder(settings.PricingSettings())

    logic.reprice_with(recorder, price=100, currency="chaos", currencies=CURRENCIES, rate=rate)  # type: ignore[arg-type]

    assert recorder.read == set(settings.PricingSettings.model_fields)


def test_matches_choose_reprice_with_every_setting_on() -> None:
    pricing = settings.LogicSettings(
        discount_percent=12,
        max_actual_discount=40,
        switch_currency_above=30,
        minimum_discount=3,
        minimum_discount_currency="exalted",
        price_floor=20,
        price_floor_currency="exalted",
        price_endings="charm",
    )
    for price in (1, 2, 5, 19, 20, 21, 99, 100, 101, 480, 1000):
        for cur in [*CURRENCIES, None, "vaal"]:
            expected = logic.choose_reprice(
                price=price,
                currency=cur if cur in CURRENCIES else None,
                currencies=CURRENCIES,
                discount_percent=12,
                max_actual_discount=40,
                switch_currency_above=30,
                minimum_discount=3,
                minimum_discount_currency="exalted",
                price_endings="charm",
                price_floor=20,
                price_floor_currency="exalted",
                get_exchange_rate=rate,
            )
            got = logic.reprice_with(pricing, price=price, currency=cur, currencies=CURRENCIES, rate=rate)
            assert got == expected, (price, cur)


def test_minimum_and_floor_can_be_left_out() -> None:
    pricing = settings.LogicSettings(minimum_discount=50, minimum_discount_currency="exalted", price_floor=95, price_floor_currency="exalted")

    with_both = logic.reprice_with(pricing, price=100, currency="exalted", currencies=CURRENCIES, rate=rate)
    without = logic.reprice_with(pricing, price=100, currency="exalted", currencies=CURRENCIES, rate=rate, use_minimum=False, use_floor=False)

    assert with_both == logic.Reprice(price=95, currency="exalted", cut_percent=pytest.approx(5.0))  # floor wins over the minimum
    assert without == logic.Reprice(price=90, currency="exalted", cut_percent=pytest.approx(10.0))


def test_a_currency_outside_the_list_is_only_cut_in_place() -> None:
    pricing = settings.LogicSettings()

    result = logic.reprice_with(pricing, price=1, currency="divine", currencies=["chaos", "exalted"], rate=rate)

    assert result is None  # 1 divine can't go lower without converting, and divine isn't allowed


def test_missing_rates_still_cut_in_the_same_currency() -> None:
    def no_rates(**_kwargs: str) -> float:
        raise LookupError

    result = logic.reprice_with(settings.LogicSettings(), price=20, currency="chaos", currencies=CURRENCIES, rate=no_rates)

    assert result == logic.Reprice(price=18, currency="chaos", cut_percent=pytest.approx(10.0))
