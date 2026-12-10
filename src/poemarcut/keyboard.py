"""Keyboard event handling for PoEMarcut."""

import contextlib
import logging
import platform
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from threading import Lock
from typing import Any, Literal

import pyautogui
import pyperclip
from pynput.keyboard import Key, KeyCode, Listener

from poemarcut import constants, currency, settings
from poemarcut.focus import is_poe_game_window
from poemarcut.item import Item, parse_int_price
from poemarcut.logic import FloorStop, choose_reprice

# pydirectinput uses Windows-only APIs at import-time; import only on Windows
pydirectinput: Any | None = None
if platform.system() == "Windows":
    try:
        pydirectinput = __import__("pydirectinput")
    except ImportError:
        pydirectinput = None

logger = logging.getLogger(__name__)

# Module-level state to persist the last-extracted price/type between
# `on_release` invocations (the pynput listener calls this function per key
# event). Protect access with a lock to be safe if the listener runs on a
# separate thread.
_state_lock = Lock()
_last_price: int | None = None
_last_type: str | None = None
_last_item_name: str | None = None


@dataclass(frozen=True)
class HotkeyEvent:
    """Something a hotkey did, for the GUI (recent list, status, pop-up).

    Attributes:
        kind: "copied", "repriced", "warning" or "error"; "show_window" asks the GUI to come to the front.
        message: Text to show the user.
        item_name: Name of the item involved, if known.
        old_price: Price before, if known.
        old_currency: Currency before, if known.
        new_price: Price after a reprice.
        new_currency: Currency after a reprice.
        cut_percent: Real value cut by a reprice, in percent.
        at: When it happened (time.time()).

    """

    kind: Literal["copied", "repriced", "warning", "error", "show_window"]
    message: str
    item_name: str | None = None
    old_price: int | None = None
    old_currency: str | None = None
    new_price: int | None = None
    new_currency: str | None = None
    cut_percent: float | None = None
    at: float = field(default_factory=time.time)


# Called (on the hotkey worker thread) with each HotkeyEvent; set by `start_listener`.
_event_callback: Callable[[HotkeyEvent], None] | None = None

# Seconds to wait after sending ctrl+c before reading the copied item text from the clipboard.
_ITEM_COPY_DELAY = 0.15

# A reprice key (or the developer mode combo key) pressed again within this many seconds of the previous
# reprice finishing, with no other hotkey in between, is ignored: an accidental double tap must not cut the
# price twice. Key presses queue on the worker thread, so a double tap's second press runs right after the first.
REPRICE_REPEAT_GUARD = 0.6
_last_reprice_done: float | None = None  # monotonic time the last reprice finished; None after any other hotkey

# Cache parsed bindings so we don't re-parse on every key event.
# Parsed binding format: ('special', Key) | ('char', str) | ('vk', int) | ('scan', int)
_parsed_keys_lock = Lock()
# Keep caches as mutable dicts so we can update in-place (avoid global rebind).
_cached_key_strs: dict[str, str] = {}
_parsed_keys: dict[str, tuple[str, Any]] = {}


def _match_char(event_key: Key | KeyCode | None, char: str) -> bool:
    """Return True if the event_key matches the provided character string.

    Args:
        event_key (Key | KeyCode | None): The event key from the listener.
        char (str): Single-character string to compare.

    Returns:
        bool: True if the event key represents the given character.

    """
    if not isinstance(event_key, KeyCode):
        return False
    if getattr(event_key, "char", None) == char:
        return True
    try:
        return KeyCode.from_char(char) == event_key
    except ValueError:
        return False


def binding_matches(event_key: Key | KeyCode | None, binding: tuple[str, Any]) -> bool:
    """Return True if the event key matches the parsed binding tuple.

    Binding tuples have shape `(type_str, value)` where `type_str` is one
    of: 'special', 'vk', 'scan', 'char'.

    Args:
        event_key (Key | KeyCode | None): The key event to match.
        binding (tuple[str, Any]): Parsed binding tuple.

    Returns:
        bool: True if the event matches the binding.

    """
    if not isinstance(binding, tuple) or len(binding) != 2:  # noqa: PLR2004
        return False

    binding_type, binding_value = binding

    if binding_type == "special":
        return event_key == binding_value

    if binding_type == "vk":
        return getattr(event_key, "vk", None) == binding_value

    if binding_type == "scan":
        return getattr(event_key, "scan", None) == binding_value

    if binding_type == "char":
        return _match_char(event_key, binding_value)

    # final fallback
    return event_key == binding_value


class KeyboardListenerManager:
    """Singleton manager that owns the `pynput` Listener and related state.

    Encapsulates the listener and a lock so callers don't rely on module
    globals. Use the module-level `_listener_manager` instance.
    """

    def __init__(self) -> None:
        """Initialize the manager's lock and listener state.

        Returns:
            None

        """
        self._lock = Lock()
        self._listener: Listener | None = None
        self._executor: ThreadPoolExecutor | None = None

    def start(  # noqa: C901
        self,
        *,
        blocking: bool = True,
        on_stop: Callable[[], None] | None = None,
        on_event: Callable[[HotkeyEvent], None] | None = None,
    ) -> Listener | None:
        """Start and track a `pynput` Listener with the provided parameters.

        Args:
            blocking (bool): Block until the listener exits.
            on_stop (Callable[[], None] | None): Called when the stop key stops the listener.
            on_event (Callable[[HotkeyEvent], None] | None): Called on the worker thread with each hotkey event.

        Returns:
            Listener | None: The started `Listener` when `blocking` is False, otherwise None.

        """
        global _event_callback  # noqa: PLW0603
        _event_callback = on_event
        # One worker thread runs the hotkey handlers in order. pynput's listener thread also services
        # the Windows low-level keyboard hook, so slow work there (sleeps, sending keys, network)
        # holds up every key press on the PC, e.g. doubled letters from key auto-repeat.
        executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="poemarcut-hotkeys")

        def _handle_release(key: Key | KeyCode | None) -> None:
            """Run the module-level `on_release` on the worker thread, stopping the listener if asked.

            Args:
                key (Key | KeyCode | None): The released key event supplied by pynput.

            Returns:
                None

            """
            try:
                if on_release(key=key):
                    return
                self.stop()
                if on_stop is not None:
                    on_stop()
            except Exception:  # log instead of losing the error inside the worker future
                logger.exception("Exception while handling key release event.")

        def _on_release(key: Key | KeyCode | None) -> bool:
            """Hand the key event to the worker thread and return immediately.

            Args:
                key (Key | KeyCode | None): The released key event supplied by pynput.

            Returns:
                bool: Always True; the worker stops the listener when the stop key is handled.

            """
            # The executor may already be shut down while the listener is stopping.
            with contextlib.suppress(RuntimeError):
                executor.submit(_handle_release, key)
            return True

        listener = Listener(on_release=_on_release)  # type: ignore[arg-type]

        with self._lock:
            self._listener = listener
            self._executor = executor

        if blocking:
            try:
                with listener:
                    listener.join()
            finally:
                with self._lock:
                    if self._listener is listener:
                        self._listener = None
                    if self._executor is executor:
                        self._executor = None
                executor.shutdown(wait=False, cancel_futures=True)
            return None

        # Non-blocking: start the listener in a separate thread and return it.
        try:
            listener.start()
        except RuntimeError:
            logger.exception("Exception while starting listener.")
            # Ensure we don't keep a reference to a failed listener
            with self._lock:
                if self._listener is listener:
                    self._listener = None
                if self._executor is executor:
                    self._executor = None
            executor.shutdown(wait=False, cancel_futures=True)
            return None
        else:
            return listener

    def stop(self) -> None:
        """Stop the currently tracked listener, if any.

        Safe to call from another thread. No-op if there's no active listener.

        Returns:
            None

        """
        with self._lock:
            listener = self._listener
            self._listener = None
            executor = self._executor
            self._executor = None

        if executor is not None:
            # Don't wait: stop() may be called from the worker thread itself (stop key).
            executor.shutdown(wait=False, cancel_futures=True)

        if listener is None:
            return

        try:
            listener.stop()
            with contextlib.suppress(RuntimeError):
                listener.join(timeout=1.0)
        except RuntimeError:
            logger.exception("Exception while stopping listener.")


# Module-level singleton instance
_listener_manager = KeyboardListenerManager()


def start_listener(
    *,
    blocking: bool = True,
    on_stop: Callable[[], None] | None = None,
    on_event: Callable[[HotkeyEvent], None] | None = None,
) -> Listener | None:
    """Start the keyboard listener.

    Args:
        blocking (bool): Whether to block the main thread with the listener. If False, the listener will run in a separate thread.
        on_stop (Callable[[], None] | None): Optional callback invoked when
            the listener stops itself by handling the configured stop key.
        on_event (Callable[[HotkeyEvent], None] | None): Optional callback invoked on the
            hotkey worker thread with each `HotkeyEvent` (copied, repriced, warnings).

    Returns:
        Listener | None: The started Listener when `blocking` is False, otherwise None.

    """
    return _listener_manager.start(blocking=blocking, on_stop=on_stop, on_event=on_event)


def stop_listener() -> None:
    """Stop the active keyboard listener started by `start_listener`.

    This delegates to the `KeyboardListenerManager` singleton and is safe
    to call from another thread.

    Returns:
        None

    """
    _listener_manager.stop()


def _emit(event: HotkeyEvent) -> None:
    """Send a hotkey event to the GUI callback, if one is registered.

    Args:
        event (HotkeyEvent): What happened.

    Returns:
        None

    """
    callback = _event_callback
    if callback is None:
        return
    try:
        callback(event)
    except Exception:  # a GUI problem must never break the hotkeys
        logger.exception("Hotkey event callback failed.")


def _copy_hovered_item() -> tuple[Item | None, str]:
    """Copy the hovered item's text and parse it.

    The clipboard is cleared first so a failed copy can't be mistaken for the
    text of a previously copied item. The clipboard is read only once, per GGG's
    third-party policy ("reading from the screen or clipboard may only be performed
    once per manual key press").

    Returns:
        tuple[Item | None, str]: The parsed item (None if nothing usable was copied) and the copied text.

    """
    pyperclip.copy("")
    pyautogui.hotkey("ctrl", "c")
    time.sleep(_ITEM_COPY_DELAY)  # give the game time to put the item text on the clipboard
    text = pyperclip.paste() or ""
    if not text:
        return None, ""
    try:
        return Item.from_text(text=text), text
    except (ValueError, IndexError):
        logger.warning("Could not parse the copied item text: %s", text)
        return None, text


def _key_name(setting: str) -> str:
    """Return the key bound to a hotkey setting, for messages (e.g. "F1").

    Args:
        setting (str): KeySettings field, e.g. "copyitem_key".

    Returns:
        str: The key in upper case, or a generic name if settings aren't available.

    """
    try:
        return str(getattr(settings.settings_manager.settings.keys, setting)).upper()
    except AttributeError:
        return {"copyitem_key": "F1", "rightclick_key": "F2", "calcprice_key": "F3"}.get(setting, "the key")


def _is_price_box_text(text: str) -> bool:
    """Whether copied text is just a number, i.e. the open price dialog's price box, not an item.

    Args:
        text (str): Copied text.

    Returns:
        bool: True for a bare number such as "276".

    """
    stripped = text.strip()
    if not stripped or "\n" in stripped:
        return False
    try:
        parse_int_price(stripped)
    except ValueError:
        return False
    return True


def _handle_copy_item() -> None:
    """Copy the hovered item and remember its price and currency for F3.

    Returns:
        None

    """
    global _last_price, _last_type, _last_item_name
    item, text = _copy_hovered_item()
    note = item.note if item is not None else None
    if item is not None and note is not None and note.price is not None and note.currency:
        logger.info("Extracted price '%s' and currency '%s' from hovered item '%s'.", note.price, note.currency, item.name)
        with _state_lock:
            _last_price, _last_type, _last_item_name = note.price, note.currency, item.name
        _emit(
            HotkeyEvent(
                kind="copied",
                message=f"Copied {note.price} {currency_name(note.currency)}",
                item_name=item.name,
                old_price=note.price,
                old_currency=note.currency,
            ),
        )
        return
    with _state_lock:
        _last_price, _last_type, _last_item_name = None, None, None
    item_name = None
    if _is_price_box_text(text):
        message = f"{_key_name('copyitem_key')} copied the price box. Press it on the item before opening the price dialog."
    elif item is None:
        message = f"{_key_name('copyitem_key')} didn't copy an item. Hover the item first, with the price dialog closed."
    else:
        item_name = item.name or None
        message = f"{item.name or 'This item'} has no price yet. {_key_name('copyitem_key')} only reads listed items."
    logger.warning("%s Clipboard was %r.", message, text[:80])
    _emit(HotkeyEvent(kind="warning", message=message, item_name=item_name))


def _select_currency(old_currency: str | None, new_currency: str) -> bool:
    """Move the price dialog's currency dropdown from `old_currency` to `new_currency`.

    The dropdown can't be typed into, so it is moved with arrow keys by the difference
    between the two currencies' positions in the game's dropdown order.

    Args:
        old_currency (str | None): Currency the dropdown shows now.
        new_currency (str): Currency to select.

    Returns:
        bool: True if the dropdown was moved, False if a position is unknown.

    """
    order = constants.MERCHANT_CURRENCY_ORDER
    if old_currency not in order or new_currency not in order:
        logger.warning("Can't move the currency dropdown from %s to %s.", old_currency, new_currency)
        return False
    pyautogui.press("tab")  # focus the currency dropdown
    time.sleep(0.6)  # the dropdown needs a moment before it accepts arrow keys
    diff = order[new_currency] - order[old_currency]
    for _ in range(abs(diff)):
        pyautogui.press("down" if diff > 0 else "up")
        time.sleep(0.1)
    pyautogui.press("enter")  # confirm the dropdown selection
    return True


def currency_name(currency_id: str | None) -> str:
    """Return a currency's display name.

    Args:
        currency_id (str | None): Currency id, e.g. "chaos".

    Returns:
        str: The full name (e.g. "Chaos Orb"), the id if unknown, or "?" for None.

    """
    if currency_id is None:
        return "?"
    return constants.MERCHANT_CURRENCIES.get(currency_id, currency_id)


def _handle_calc_price(settings_manager: settings.SettingsManager) -> None:  # noqa: C901, PLR0915
    """Work out the new price for the open price dialog, paste it and, if needed, switch currency.

    When the price is already at the user's price floor nothing is pasted; a warning says so.

    Args:
        settings_manager (settings.SettingsManager): Settings to price with.

    Returns:
        None

    """
    global _last_price, _last_type, _last_item_name
    logic_settings = settings_manager.settings.logic
    currency_settings = settings_manager.settings.currency
    currencies = list(currency_settings.currencies)

    # Copy the (pre-selected) price in the dialog. Clear the clipboard first so that, if nothing is
    # copied (no dialog open), an old number left on the clipboard isn't mistaken for the price.
    pyperclip.copy("")
    pyautogui.hotkey("ctrl", "c")
    time.sleep(_ITEM_COPY_DELAY)  # give the game time to put the price on the clipboard
    with _state_lock:
        last_price, last_cur_type, item_name = _last_price, _last_type, _last_item_name

    try:
        raw_clip = pyperclip.paste()
        try:
            copied_price = parse_int_price(raw_clip)
        except ValueError:
            message = f"No price to lower. Open the price dialog ({_key_name('rightclick_key')}) first."
            logger.warning("%s Clipboard was '%s'.", message, raw_clip)
            _emit(HotkeyEvent(kind="warning", message=message, item_name=item_name))
            return

        if last_price is not None and last_price != copied_price:
            message = f"Price box says {copied_price}, but {_key_name('copyitem_key')} copied {last_price}. Copy this item first."
            logger.warning(message)
            _emit(HotkeyEvent(kind="warning", message=message, item_name=item_name))
            return

        if copied_price < 1:
            logger.error("Parsed price is less than 1 (%d). Aborting price calculation.", copied_price)
            return

        def _get_rate(*, from_currency: str, to_currency: str) -> float:
            return currency.get_exchange_rate(
                currency_settings.active_league,
                from_currency,
                to_currency,
                autoupdate=currency_settings.autoupdate,
            )

        # The currency is never guessed: the dropdown moves relative to the current currency,
        # so a wrong guess would select the wrong currency. Unknown currencies are only discounted in place.
        known_currency = last_cur_type if last_cur_type in currencies else None
        reprice = choose_reprice(
            price=copied_price,
            currency=known_currency,
            currencies=currencies,
            discount_percent=logic_settings.discount_percent,
            max_actual_discount=logic_settings.max_actual_discount,
            switch_currency_above=logic_settings.switch_currency_above,
            minimum_discount=logic_settings.minimum_discount,
            minimum_discount_currency=logic_settings.minimum_discount_currency,
            price_endings=logic_settings.price_endings,
            price_floor=logic_settings.price_floor,
            price_floor_currency=logic_settings.price_floor_currency,
            get_exchange_rate=_get_rate,
        )
        if isinstance(reprice, FloorStop):
            floor_text = f"{reprice.floor} {currency_name(reprice.currency)}"
            message = f"{item_name or 'This item'} is at your floor ({floor_text}). Vendor it or keep the price."
            logger.info("%s Price box was %d %s.", message, copied_price, last_cur_type)
            _emit(HotkeyEvent(kind="warning", message=message, item_name=item_name))
            return
        if reprice is None:
            if copied_price == 1 and last_cur_type is None:
                message = f"Can't lower a price of 1 without its currency. Press {_key_name('copyitem_key')} on the item before {_key_name('rightclick_key')}."
            elif copied_price == 1 and known_currency is None:
                message = f"{currency_name(last_cur_type)} isn't in your currency list, so 1 can't be converted."
            else:
                cur_text = f" {currency_name(last_cur_type)}" if last_cur_type else ""
                message = f"Can't lower {copied_price}{cur_text} within your {logic_settings.max_actual_discount}% largest cut."
            logger.info(message)
            _emit(HotkeyEvent(kind="warning", message=message, item_name=item_name))
            return

        new_currency = reprice.currency if reprice.currency != last_cur_type else None

        # Small delay before pasting to ensure the price dialog is ready for input
        time.sleep(logic_settings.price_delay)
        logger.info(
            "Pasting new price '%d', previous price was '%d'. (%.2f%%)",
            reprice.price,
            copied_price,
            reprice.cut_percent,
        )
        pyperclip.copy(str(reprice.price))
        pyautogui.hotkey("ctrl", "v")

        if new_currency is not None and not _select_currency(last_cur_type, new_currency):
            _emit(
                HotkeyEvent(
                    kind="warning",
                    message=f"Pasted {reprice.price}, but couldn't pick {currency_name(new_currency)} in the dropdown.",
                    item_name=item_name,
                ),
            )
            return

        if logic_settings.enter_after_calcprice:
            pyautogui.press("enter")  # confirm the new price

        new_cur = reprice.currency if reprice.currency is not None else last_cur_type
        old_text = f"{copied_price} {currency_name(last_cur_type)}" if last_cur_type else str(copied_price)
        new_text = f"{reprice.price} {currency_name(new_cur)}" if new_cur else str(reprice.price)
        _emit(
            HotkeyEvent(
                kind="repriced",
                message=f"{old_text} \u2192 {new_text} (\u2212{reprice.cut_percent:.0f}%)",
                item_name=item_name,
                old_price=copied_price,
                old_currency=last_cur_type,
                new_price=reprice.price,
                new_currency=new_cur,
                cut_percent=reprice.cut_percent,
            ),
        )
    finally:
        # The remembered price was used (or doesn't match); it's no longer valid.
        with _state_lock:
            _last_price, _last_type, _last_item_name = None, None, None


def _right_click() -> None:
    """Right-click the hovered item to open its price dialog.

    Returns:
        None

    """
    logger.info("Opening the price dialog with a right click.")
    # pydirectinput because pyautogui's right click doesn't register in the game on Windows
    if platform.system() == "Windows" and pydirectinput is not None:
        pydirectinput.rightClick()
    else:
        pyautogui.rightClick()


def _handle_dev_combo(settings_manager: settings.SettingsManager) -> None:
    """Developer mode: copy the item, open its price dialog and reprice it in one key press.

    This does three game actions and reads the clipboard twice in one press, which GGG's
    third-party policy doesn't allow. It only runs when the user turned developer mode on
    (off by default, behind a warning); the normal keys stay one action each.

    Args:
        settings_manager (settings.SettingsManager): Settings, passed on to the reprice step.

    Returns:
        None

    """
    logger.warning("Developer mode one-key reprice: copy, open and reprice in one press.")
    _handle_copy_item()
    with _state_lock:
        copied = _last_price is not None
    if not copied:
        return  # the copy step already told the user what went wrong; don't right-click blindly
    _right_click()
    time.sleep(settings_manager.settings.logic.combo_open_delay)  # let the price dialog open
    _handle_calc_price(settings_manager)


def _now() -> float:
    """Return the time for the double-press guard (tests replace this to move the clock).

    Returns:
        float: Seconds from `time.monotonic`.

    """
    return time.monotonic()


def reset_repeat_guard() -> None:
    """Forget the last reprice, so the next reprice key press always runs (any other hotkey does this).

    Returns:
        None

    """
    global _last_reprice_done  # noqa: PLW0603
    with _state_lock:
        _last_reprice_done = None


def _guarded_reprice(name: str, handler: Callable[[], None]) -> None:
    """Run a reprice key's handler, unless it's the second press of an accidental double tap.

    Args:
        name (str): KeySettings field of the pressed key, for the log.
        handler (Callable[[], None]): The key's handler.

    Returns:
        None

    """
    global _last_reprice_done  # noqa: PLW0603
    with _state_lock:
        done = _last_reprice_done
    since = _now() - done if done is not None else None
    if since is not None and since < REPRICE_REPEAT_GUARD:
        logger.info("Ignored %s: pressed %.2f s after the previous reprice finished (double tap).", _key_name(name), since)
        return
    try:
        handler()
    finally:
        with _state_lock:
            _last_reprice_done = _now()


def _show_window() -> None:
    """Ask the GUI to bring the PoEMarcut window to the front. Not a game action, so it works anywhere.

    Returns:
        None

    """
    logger.info("Show window key pressed.")
    _emit(HotkeyEvent(kind="show_window", message="Show PoEMarcut"))


def _current_bindings(settings_manager: settings.SettingsManager) -> dict[str, tuple[str, Any]] | None:
    """Return the parsed hotkey bindings, re-parsing only after the settings changed. Unset keys are left out.

    Args:
        settings_manager (settings.SettingsManager): Settings to read the keys from.

    Returns:
        dict[str, tuple[str, Any]] | None: KeySettings field -> parsed binding, or None if the keys can't be read.

    """
    try:
        key_strs: dict[str, str] = settings_manager.settings.keys.model_dump()
    except (AttributeError, TypeError, ValueError):
        logger.exception("Failed to read key strings from settings.")
        return None

    with _parsed_keys_lock:
        if _cached_key_strs != key_strs:
            _parsed_keys.clear()
            for k, v in key_strs.items():
                if not v:
                    continue  # an optional key that isn't set, e.g. show_window_key
                try:
                    _parsed_keys[k] = keyorkeycode_from_str(key_str=v)
                except ValueError:
                    logger.exception("Invalid hotkey binding '%s' for key '%s'; skipping.", v, k)
            _cached_key_strs.clear()
            _cached_key_strs.update(key_strs)
        return dict(_parsed_keys)


def on_release(  # noqa: C901, PLR0912
    key: Key | KeyCode | None,
) -> bool:
    """Handle pynput key release events.

    Args:
        key (Key | KeyCode | None): The released key.

    Returns:
        bool: True to continue listening, False to stop.

    """
    if key is None or not isinstance(key, (Key, KeyCode)):
        return True

    try:
        settings_manager: settings.SettingsManager = settings.settings_manager
        bindings = _current_bindings(settings_manager)
        if bindings is None:
            return True

        def _pressed(name: str) -> bool:
            binding = bindings.get(name)
            return binding is not None and binding_matches(event_key=key, binding=binding)

        if not is_poe_game_window():
            # Only the show window key works outside the game: it doesn't touch the game.
            if _pressed("show_window_key"):
                _show_window()
            return True

        if _pressed("copyitem_key"):
            reset_repeat_guard()  # another hotkey in between: the next reprice press isn't a double tap
            _handle_copy_item()
        elif _pressed("rightclick_key"):
            reset_repeat_guard()
            # Only right-click here: GGG's macro rules allow one game interaction per key press,
            # so copying the item (copyitem_key) stays a separate hotkey.
            _right_click()
        elif _pressed("calcprice_key"):
            _guarded_reprice("calcprice_key", lambda: _handle_calc_price(settings_manager))
        elif _pressed("combo_key"):
            if settings_manager.settings.logic.dev_mode:
                _guarded_reprice("combo_key", lambda: _handle_dev_combo(settings_manager))
            else:
                logger.debug("One-key reprice pressed while developer mode is off; ignored.")
        elif _pressed("enter_key"):
            reset_repeat_guard()
            if not settings_manager.settings.logic.enter_after_calcprice:
                pyautogui.press("enter")
        elif _pressed("stop_key"):
            logger.info("Stop key pressed, stopping listener.")
            return False
        elif _pressed("show_window_key"):
            _show_window()
    except (OSError, RuntimeError, ValueError, LookupError, TypeError, AttributeError):
        logger.exception("Error handling key release event.")
        _emit(HotkeyEvent(kind="error", message="Something went wrong. Details are in poemarcut.log (About tab, Open folder)."))
    return True


def keyorkeycode_from_str(key_str: str) -> tuple[str, Any]:
    """Convert a string representation of a key to a pynput Key or KeyCode.

    This is unfortunately necessary because pynput does not provide the from_char method for both.

    Args:
        key_str (str): The string representation of the key, e.g. 'f3', 'a', etc.

    Returns:
        Key | KeyCode: The corresponding Key or KeyCode object.

    """
    key_str = key_str.strip()
    # Support vk:<int> and scan:<int> formats for layout-independent bindings
    if key_str.startswith("vk:"):
        try:
            return ("vk", int(key_str.split(":", 1)[1]))
        except (ValueError, TypeError) as e:
            msg = f"Invalid vk binding: {key_str}"
            raise ValueError(msg) from e
    if key_str.startswith("scan:"):
        try:
            return ("scan", int(key_str.split(":", 1)[1]))
        except (ValueError, TypeError) as e:
            msg = f"Invalid scan binding: {key_str}"
            raise ValueError(msg) from e

    # Check if it's a special key in the Key enum
    try:
        special_key = getattr(Key, key_str.lower(), None)
        if special_key is not None:
            return ("special", special_key)
    except AttributeError as e:
        msg = f"Invalid key string: {key_str}"
        raise ValueError(msg) from e

    # Otherwise, treat it as a regular character key
    if len(key_str) != 1:
        msg = f"Invalid key string: {key_str}"
        raise ValueError(msg)
    # store char bindings as ('char', <single-char>)
    return ("char", key_str)
