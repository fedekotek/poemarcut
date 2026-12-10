import pytest

from poemarcut import item, logic

# Values in divines from poe.ninja (PoE2 "Runes of Aldur"), used as realistic exchange rates.
VALUES = {"divine": 1.0, "annul": 0.3968, "chaos": 0.1947, "vaal": 0.01881, "exalted": 0.001858}


def rate(*, from_currency: str, to_currency: str) -> float:
    return VALUES[from_currency] / VALUES[to_currency]


def reprice(  # noqa: PLR0913
    price: int,
    currency: str | None,
    currencies: list[str],
    *,
    discount: int = 10,
    switch_above: int = 25,
    max_cut: int = 50,
    minimum: int | None = None,
    minimum_currency: str | None = None,
) -> tuple[int, str | None] | None:
    result = logic.choose_reprice(
        price=price,
        currency=currency,
        currencies=currencies,
        discount_percent=discount,
        max_actual_discount=max_cut,
        switch_currency_above=switch_above,
        minimum_discount=minimum,
        minimum_discount_currency=minimum_currency,
        get_exchange_rate=rate,
    )
    return None if result is None else (result.price, result.currency)


def test_parse_int_price_valid() -> None:
    assert item.parse_int_price("1,234") == 1234
    assert item.parse_int_price("1.234") == 1234
    assert item.parse_int_price("42") == 42


def test_parse_int_price_invalid() -> None:
    with pytest.raises(ValueError, match=r"invalid literal|could not convert|invalid price|valid integer"):
        item.parse_int_price("abc")


def test_large_price_stays_in_its_currency() -> None:
    result = logic.choose_reprice(
        price=100,
        currency="chaos",
        currencies=["divine", "chaos", "exalted"],
        discount_percent=10,
        max_actual_discount=50,
        get_exchange_rate=rate,
    )
    assert result == logic.Reprice(price=90, currency="chaos", cut_percent=pytest.approx(10.0))


def test_tie_between_two_prices_takes_the_bigger_cut() -> None:
    # 15 * 0.9 = 13.5: 13 (-13.3%) and 14 (-6.7%) are equally far from 10%.
    assert reprice(15, "chaos", ["chaos"]) == (13, "chaos")


def test_price_one_converts_to_next_currency() -> None:
    currencies = ["divine", "chaos", "exalted"]
    assert reprice(1, "divine", currencies) == (4, "chaos")  # 1 div = 5.14 chaos; 5 would only cut 3%
    assert reprice(1, "chaos", currencies) == (94, "exalted")


def test_too_big_cut_converts_to_the_closest_cheaper_currency() -> None:
    # 2 div -> 1 div would cut 50%, above the 25% switch threshold. 9 chaos cuts 12%.
    assert reprice(2, "divine", ["divine", "chaos", "exalted"]) == (9, "chaos")


def test_currency_list_order_does_not_matter() -> None:
    assert reprice(2, "divine", ["exalted", "chaos", "divine"]) == (9, "chaos")


def test_most_valuable_currency_that_fits_wins() -> None:
    currencies = ["divine", "annul", "chaos", "vaal", "exalted"]
    # Annulment can cut 1 divine by 21% (2 annul), within range, so it beats Chaos and Vaal.
    assert reprice(1, "divine", currencies) == (2, "annul")
    # 1 annul -> 1 chaos (-51%) or 2 chaos (-2%) are both out of range, so it goes to Vaal.
    assert reprice(1, "annul", currencies) == (19, "vaal")
    assert reprice(1, "chaos", currencies) == (9, "vaal")
    assert reprice(1, "vaal", currencies) == (9, "exalted")


def test_lower_switch_threshold_prefers_closer_cut() -> None:
    currencies = ["divine", "annul", "chaos", "vaal", "exalted"]
    assert reprice(2, "divine", currencies, switch_above=15) == (9, "chaos")


def test_lowest_currency_at_one_cannot_go_lower() -> None:
    assert reprice(1, "exalted", ["divine", "chaos", "exalted"]) is None


def test_lowest_currency_falls_back_to_closest_cut_within_max() -> None:
    assert reprice(2, "exalted", ["chaos", "exalted"]) == (1, "exalted")  # -50%, the max
    assert reprice(2, "exalted", ["chaos", "exalted"], max_cut=40) is None


def test_unknown_currency_only_discounts_in_place() -> None:
    def no_rates(*, from_currency: str, to_currency: str) -> float:  # noqa: ARG001
        msg = "should not be called"
        raise AssertionError(msg)

    result = logic.choose_reprice(
        price=20,
        currency=None,
        currencies=["divine", "chaos"],
        discount_percent=10,
        max_actual_discount=50,
        get_exchange_rate=no_rates,
    )
    assert result == logic.Reprice(price=18, currency=None, cut_percent=pytest.approx(10.0))
    assert reprice(1, None, ["divine", "chaos"]) is None


def test_currency_missing_from_list_is_not_converted() -> None:
    assert reprice(1, "regal", ["divine", "chaos"]) is None


def test_failed_rate_lookup_skips_that_currency() -> None:
    def partial_rates(*, from_currency: str, to_currency: str) -> float:
        if to_currency == "chaos":
            raise LookupError(to_currency)
        return rate(from_currency=from_currency, to_currency=to_currency)

    result = logic.choose_reprice(
        price=1,
        currency="divine",
        currencies=["divine", "chaos", "exalted"],
        discount_percent=10,
        max_actual_discount=50,
        get_exchange_rate=partial_rates,
    )
    assert result is not None
    assert result.currency == "exalted"


def test_minimum_discount_applies_when_larger_than_percent() -> None:
    assert reprice(11, "chaos", ["chaos"], minimum=10, minimum_currency="chaos") == (1, "chaos")


def test_minimum_discount_overrides_max_cut() -> None:
    assert reprice(3, "chaos", ["chaos"], max_cut=10, minimum=2, minimum_currency="chaos") == (1, "chaos")


def test_minimum_discount_floors_low_prices_at_one() -> None:
    assert reprice(4, "chaos", ["chaos"], minimum=10, minimum_currency="chaos") == (1, "chaos")


def test_percentage_wins_over_smaller_minimum() -> None:
    # 10 chaos is about 0.2 divine, less than the 10% cut of 18 divine.
    assert reprice(18, "divine", ["divine", "chaos"], minimum=10, minimum_currency="chaos") == (16, "divine")


def test_minimum_discount_in_cheaper_currency_after_conversion() -> None:
    # 1 divine = 538 exalted: 10% is 54 exalted, more than the 20 exalted minimum.
    assert reprice(1, "divine", ["divine", "exalted"], minimum=20, minimum_currency="exalted") == (484, "exalted")
    # A 100 exalted minimum is bigger than 10%, so it decides the price.
    assert reprice(1, "divine", ["divine", "exalted"], minimum=100, minimum_currency="exalted") == (438, "exalted")


def test_acceptable_cut_range() -> None:
    assert logic.acceptable_cut_range(10, 25, 50) == (5.0, 25.0)
    assert logic.acceptable_cut_range(10, 25, 20) == (5.0, 20.0)
    assert logic.acceptable_cut_range(10, 2, 50) == (5.0, 5.0)


def test_rejects_non_positive_price() -> None:
    with pytest.raises(ValueError, match="price must be > 0"):
        reprice(0, "chaos", ["chaos"])
