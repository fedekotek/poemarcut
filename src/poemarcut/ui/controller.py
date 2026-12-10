"""App state shared by the window's pages: prices, leagues, hotkeys and recent hotkey events.

Network work (prices, leagues, update check) runs on a worker thread, and an update download on a
thread of its own; results come back to the GUI thread through Qt signals.
"""

import logging
import re
import threading
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from poemarcut import currency, focus, keyboard, logic, settings, update
from poemarcut.currency import PriceData
from poemarcut.history import Entry, History
from poemarcut.hotkeys import key_label
from poemarcut.i18n import N_, tr, trn
from poemarcut.keyboard import HotkeyEvent
from poemarcut.ui.fmt import clock, fmt_age
from poemarcut.ui.widgets import IconStore

logger = logging.getLogger(__name__)

RECENT_LIMIT = 8  # rows in the Overview's Recent list
DEFAULT_LEAGUE = "Standard"
# A league whose name has one of these words isn't the current trade league most players want.
NON_CHALLENGE_WORDS = frozenset({"standard", "hardcore", "hc", "ssf", "ruthless"})
VALUE_UNIT = "divine"  # history values are stored in divines
GAME_CHECK_MS = 5000  # how often to look for a running PoE2 client, for the sidebar's status
PRICE_CHECK_MS = 60_000  # how often to check whether the prices are older than currency.REFRESH_AFTER_S
UPDATE_PROGRESS_STEP = 512 * 1024  # report download progress about every half megabyte
UPDATE_DOWNLOAD_FAILED = N_("Couldn't download the update. Opening the release page instead.")
UPDATE_INSTALL_FAILED = N_("Couldn't start the update. Opening the release page instead.")


def pick_current_league(leagues: Sequence[str]) -> str | None:
    """Return the first league that isn't Standard, Hardcore, SSF or Ruthless.

    poe.ninja lists the current challenge league first, so this is usually it.

    Args:
        leagues (Sequence[str]): League names, current ones first.

    Returns:
        str | None: The league, or None if every league is a permanent or special one.

    """
    for name in leagues:
        words = set(re.findall(r"[a-z0-9]+", name.lower()))
        if words and not words & NON_CHALLENGE_WORDS:
            return name
    return None


def refresh_message(data: PriceData) -> tuple[str, str]:
    """Describe the result of a Refresh prices click for the snackbar.

    Args:
        data (PriceData): The prices that loaded.

    Returns:
        tuple[str, str]: Message and tone ("ok" or "warn").

    """
    if data.fetch_failed:
        if data.has_prices:
            return tr("Couldn't reach poe.ninja. Still using prices from {age}.", age=fmt_age(data.age_seconds())), "warn"
        return tr("Couldn't reach poe.ninja. No prices yet, try again in a minute."), "warn"
    if not data.has_prices:
        return tr("poe.ninja has no prices for {league} yet.", league=data.league), "warn"
    when = clock(data.fetched_at)
    updated = tr("Prices updated at {time}", time=when) if when else tr("Prices updated")
    count = trn("{n} currency", "{n} currencies", len(data.currencies))
    return f"{updated} \u00b7 {data.league} \u00b7 {count}", "ok"


class Controller(QObject):
    """Holds what the pages show and does the background work."""

    prices_changed = pyqtSignal()
    leagues_changed = pyqtSignal(list)
    hotkeys_changed = pyqtSignal(bool)
    event_received = pyqtSignal(object)  # HotkeyEvent
    update_available = pyqtSignal(str)
    update_status = pyqtSignal(object)  # update.UpdateResult
    checking_update_changed = pyqtSignal(bool)
    update_download_progress = pyqtSignal(int, int)  # bytes downloaded, total bytes
    update_download_finished = pyqtSignal(str)  # verified new exe; the install script is running, so quit now
    update_download_failed = pyqtSignal(str)  # message for the user (also sent to the snackbar)
    notify = pyqtSignal(str, str)  # message, tone ("ok" or "warn") for the snackbar
    refreshing_changed = pyqtSignal(bool)
    history_changed = pyqtSignal()
    game_running_changed = pyqtSignal(bool)
    show_window_requested = pyqtSignal()  # the show window key was pressed

    _prices_loaded = pyqtSignal(object, bool)  # PriceData, whether the Refresh button asked for it
    _leagues_loaded = pyqtSignal(object)
    _update_checked = pyqtSignal(object)
    _download_progress = pyqtSignal(int, int)
    _download_finished = pyqtSignal(str)
    _download_failed = pyqtSignal(str)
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
        self.history = History()
        self.history.load()
        self.last_copied: HotkeyEvent | None = None
        self.hotkeys_enabled = False
        self.refreshing = False
        self._pending_refreshes = 0
        self._auto_league = False
        self.update_result: update.UpdateResult | None = None
        self.checking_update = False
        self.game_running = True  # until the first check (always True off Windows)
        # Lists running process names every few seconds so the sidebar can say "Waiting for PoE2".
        # It doesn't interact with the game in any way (no input, window, screen or memory access),
        # so it is consistent with GGG's third-party policy; the hotkeys are still gated by
        # focus.is_poe_game_window() on each key press.
        self._game_timer = QTimer(self)
        self._game_timer.setInterval(GAME_CHECK_MS)
        self._game_timer.timeout.connect(self.check_game)
        # Downloads new prices from poe.ninja once they are an hour old, so the previews and F3 (which
        # never downloads, it reads currency.store) use the same, current rates. This only does network
        # work on the network worker; it never touches the game, so it isn't a game action under GGG's
        # third-party policy.
        self._price_timer = QTimer(self)
        self._price_timer.setInterval(PRICE_CHECK_MS)
        self._price_timer.timeout.connect(self.refresh_prices_if_due)
        self._last_auto_refresh: float | None = None  # time.monotonic() of the last automatic refresh
        self.downloading_update = False
        self.update_download_bytes: tuple[int, int] = (0, 0)  # downloaded, total
        self.restarting_for_update = False
        self.update_install_failed = False
        self._download_cancel = threading.Event()
        self._update_executor: ThreadPoolExecutor | None = None  # created on the first download
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="poemarcut-net")
        self._prices_loaded.connect(self._on_prices_loaded)
        self._leagues_loaded.connect(self._on_leagues_loaded)
        self._update_checked.connect(self._on_update_checked)
        self._download_progress.connect(self._on_download_progress)
        self._download_finished.connect(self._on_download_finished)
        self._download_failed.connect(self._on_download_failed)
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
        update.remove_leftovers()  # poemarcut.old.exe from the last update (only in poemarcut.exe on Windows)
        if network:
            self.refresh_prices()
            self.refresh_leagues()
            self.check_update()
            self._last_auto_refresh = time.monotonic()  # the refresh above counts as the first automatic one
            self._price_timer.start()
        if hotkeys:
            self.set_hotkeys(enabled=True)
        self.check_game()
        self._game_timer.start()

    def shutdown(self) -> None:
        """Stop the hotkeys and background work.

        Returns:
            None

        """
        self._game_timer.stop()
        self._price_timer.stop()
        if self.hotkeys_enabled:
            keyboard.stop_listener()
        self._executor.shutdown(wait=False, cancel_futures=True)
        self._download_cancel.set()  # a running update download stops and deletes its partial file
        if self._update_executor is not None:
            self._update_executor.shutdown(wait=False, cancel_futures=True)

    # ----- game process --------------------------------------------------------------------------

    def check_game(self) -> None:
        """Look for a running PoE2 client (process names only) and announce a change.

        Returns:
            None

        """
        self._set_game_running(running=focus.is_poe_running())

    def _set_game_running(self, *, running: bool) -> None:
        """Record whether the game is running; emit `game_running_changed` only when it changes.

        Args:
            running (bool): Whether a game client is running.

        Returns:
            None

        """
        if running == self.game_running:
            return
        self.game_running = running
        self.game_running_changed.emit(running)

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
        self._pending_refreshes += 1
        self.refreshing = True
        self.refreshing_changed.emit(True)  # noqa: FBT003

        def work() -> None:
            try:
                data = currency.get_prices(league, autoupdate=autoupdate or force, force=force)
            except Exception:  # never leave the GUI waiting
                logger.exception("Loading prices failed")
                data = PriceData(league=league, fetch_failed=True)
            self._prices_loaded.emit(data, force)

        self._executor.submit(work)

    def refresh_prices_if_due(self, now: float | None = None) -> bool:
        """Refresh prices in the background when automatic updates are on and the prices are an hour old.

        The price timer calls this. A failed download is tried again `currency.RETRY_AFTER_FAILURE_S`
        later at the earliest, so a lost connection doesn't reload the pages every minute.

        Args:
            now (float | None): `time.monotonic()` value to use (tests); defaults to the clock.

        Returns:
            bool: True if a refresh was started.

        """
        if not self.settings_manager.settings.currency.autoupdate or self.refreshing:
            return False
        age = self.prices.age_seconds()
        if age is not None and age < currency.REFRESH_AFTER_S:
            return False
        clock_now = time.monotonic() if now is None else now
        if self._last_auto_refresh is not None and clock_now - self._last_auto_refresh < currency.RETRY_AFTER_FAILURE_S:
            return False
        self._last_auto_refresh = clock_now
        self.refresh_prices()
        return True

    def _on_prices_loaded(self, data: PriceData, manual: bool = False) -> None:  # noqa: FBT001, FBT002
        """Apply prices that finished loading.

        Each load carries whether the Refresh button asked for it, because loads queue up: an automatic
        load finishing first must not report or end a manual one still waiting.

        Args:
            data (PriceData): Loaded prices.
            manual (bool): The Refresh button asked for this load, so report the result.

        Returns:
            None

        """
        self._pending_refreshes = max(0, self._pending_refreshes - 1)
        self.refreshing = self._pending_refreshes > 0
        self.refreshing_changed.emit(self.refreshing)
        if data.league != self.settings_manager.settings.currency.active_league:
            return  # the league changed while loading
        self._apply_prices(data)
        if manual:
            self.notify.emit(*refresh_message(data))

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

    def preview(
        self,
        price: int,
        currency_id: str | None,
        currencies: list[str] | None = None,
        *,
        use_minimum: bool = True,
        use_floor: bool = True,
    ) -> logic.Reprice | None:
        """Work out what F3 would do with a price, using the shown prices.

        Args:
            price (int): Current price.
            currency_id (str | None): Current currency.
            currencies (list[str] | None): Currencies to allow (defaults to the user's list).
            use_minimum (bool): Apply the minimum discount setting (False to show the other settings on their own).
            use_floor (bool): Apply the price floor setting.

        Returns:
            logic.Reprice | None: The new price, or None if it can't go lower (also when the price floor
            stops it; `preview_outcome` tells that apart).

        """
        outcome = self.preview_outcome(price, currency_id, currencies, use_minimum=use_minimum, use_floor=use_floor)
        return outcome if isinstance(outcome, logic.Reprice) else None

    def preview_outcome(
        self,
        price: int,
        currency_id: str | None,
        currencies: list[str] | None = None,
        *,
        use_minimum: bool = True,
        use_floor: bool = True,
    ) -> logic.Reprice | logic.FloorStop | None:
        """Work out what F3 would do with a price, including whether the price floor stops it.

        Args:
            price (int): Current price.
            currency_id (str | None): Current currency.
            currencies (list[str] | None): Currencies to allow (defaults to the user's list).
            use_minimum (bool): Apply the minimum discount setting (False to show the other settings on their own).
            use_floor (bool): Apply the price floor setting.

        Returns:
            logic.Reprice | logic.FloorStop | None: The new price, a FloorStop when the price is at the
            floor, or None if it can't go lower for another reason.

        """
        s = self.settings_manager.settings
        # The same call F3 makes (keyboard._handle_calc_price), with the same prices from currency.store.
        return logic.reprice_with(
            s.logic,
            price=price,
            currency=currency_id,
            currencies=list(s.currency.currencies) if currencies is None else currencies,
            rate=self.prices.rate,
            use_minimum=use_minimum,
            use_floor=use_floor,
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
        changes: dict[str, object] = {}
        if merged != list(cur.leagues):
            changes["leagues"] = merged
        picked = None
        if not cur.league_chosen and cur.active_league == DEFAULT_LEAGUE:
            # First run (or never picked one): use the current league, not Standard.
            running = currency.current_leagues()  # never auto-pick a league that has ended
            picked = pick_current_league([name for name in leagues if name in running] if running else leagues)
            if picked is not None:
                changes.update(active_league=picked, league_chosen=True)
        if changes:
            self._auto_league = True
            try:
                self.settings_manager.update("currency", **changes)  # a new active league reloads prices
            finally:
                self._auto_league = False
        self.leagues_changed.emit(merged)
        if picked is not None:
            self.notify.emit(tr("Using {league} prices, the current league. You can change the league any time.", league=picked), "ok")

    def choose_league(self, name: str) -> None:
        """Use a league the user picked (and stop picking one for them).

        Args:
            name (str): League name.

        Returns:
            None

        """
        name = name.strip()
        cur = self.settings_manager.settings.currency
        if not name or (name == cur.active_league and cur.league_chosen):
            return
        self.settings_manager.update("currency", active_league=name, league_chosen=True)

    def check_update(self) -> None:
        """Check GitHub for a newer release in the background.

        Returns:
            None

        """
        if self.checking_update:
            return
        self.checking_update = True
        self.checking_update_changed.emit(True)  # noqa: FBT003

        def work() -> None:
            try:
                result = update.check_for_update()
            except Exception:  # never leave the GUI waiting
                logger.exception("Update check failed")
                result = update.UpdateResult(update.FAILED)
            self._update_checked.emit(result)

        self._executor.submit(work)

    def _on_update_checked(self, result: update.UpdateResult) -> None:
        """Store and announce an update check's result.

        Args:
            result (update.UpdateResult): What the check found.

        Returns:
            None

        """
        self.checking_update = False
        self.update_result = result
        self.checking_update_changed.emit(False)  # noqa: FBT003
        self.update_status.emit(result)
        if result.state == update.AVAILABLE and result.latest:
            self.update_available.emit(result.latest)

    def can_install_update(self) -> bool:
        """Return whether "Update now" can download and install the newer release from the app.

        Returns:
            bool: False when running from source, off Windows, or when the release has no verifiable exe.

        """
        return update.can_install(self.update_result)

    def install_update(self) -> bool:
        """Download the newer poemarcut.exe in the background, verify it, then restart into it.

        Progress comes back as `update_download_progress`; when the file is verified the install script is
        started and `update_download_finished` asks the window to quit. Failures emit `update_download_failed`.

        Returns:
            bool: True if a download started (or one is already running), False if it can't be installed here.

        """
        if self.downloading_update or self.restarting_for_update:
            return True
        result = self.update_result
        if not update.can_install(result) or result is None or result.asset is None:
            return False
        asset = result.asset
        self.downloading_update = True
        self.update_install_failed = False
        self.update_download_bytes = (0, asset.size)
        self.update_download_progress.emit(0, asset.size)
        cancel = self._download_cancel
        reported = [0]

        def report(done: int, total: int) -> None:
            if done >= total or done - reported[0] >= UPDATE_PROGRESS_STEP:
                reported[0] = done
                self._download_progress.emit(done, total)

        def work() -> None:
            try:
                path = update.download_update(asset, progress=report, cancel=cancel)
            except update.UpdateCancelledError:
                logger.info("Update download cancelled")
                return
            except update.UpdateError as e:
                logger.warning("Update download failed: %s", e, exc_info=e.__cause__ is not None)
                self._download_failed.emit(str(e))
                return
            except Exception:  # never leave the GUI waiting
                logger.exception("Update download failed")
                self._download_failed.emit("unexpected error")
                return
            self._download_finished.emit(str(path))

        if self._update_executor is None:
            self._update_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="poemarcut-update")
        self._update_executor.submit(work)
        return True

    def _on_download_progress(self, done: int, total: int) -> None:
        """Pass on download progress.

        Args:
            done (int): Bytes downloaded.
            total (int): Size of the file.

        Returns:
            None

        """
        if not self.downloading_update:
            return
        self.update_download_bytes = (done, total)
        self.update_download_progress.emit(done, total)

    def _on_download_finished(self, path: str) -> None:
        """Start the install script for a verified download and ask the window to quit.

        Args:
            path (str): The verified poemarcut.new.exe.

        Returns:
            None

        """
        self.downloading_update = False
        try:
            update.launch_installer(Path(path))
        except (OSError, update.UpdateError):
            logger.exception("Couldn't start the update script")
            self._update_failed(tr(UPDATE_INSTALL_FAILED))
            return
        self.restarting_for_update = True
        self.update_download_finished.emit(path)

    def _on_download_failed(self, reason: str) -> None:
        """Report a failed download.

        Args:
            reason (str): What went wrong (for the log).

        Returns:
            None

        """
        logger.info("Falling back to the release page: %s", reason)
        self._update_failed(tr(UPDATE_DOWNLOAD_FAILED))

    def _update_failed(self, message: str) -> None:
        """Record and announce that the update couldn't be installed from the app.

        Args:
            message (str): What to tell the user.

        Returns:
            None

        """
        self.downloading_update = False
        self.restarting_for_update = False
        self.update_install_failed = True
        self.notify.emit(message, "warn")
        self.update_download_failed.emit(message)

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
        if event.kind == "show_window":  # not about an item: no pop-up, and the copied item stays
            self.show_window_requested.emit()
            return
        if event.kind == "copied":
            self.last_copied = event
        else:
            # The hotkeys forget the copied item after any reprice, warning or error, so stop showing it.
            self.last_copied = None
            if event.kind == "repriced":
                self._record(event)
        self.event_received.emit(event)

    # ----- history -------------------------------------------------------------------------------

    @property
    def recent(self) -> list[Entry]:
        """Return the latest reprices for the Overview, newest first.

        Returns:
            list[Entry]: Up to `RECENT_LIMIT` entries.

        """
        return self.history.recent(RECENT_LIMIT)

    def _value(self, price: int | None, currency_id: str | None) -> float | None:
        """Return a price's value in divines with the shown prices.

        poe.ninja's values are in the league's primary currency, which isn't always the Divine Orb.

        Args:
            price (int | None): Price.
            currency_id (str | None): Currency id.

        Returns:
            float | None: Value in divines, or None if unknown.

        """
        if price is None or not currency_id:
            return None
        try:
            return price * self.prices.rate(currency_id, VALUE_UNIT)
        except (LookupError, ValueError):
            return None

    def _record(self, event: HotkeyEvent) -> None:
        """Save a reprice to the history.

        Args:
            event (HotkeyEvent): A "repriced" event.

        Returns:
            None

        """
        if event.old_price is None or event.new_price is None:
            return
        entry = Entry(
            at=event.at,
            item_name=event.item_name,
            old_price=event.old_price,
            old_currency=event.old_currency,
            new_price=event.new_price,
            new_currency=event.new_currency,
            cut_percent=event.cut_percent or 0.0,
            league=self.prices.league,
            old_value=self._value(event.old_price, event.old_currency),
            new_value=self._value(event.new_price, event.new_currency),
            item_text=event.item_text,
        )
        self.history.add(entry)
        self.history_changed.emit()

    def remove_entry(self, entry: Entry) -> None:
        """Delete one reprice from the history (e.g. a mistake) and refresh the lists and stats.

        Args:
            entry (Entry): The reprice.

        Returns:
            None

        """
        if self.history.remove(entry):
            self.history_changed.emit()

    def times_lowered(self, event: HotkeyEvent) -> int:
        """Count how many times PoEMarcut has lowered this event's item in the current league.

        Args:
            event (HotkeyEvent): A "repriced" event (already saved, so it counts itself).

        Returns:
            int: Number of reprices of the item, 0 if the item name is unknown.

        """
        return self.history.times_lowered(event.item_name, self.prices.league)

    def item_memory(self, event: HotkeyEvent) -> tuple[int, float | None]:
        """Say how often and when PoEMarcut last lowered a copied item in the current league.

        Args:
            event (HotkeyEvent): A "copied" event.

        Returns:
            tuple[int, float | None]: Number of saved reprices of the item and the Unix time of the latest
            one; (0, None) for an item never lowered or without a name.

        """
        league = self.prices.league
        return self.history.times_lowered(event.item_name, league), self.history.last_lowered(event.item_name, league)

    def clear_history(self) -> None:
        """Delete the saved history.

        Returns:
            None

        """
        self.history.clear()
        self.history_changed.emit()
        self.notify.emit(tr("History cleared."), "ok")

    def export_history(self, path: Path) -> None:
        """Save the history as CSV.

        Args:
            path (Path): Target file.

        Returns:
            None

        """
        self.history.export_csv(path)
        self.notify.emit(trn("Saved {n} reprice to {file}.", "Saved {n} reprices to {file}.", len(self.history.entries), file=path.name), "ok")

    def key(self, name: str) -> str:
        """Return a hotkey's display label, e.g. "F3" for "calcprice_key".

        Args:
            name (str): KeySettings field name.

        Returns:
            str: The bound key as shown to the user.

        """
        return key_label(str(getattr(self.settings_manager.settings.keys, name, "")))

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
            cur = self.settings_manager.settings.currency
            self.prices = PriceData(league=cur.active_league)
            self.prices_changed.emit()
            self.refresh_prices()
            if not self._auto_league and not cur.league_chosen:
                self.settings_manager.update("currency", league_chosen=True)  # the user picked it
        elif field.startswith(("currency.currencies", "logic.")):
            self.prices_changed.emit()
