"""App state shared by the window's pages: prices, leagues, hotkeys and recent hotkey events.

Network work (prices, leagues, update check) runs on a worker thread; results come back to the
GUI thread through Qt signals.
"""

import logging
from collections import deque
from concurrent.futures import ThreadPoolExecutor

from PyQt6.QtCore import QObject, pyqtSignal

from poemarcut import currency, keyboard, logic, settings, update
from poemarcut.currency import PriceData
from poemarcut.keyboard import HotkeyEvent
from poemarcut.ui.widgets import IconStore

logger = logging.getLogger(__name__)

RECENT_LIMIT = 6


class Controller(QObject):
    """Holds what the pages show and does the background work."""

    prices_changed = pyqtSignal()
    leagues_changed = pyqtSignal(list)
    hotkeys_changed = pyqtSignal(bool)
    event_received = pyqtSignal(object)  # HotkeyEvent
    update_available = pyqtSignal(str)
    refreshing_changed = pyqtSignal(bool)

    _prices_loaded = pyqtSignal(object)
    _leagues_loaded = pyqtSignal(object)
    _update_checked = pyqtSignal(object)
    _event_from_worker = pyqtSignal(object)
    _listener_stopped = pyqtSignal()

    def __init__(self, settings_manager: settings.SettingsManager) -> None:
        """Create the controller (nothing is downloaded until `start`).

        Args:
            settings_manager (settings.SettingsManager): Settings to read and change.

        Returns:
            None

        """
        super().__init__()
        self.settings_manager = settings_manager
        self.icons = IconStore()
        league = settings_manager.settings.currency.active_league
        self.prices: PriceData = PriceData(league=league)
        self.recent: deque[HotkeyEvent] = deque(maxlen=RECENT_LIMIT)
        self.last_copied: HotkeyEvent | None = None
        self.hotkeys_enabled = False
        self.refreshing = False
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="poemarcut-net")
        self._prices_loaded.connect(self._on_prices_loaded)
        self._leagues_loaded.connect(self._on_leagues_loaded)
        self._update_checked.connect(self._on_update_checked)
        self._event_from_worker.connect(self._on_event)
        self._listener_stopped.connect(lambda: self._set_hotkeys_state(enabled=False))
        settings_manager.settings_changed.connect(self._on_setting_changed)

    # ----- startup -------------------------------------------------------------------------------

    def start(self, *, network: bool = True, hotkeys: bool = True) -> None:
        """Show cached prices right away, then refresh prices, leagues and the update check.

        Args:
            network (bool): Start the background downloads.
            hotkeys (bool): Turn the hotkeys on.

        Returns:
            None

        """
        cur = self.settings_manager.settings.currency
        self._apply_prices(currency.get_prices(cur.active_league, autoupdate=False))
        if network:
            self.refresh_prices()
            self.refresh_leagues()
            self._executor.submit(self._check_update)
        if hotkeys:
            self.set_hotkeys(enabled=True)

    def shutdown(self) -> None:
        """Stop the hotkeys and background work.

        Returns:
            None

        """
        if self.hotkeys_enabled:
            keyboard.stop_listener()
        self._executor.shutdown(wait=False, cancel_futures=True)

    # ----- prices --------------------------------------------------------------------------------

    def refresh_prices(self, *, force: bool = False) -> None:
        """Load prices in the background (downloading if they're old, or now if `force`).

        Args:
            force (bool): Download even if the prices are recent (the Refresh button).

        Returns:
            None

        """
        cur = self.settings_manager.settings.currency
        league, autoupdate = cur.active_league, cur.autoupdate
        self.refreshing = True
        self.refreshing_changed.emit(True)  # noqa: FBT003

        def work() -> None:
            try:
                data = currency.get_prices(league, autoupdate=autoupdate or force, force=force)
            except Exception:  # never leave the GUI waiting
                logger.exception("Loading prices failed")
                data = PriceData(league=league, fetch_failed=True)
            self._prices_loaded.emit(data)

        self._executor.submit(work)

    def _on_prices_loaded(self, data: PriceData) -> None:
        """Apply prices that finished loading.

        Args:
            data (PriceData): Loaded prices.

        Returns:
            None

        """
        self.refreshing = False
        self.refreshing_changed.emit(False)  # noqa: FBT003
        if data.league != self.settings_manager.settings.currency.active_league:
            return  # the league changed while loading
        self._apply_prices(data)

    def _apply_prices(self, data: PriceData) -> None:
        """Store prices and tell the pages.

        Args:
            data (PriceData): Prices.

        Returns:
            None

        """
        self.prices = data
        self.icons.set_image_paths({cid: info.image for cid, info in data.currencies.items()})
        self.prices_changed.emit()

    def ladder(self) -> list[str]:
        """Return the user's currencies, most valuable first (unpriced ones last, in list order).

        Returns:
            list[str]: Currency ids.

        """
        chosen = list(self.settings_manager.settings.currency.currencies)
        priced = [c for c in chosen if c in self.prices.currencies]
        unpriced = [c for c in chosen if c not in self.prices.currencies]
        priced.sort(key=lambda c: -self.prices.currencies[c].value)
        return priced + unpriced

    def value_in(self, currency_id: str, unit: str = "divine") -> float | None:
        """Return how many of `currency_id` one `unit` is worth.

        Args:
            currency_id (str): Currency id.
            unit (str): Reference currency id.

        Returns:
            float | None: Units per one `unit`, or None without prices.

        """
        try:
            return self.prices.rate(unit, currency_id)
        except (LookupError, ValueError):
            return None

    def preview(self, price: int, currency_id: str | None, currencies: list[str] | None = None) -> logic.Reprice | None:
        """Work out what F3 would do with a price, using the shown prices.

        Args:
            price (int): Current price.
            currency_id (str | None): Current currency.
            currencies (list[str] | None): Currencies to allow (defaults to the user's list).

        Returns:
            logic.Reprice | None: The new price, or None if it can't go lower.

        """
        s = self.settings_manager.settings
        allowed = list(s.currency.currencies) if currencies is None else currencies

        def rate(*, from_currency: str, to_currency: str) -> float:
            return self.prices.rate(from_currency, to_currency)

        return logic.choose_reprice(
            price=price,
            currency=currency_id if currency_id in allowed else None,
            currencies=allowed,
            discount_percent=s.logic.discount_percent,
            max_actual_discount=s.logic.max_actual_discount,
            switch_currency_above=s.logic.switch_currency_above,
            minimum_discount=s.logic.minimum_discount,
            minimum_discount_currency=s.logic.minimum_discount_currency,
            price_endings=s.logic.price_endings,
            get_exchange_rate=rate,
        )

    # ----- leagues and updates -------------------------------------------------------------------

    def refresh_leagues(self) -> None:
        """Download the league list in the background.

        Returns:
            None

        """
        self._executor.submit(lambda: self._leagues_loaded.emit(currency.get_leagues()))

    def _on_leagues_loaded(self, leagues: list[str] | None) -> None:
        """Save a downloaded league list.

        Args:
            leagues (list[str] | None): League names, or None on failure.

        Returns:
            None

        """
        if not leagues:
            return
        cur = self.settings_manager.settings.currency
        merged = list(dict.fromkeys([*leagues, cur.active_league]))
        if merged != list(cur.leagues):
            self.settings_manager.update("currency", leagues=merged)
        self.leagues_changed.emit(merged)

    def _check_update(self) -> None:
        """Check GitHub for a newer release (worker thread).

        Returns:
            None

        """
        try:
            available, version = update.is_github_update_available()
        except Exception:
            logger.exception("Update check failed")
            return
        if available and version:
            self._update_checked.emit(version)

    def _on_update_checked(self, version: str) -> None:
        """Announce an available update.

        Args:
            version (str): Newer version.

        Returns:
            None

        """
        self.update_available.emit(version)

    # ----- hotkeys -------------------------------------------------------------------------------

    def set_hotkeys(self, *, enabled: bool) -> None:
        """Turn the hotkeys on or off.

        Args:
            enabled (bool): Desired state.

        Returns:
            None

        """
        if enabled == self.hotkeys_enabled:
            return
        if enabled:
            try:
                listener = keyboard.start_listener(
                    blocking=False,
                    on_stop=self._listener_stopped.emit,
                    on_event=self._event_from_worker.emit,
                )
            except (RuntimeError, OSError):
                logger.exception("Failed to start the hotkeys listener.")
                listener = None
            if listener is None:
                self._set_hotkeys_state(enabled=False)
                return
        else:
            keyboard.stop_listener()
        self._set_hotkeys_state(enabled=enabled)

    def _set_hotkeys_state(self, *, enabled: bool) -> None:
        """Record and announce the hotkeys state.

        Args:
            enabled (bool): Current state.

        Returns:
            None

        """
        self.hotkeys_enabled = enabled
        self.hotkeys_changed.emit(enabled)

    def _on_event(self, event: HotkeyEvent) -> None:
        """Record a hotkey event and pass it on.

        Args:
            event (HotkeyEvent): What happened.

        Returns:
            None

        """
        if event.kind == "copied":
            self.last_copied = event
        elif event.kind == "repriced":
            self.recent.appendleft(event)
            self.last_copied = None
        self.event_received.emit(event)

    # ----- settings ------------------------------------------------------------------------------

    def _on_setting_changed(self, field: str, _value: object) -> None:
        """React to settings that change what's shown.

        Args:
            field (str): "section.field" that changed.
            _value (object): New value.

        Returns:
            None

        """
        if field == "currency.active_league":
            self.prices = PriceData(league=self.settings_manager.settings.currency.active_league)
            self.prices_changed.emit()
            self.refresh_prices()
        elif field.startswith(("currency.currencies", "logic.")):
            self.prices_changed.emit()
