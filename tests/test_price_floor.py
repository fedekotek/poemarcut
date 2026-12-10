"""Tests for the price floor in `logic.choose_reprice`: F3 never cuts below it and says so instead."""

import pytest

from poemarcut import logic

# Values in divines from poe.ninja (PoE2 "Runes of Aldur"), as in test_price_logic.py:
# 1 divine = 5.14 chaos = 538 exalted, 1 chaos = 104.8 exalted.
VALUES = {"divine": 1.0, "annul": 0.3968, "chaos": 0.1947, "vaal": 0.01881, "exalted": 0.001858}


def rate(*, from_currency: str, to_currency: str) -> float:
    return VALUES[from_currency] / VALUES[to_currency]


def reprice(  # noqa: PLR0913
    price: int,
    currency: str | None,
    currencies: list[str],
    *,
    floor: int | None,
    floor_currency: str | None = "exalted",
    minimum: int | None = None,
    minimum_currency: str | None = None,
    endings: str = "exact",
) -> logic.Reprice | logic.FloorStop | None:
    return logic.choose_reprice(
        price=price,
        currency=currency,
        currencies=currencies,
        discount_percent=10,
        max_actual_discount=50,
        switch_currency_above=25,
        minimum_discount=minimum,
        minimum_discount_currency=minimum_currency,
        price_endings=endings,
        price_floor=floor,
        price_floor_currency=floor_currency,
        get_exchange_rate=rate,
    )


def price_of(result: logic.Reprice | logic.FloorStop | None) -> tuple[int, str | None]:
    assert isinstance(result, logic.Reprice), result
    return result.price, result.currency


def test_floor_off_changes_nothing() -> None:
    currencies = ["divine", "chaos", "exalted"]
    for price in range(1, 120):
        for cur in currencies:
            without = logic.choose_reprice(
                price=price,
                currency=cur,
                currencies=currencies,
                discount_percent=10,
                max_actual_discount=50,
                switch_currency_above=25,
                get_exchange_rate=rate,
            )
            assert reprice(price, cur, currencies, floor=None) == without, (price, cur)


def test_price_above_the_floor_is_cut_as_usual() -> None:
    assert price_of(reprice(100, "chaos", ["chaos"], floor=50, floor_currency="chaos")) == (90, "chaos")


def test_cut_below_the_floor_is_clamped_to_it() -> None:
    result = reprice(100, "chaos", ["chaos"], floor=95, floor_currency="chaos")
    assert result == logic.Reprice(price=95, currency="chaos", cut_percent=pytest.approx(5.0))


def test_floor_in_another_currency() -> None:
    # 1 chaos = 104.8 exalted: 110 exalted would drop to 99, under the floor, so it stops at 105.
    result = reprice(110, "exalted", ["chaos", "exalted"], floor=1, floor_currency="chaos")
    assert result == logic.Reprice(price=105, currency="exalted", cut_percent=pytest.approx(5 / 110 * 100))
    # The item's own price is cut as usual while the new price stays above the floor.
    assert price_of(reprice(2, "divine", ["divine", "chaos"], floor=1, floor_currency="chaos")) == (9, "chaos")


def test_at_the_floor_stops_and_says_why() -> None:
    stop = logic.FloorStop(floor=5, currency="exalted")
    assert reprice(5, "exalted", ["chaos", "exalted"], floor=5) == stop
    assert reprice(3, "exalted", ["chaos", "exalted"], floor=5) == stop  # already below it


def test_at_a_floor_in_another_currency() -> None:
    # 1 divine = 538.2 exalted, so 538 exalted is already under a 1 divine floor.
    assert reprice(538, "exalted", ["divine", "exalted"], floor=1, floor_currency="divine") == logic.FloorStop(1, "divine")


def test_floor_beats_lowest_currency() -> None:
    # Without a floor this is None (nothing cheaper than 1 exalted); the floor is the better reason.
    assert reprice(1, "exalted", ["chaos", "exalted"], floor=None) is None
    assert reprice(1, "exalted", ["chaos", "exalted"], floor=1) == logic.FloorStop(1, "exalted")


@pytest.mark.parametrize("error", [1e-9, -1e-9])
def test_floor_allows_for_rounding_in_exchange_rates(error: float) -> None:
    def almost_eight(*, from_currency: str, to_currency: str) -> float:
        assert (from_currency, to_currency) == ("chaos", "exalted")
        return 8.0 * (1.0 + error)

    def f3(price: int) -> logic.Reprice | logic.FloorStop | None:
        return logic.choose_reprice(
            price=price,
            currency="exalted",
            currencies=["exalted"],
            discount_percent=10,
            max_actual_discount=50,
            price_floor=5,
            price_floor_currency="chaos",
            get_exchange_rate=almost_eight,
        )

    # 5 chaos is 40 exalted, give or take float error.
    assert f3(40) == logic.FloorStop(5, "chaos")
    assert price_of(f3(41)) == (40, "exalted")


def test_no_whole_price_between_floor_and_price_is_at_the_floor() -> None:
    def thirty(*, from_currency: str, to_currency: str) -> float:
        assert (from_currency, to_currency) == ("divine", "chaos")
        return 30.4

    # 31 chaos is above a 1 divine (30.4 chaos) floor, but no whole price fits in between.
    result = logic.choose_reprice(
        price=31,
        currency="chaos",
        currencies=["chaos"],
        discount_percent=10,
        max_actual_discount=50,
        price_floor=1,
        price_floor_currency="divine",
        get_exchange_rate=thirty,
    )
    assert result == logic.FloorStop(1, "divine")


def test_clamp_moves_to_a_cheaper_currency_when_its_own_has_no_room() -> None:
    # 500 exalted is 4.77 chaos: 5 chaos -> 4 chaos is under it, and 5 chaos can't drop to a whole
    # chaos price above it, but 500 exalted fits below 5 chaos (524 exalted).
    assert price_of(reprice(5, "chaos", ["chaos", "exalted"], floor=500)) == (500, "exalted")
    assert reprice(5, "chaos", ["chaos"], floor=500) == logic.FloorStop(500, "exalted")


def test_unknown_currency_ignores_the_floor() -> None:
    def no_rates(*, from_currency: str, to_currency: str) -> float:  # noqa: ARG001
        msg = "should not be called"
        raise AssertionError(msg)

    result = logic.choose_reprice(
        price=20,
        currency=None,
        currencies=["divine", "chaos"],
        discount_percent=10,
        max_actual_discount=50,
        price_floor=50,
        price_floor_currency="chaos",
        get_exchange_rate=no_rates,
    )
    assert result == logic.Reprice(price=18, currency=None, cut_percent=pytest.approx(10.0))


def test_floor_without_an_exchange_rate_is_ignored() -> None:
    # No price for Mirror, so the floor can't be converted and F3 cuts as usual.
    assert price_of(reprice(100, "chaos", ["chaos"], floor=1, floor_currency="mirror")) == (90, "chaos")


def test_floor_wins_over_the_minimum_discount() -> None:
    assert price_of(reprice(100, "chaos", ["chaos"], floor=None, minimum=50, minimum_currency="chaos")) == (50, "chaos")
    assert price_of(reprice(100, "chaos", ["chaos"], floor=80, floor_currency="chaos", minimum=50, minimum_currency="chaos")) == (80, "chaos")


def test_floor_wins_over_price_endings() -> None:
    assert price_of(reprice(100, "chaos", ["chaos"], floor=None, endings="charm")) == (89, "chaos")
    assert price_of(reprice(100, "chaos", ["chaos"], floor=90, floor_currency="chaos", endings="charm")) == (90, "chaos")


def test_never_below_the_floor_and_never_up() -> None:
    currencies = ["chaos", "exalted"]
    for price in range(1, 300):
        for cur in currencies:
            result = reprice(price, cur, currencies, floor=30)
            if not isinstance(result, logic.Reprice):
                continue
            in_exalted = result.price * rate(from_currency=str(result.currency), to_currency="exalted")
            now = price * rate(from_currency=cur, to_currency="exalted")
            assert 30 - 1e-6 <= in_exalted < now, (price, cur, result)


def test_pressing_f3_again_and_again_stops_exactly_at_the_floor() -> None:
    price, cur = 1, "chaos"
    for _ in range(50):
        result = reprice(price, cur, ["chaos", "exalted"], floor=50)
        if isinstance(result, logic.FloorStop):
            break
        price, cur = price_of(result)
    assert (price, cur) == (50, "exalted")
    assert result == logic.FloorStop(50, "exalted")
