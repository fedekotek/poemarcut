"""Tests for the controller's price timer: prices are downloaded again once they are an hour old.

F3 never downloads (it reads what the currency store holds), so this timer is what keeps the rates
the previews and F3 share up to date. It only does network work; it never touches the game.
"""

import time
from collections.abc import Iterator

import pytest
from PyQt6.QtWidgets import QApplication

from poemarcut import currency, settings
from poemarcut.ui.controller import PRICE_CHECK_MS, Controller
from tests.test_ui import OVERVIEW, sm  # noqa: F401  (fixture)


@pytest.fixture
def controller(qapp: QApplication, sm: settings.SettingsManager, monkeypatch: pytest.MonkeyPatch) -> Iterator[Controller]:  # noqa: ARG001, F811
    c = Controller(sm)
    refreshes: list[bool] = []
    monkeypatch.setattr(c, "refresh_prices", lambda *, force=False: refreshes.append(force))
    c.refreshes = refreshes  # type: ignore[attr-defined]
    yield c
    c.shutdown()


def _prices_aged(seconds: float) -> currency.PriceData:
    data = currency.parse_overview("Standard", OVERVIEW, fetched_at=time.time() - seconds)
    assert data is not None
    return data


def test_timer_runs_only_with_network_work(controller: Controller, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(controller, "refresh_leagues", lambda: None)
    monkeypatch.setattr(controller, "check_update", lambda: None)

    controller.start(network=False, hotkeys=False)
    assert not controller._price_timer.isActive()

    controller.start(network=True, hotkeys=False)
    assert controller._price_timer.isActive()
    assert controller._price_timer.interval() == PRICE_CHECK_MS
    controller.shutdown()
    assert not controller._price_timer.isActive()


def test_fresh_prices_are_left_alone(controller: Controller) -> None:
    controller.prices = _prices_aged(60)

    assert controller.refresh_prices_if_due(now=1000.0) is False
    assert controller.refreshes == []  # type: ignore[attr-defined]


def test_old_prices_are_refreshed_in_the_background(controller: Controller) -> None:
    controller.prices = _prices_aged(currency.REFRESH_AFTER_S + 1)

    assert controller.refresh_prices_if_due(now=1000.0) is True
    assert controller.refreshes == [False]  # type: ignore[attr-defined]  # an ordinary load, not the Refresh button


def test_no_prices_at_all_are_refreshed(controller: Controller) -> None:
    controller.prices = currency.PriceData(league="Standard")

    assert controller.refresh_prices_if_due(now=1000.0) is True


def test_a_failed_refresh_is_retried_minutes_later_not_every_minute(controller: Controller) -> None:
    controller.prices = _prices_aged(currency.REFRESH_AFTER_S + 1)

    assert controller.refresh_prices_if_due(now=1000.0) is True
    assert controller.refresh_prices_if_due(now=1000.0 + PRICE_CHECK_MS / 1000) is False
    assert controller.refresh_prices_if_due(now=1000.0 + currency.RETRY_AFTER_FAILURE_S) is True
    assert controller.refreshes == [False, False]  # type: ignore[attr-defined]


def test_nothing_is_downloaded_with_automatic_updates_off(controller: Controller) -> None:
    controller.settings_manager.update("currency", autoupdate=False)
    controller.prices = _prices_aged(currency.REFRESH_AFTER_S + 1)

    assert controller.refresh_prices_if_due(now=1000.0) is False
    assert controller.refreshes == []  # type: ignore[attr-defined]


def test_no_second_refresh_while_one_is_loading(controller: Controller) -> None:
    controller.prices = _prices_aged(currency.REFRESH_AFTER_S + 1)
    controller.refreshing = True

    assert controller.refresh_prices_if_due(now=1000.0) is False
