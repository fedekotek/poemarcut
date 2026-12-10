"""Pure pricing logic used by the calculate-price hotkey.

Choosing the new price (discount and currency conversion) lives here so it can be
unit-tested independently of keyboard interactions and side effects.
"""

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

_EPS = 1e-9
_RATE_ERRORS = (LookupError, KeyError, ValueError, TypeError, ZeroDivisionError)


@dataclass(frozen=True)
class Reprice:
    """A new price chosen for an item.

    Attributes:
        price: Whole number of units to list the item at.
        currency: Currency of the new price (None when the item's currency is unknown).
        cut_percent: Real value the item loses, as a percent of its old price.

    """

    price: int
    currency: str | None
    cut_percent: float


@dataclass(frozen=True)
class _Option:
    """One possible new price in one currency."""

    rank: int  # 0 = the item's own currency, then cheaper currencies in value order
    price: int
    currency: str | None
    cut: float
    forced: bool  # the minimum discount pushed the price down to this
    value: float = 0.0  # the item's current price in this currency


def acceptable_cut_range(discount_percent: int, switch_currency_above: int, max_actual_discount: int) -> tuple[float, float]:
    """Return the range of cuts F3 accepts in a currency before looking at cheaper ones.

    Args:
        discount_percent: The cut the user asked for, in percent.
        switch_currency_above: Cut above which a cheaper currency is tried, in percent.
        max_actual_discount: The largest cut the user allows, in percent.

    Returns:
        tuple[float, float]: (lowest, highest) accepted cut in percent: from half the requested
        cut (smaller cuts barely move the price) up to the switch threshold, never above the maximum.

    """
    low = discount_percent / 2.0
    high = min(float(switch_currency_above), float(max_actual_discount))
    return low, max(high, low)


def _lower_currencies(
    currency: str,
    currencies: Sequence[str],
    get_exchange_rate: Callable[..., float],
) -> list[tuple[str, float]]:
    """List the currencies worth less than `currency`, most valuable first.

    Args:
        currency: The item's currency.
        currencies: Currencies the user lets F3 use.
        get_exchange_rate: Rate lookup taking `from_currency` and `to_currency` keywords.

    Returns:
        list[tuple[str, float]]: (currency, units of it per one `currency`), most valuable first.
        Currencies whose rate can't be looked up are left out.

    """
    lower: list[tuple[str, float]] = []
    for other in dict.fromkeys(currencies):
        if other == currency:
            continue
        try:
            rate = float(get_exchange_rate(from_currency=currency, to_currency=other))
        except _RATE_ERRORS:
            continue
        if rate > 1.0 + _EPS:
            lower.append((other, rate))
    lower.sort(key=lambda pair: pair[1])
    return lower


def _minimum_in_item_currency(
    currency: str | None,
    minimum_discount: int | None,
    minimum_discount_currency: str | None,
    get_exchange_rate: Callable[..., float],
) -> float:
    """Convert the configured minimum discount into units of the item's currency.

    Args:
        currency: The item's currency.
        minimum_discount: Minimum amount to take off, or None.
        minimum_discount_currency: Currency of `minimum_discount`.
        get_exchange_rate: Rate lookup taking `from_currency` and `to_currency` keywords.

    Returns:
        float: The minimum in the item's currency, or 0 when unset or it can't be converted.

    """
    if not minimum_discount or minimum_discount <= 0 or not minimum_discount_currency or currency is None:
        return 0.0
    if minimum_discount_currency == currency:
        return float(minimum_discount)
    try:
        return float(minimum_discount) * float(
            get_exchange_rate(from_currency=minimum_discount_currency, to_currency=currency),
        )
    except _RATE_ERRORS:
        return 0.0


ENDING_ALLOWANCE_PERCENT = 3.0
"""Most extra cut, in percentage points of the old price, that a charm or round ending may add."""


def ending_allowance(value: float) -> float:
    """Return how many units a charm or round ending may take off on top of the exact price.

    Args:
        value (float): The item's current price in the new price's currency.

    Returns:
        float: 3% of the current price, or 1 unit, whichever is larger.

    """
    return max(1.0, value * ENDING_ALLOWANCE_PERCENT / 100.0)


def charm_price(exact: int, allowance: float) -> int:
    """Return the price just below a round number, if one sits at or just below the exact price.

    The most significant round number is preferred: 100 -> 99 crosses the leftmost digit, which is
    where buyers notice the difference; 484 -> 479 only crosses the tens. The price only ever goes
    down, by at most `allowance` units.

    Args:
        exact (int): The price closest to the requested cut.
        allowance (float): Most units the ending may take off.

    Returns:
        int: The charm price (e.g. 89, 99, 479), or `exact` when none is close enough or it's under 10.

    """
    if exact < 10:  # noqa: PLR2004
        return exact
    step = 10 ** (len(str(exact)) - 1)
    while step >= 10:  # noqa: PLR2004
        threshold = exact // step * step
        if threshold - 1 >= exact - allowance - _EPS:
            return threshold - 1
        step //= 10
    return exact


def round_price(exact: int, allowance: float) -> int:
    """Return a round number at or just below the exact price (1000, 500, 480, 1050).

    Rounder numbers are preferred (multiples of 1000 over 500 over 100 over 50 over 10). The price
    only ever goes down, by at most `allowance` units.

    Args:
        exact (int): The price closest to the requested cut.
        allowance (float): Most units the ending may take off.

    Returns:
        int: The round price, or `exact` when none is close enough or it's under 10.

    """
    if exact < 10:  # noqa: PLR2004
        return exact
    for k in range(len(str(exact)) - 1, 0, -1):
        for step in (5 * 10**k, 10**k):
            rounded = exact // step * step
            if rounded >= 10 and rounded >= exact - allowance - _EPS:  # noqa: PLR2004
                return rounded
    return exact


def _options_in_currency(
    rank: int,
    currency: str | None,
    value: float,
    discount_percent: int,
    minimum_cut_units: float,
) -> list[_Option]:
    """Return the candidate whole-number prices in one currency.

    Args:
        rank: Position of this currency among the candidates.
        currency: The candidate currency.
        value: The item's current price expressed in this currency (may be fractional).
        discount_percent: The cut the user asked for, in percent.
        minimum_cut_units: Minimum amount to take off, in this currency.

    Returns:
        list[_Option]: The whole numbers either side of the target, each strictly cheaper than the
        current price. Empty when this currency can't express a lower price.

    """
    highest = math.ceil(value - _EPS) - 1  # must be strictly cheaper than now
    if highest < 1:
        return []
    target = value * (1.0 - discount_percent / 100.0)
    cap = math.floor(value - minimum_cut_units + _EPS) if minimum_cut_units > 0 else highest
    options: dict[int, bool] = {}  # price -> forced
    for n in (math.floor(target + _EPS), math.ceil(target - _EPS)):
        price = min(n, highest)
        forced = False
        if price > cap:
            price, forced = max(cap, 1), True
        if price < 1:
            continue
        options[price] = options.get(price, False) or forced
    return [
        _Option(rank=rank, price=price, currency=currency, cut=(value - price) * 100.0 / value, forced=forced, value=value)
        for price, forced in options.items()
    ]


def _pick(options: list[_Option], discount_percent: int) -> _Option:
    """Pick the option closest to the requested cut (the bigger cut on a tie).

    Args:
        options: Accepted options in one currency (non-empty).
        discount_percent: The cut the user asked for, in percent.

    Returns:
        _Option: The chosen option.

    """
    return min(options, key=lambda o: (round(abs(o.cut - discount_percent), 6), -o.cut))


def _apply_ending(option: _Option, price_endings: str, max_cut: float) -> _Option:
    """Lower the chosen price to a charm or round number when that costs little extra.

    Args:
        option: The exact price chosen.
        price_endings: "exact", "charm" or "round".
        max_cut: Largest cut, in percent, the result may have.

    Returns:
        _Option: The adjusted option, or `option` unchanged.

    """
    if price_endings not in {"charm", "round"} or option.value <= 0:
        return option
    styler = charm_price if price_endings == "charm" else round_price
    price = styler(option.price, ending_allowance(option.value))
    if price == option.price or price < 1:
        return option
    cut = (option.value - price) * 100.0 / option.value
    if cut > max_cut + _EPS:
        return option
    return _Option(rank=option.rank, price=price, currency=option.currency, cut=cut, forced=option.forced, value=option.value)


def choose_reprice(  # noqa: PLR0913
    price: int,
    currency: str | None,
    currencies: Sequence[str],
    *,
    discount_percent: int,
    max_actual_discount: int,
    get_exchange_rate: Callable[..., float],
    minimum_discount: int | None = None,
    minimum_discount_currency: str | None = None,
    switch_currency_above: int | None = None,
    price_endings: str = "exact",
) -> Reprice | None:
    """Choose the new price whose real cut is closest to the cut the user asked for.

    The item's own currency is tried first, then each cheaper currency in `currencies`,
    most valuable first (by live exchange rate, whatever order the list is in). For each, the
    whole-number prices either side of the target are considered. The first currency that can
    land inside `acceptable_cut_range` (half the requested cut up to `switch_currency_above`) wins,
    using its price closest to the requested cut. If no currency can, the price closest to the
    requested cut overall is used, as long as it doesn't cut more than `max_actual_discount`.

    With `price_endings` "charm" or "round", the chosen price is then lowered to just below a round
    number (100 -> 99, 90 -> 89) or to a round number (484 -> 480), but only when that takes off at
    most 3% more of the old price (or 1 unit). It never raises the price.

    A configured minimum discount is always taken off, even past `max_actual_discount`. When the
    item's currency is unknown, only that same currency is considered.

    Args:
        price: The item's current whole-number price.
        currency: The item's currency, or None when unknown.
        currencies: Currencies the user lets F3 convert into.
        discount_percent: The cut the user asked for, in percent.
        max_actual_discount: The largest cut allowed, in percent.
        get_exchange_rate: Rate lookup taking `from_currency` and `to_currency` keywords and
            returning units of `to_currency` per one `from_currency`.
        minimum_discount: Optional minimum amount to take off.
        minimum_discount_currency: Currency of `minimum_discount`.
        switch_currency_above: Cut, in percent, above which a cheaper currency is tried.
            Defaults to `max_actual_discount`.
        price_endings: "exact" (default), "charm" or "round".

    Returns:
        Reprice | None: The chosen price, or None when no lower price is possible.

    Raises:
        ValueError: If `price` is not positive.

    """
    if price <= 0:
        msg = "price must be > 0"
        raise ValueError(msg)

    candidates: list[tuple[str | None, float]] = [(currency, 1.0)]
    if currency is not None and currency in currencies:
        candidates += _lower_currencies(currency, currencies, get_exchange_rate)
    minimum = _minimum_in_item_currency(currency, minimum_discount, minimum_discount_currency, get_exchange_rate)

    switch_at = max_actual_discount if switch_currency_above is None else switch_currency_above
    low, high = acceptable_cut_range(discount_percent, switch_at, max_actual_discount)
    best: _Option | None = None
    for rank, (cur, rate) in enumerate(candidates):
        options = _options_in_currency(rank, cur, price * rate, discount_percent, minimum * rate)
        accepted = [o for o in options if o.forced or low - _EPS <= o.cut <= high + _EPS]
        if accepted:
            pick = _pick(accepted, discount_percent)
            pick = _apply_ending(pick, price_endings, max(high, pick.cut))
            return Reprice(price=pick.price, currency=pick.currency, cut_percent=pick.cut)
        for o in options:
            if o.cut > max_actual_discount + _EPS:
                continue
            if best is None or abs(o.cut - discount_percent) < abs(best.cut - discount_percent) - _EPS:
                best = o
    if best is None:
        return None
    best = _apply_ending(best, price_endings, max(float(max_actual_discount), best.cut if best.forced else 0.0))
    return Reprice(price=best.price, currency=best.currency, cut_percent=best.cut)
