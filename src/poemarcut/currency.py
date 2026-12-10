"""PoE2 currency prices, leagues and icons from poe.ninja.

poe.ninja repackages GGG's hourly currency exchange data. Prices are kept in memory and in a
cache file per league (see `poemarcut.paths`), and only downloaded again when they are over an
hour old. If a download fails, the last saved prices are used and marked as such so the GUI can
warn about them.

Downloads run on the GUI's network worker. The hotkeys only read the prices held now
(`cached_prices`), so a key press never waits on the network.
"""

import contextlib
import json
import logging
import os
import re
import tempfile
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import MappingProxyType

import requests

from poemarcut import __version__, paths
from poemarcut.constants import S_IN_HOUR

USER_AGENT = "poemarcut/" + __version__ + " (+https://github.com/fedekotek/poemarcut)"

CURRENCY_API_URL = "https://poe.ninja/poe2/api/economy/exchange/current/overview"
LEAGUES_API_URL = "https://poe.ninja/poe2/api/data/index-state"
ICON_CDN_URL = "https://web.poecdn.com"

REFRESH_AFTER_S = S_IN_HOUR  # GGG updates the exchange data hourly
OLD_AFTER_S = 3 * S_IN_HOUR  # prices older than this get a warning in the GUI
RETRY_AFTER_FAILURE_S = 5 * 60  # don't retry a failed download on every refresh
DOWNLOAD_WAIT_S = 30.0  # longest a second caller waits for a download another caller already started
LOW_VOLUME_PRIMARY = 20.0  # traded volume, in the primary currency, below which a rate is flagged

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CurrencyInfo:
    """One currency's live price.

    Attributes:
        id: poe.ninja / trade id, e.g. "divine".
        name: Full name, e.g. "Divine Orb".
        value: Value in the league's primary currency (usually divines).
        volume: Traded volume in the primary currency, if poe.ninja reports it.
        image: Icon path on GGG's image server, if known.

    """

    id: str
    name: str
    value: float
    volume: float | None = None
    image: str | None = None


@dataclass(frozen=True)
class PriceData:
    """Prices for one league at one point in time.

    Attributes:
        league: League name.
        primary: Currency the values are expressed in (usually "divine").
        currencies: Prices by currency id.
        core: Ids poe.ninja treats as core currencies (their volume figures aren't comparable).
        fetched_at: Unix time the prices were downloaded, 0 if there are none.
        fetch_failed: True if the last download attempt failed (prices may be old or missing).

    """

    league: str
    primary: str = ""
    currencies: Mapping[str, CurrencyInfo] = field(default_factory=lambda: MappingProxyType({}))
    core: frozenset[str] = frozenset()
    fetched_at: float = 0.0
    fetch_failed: bool = False

    @property
    def has_prices(self) -> bool:
        """Whether any prices are available.

        Returns:
            bool: True if at least one currency has a price.

        """
        return bool(self.currencies)

    def age_seconds(self, now: float | None = None) -> float | None:
        """Return how old the prices are.

        Args:
            now (float | None): Current Unix time; defaults to the clock.

        Returns:
            float | None: Age in seconds, or None if there are no prices.

        """
        if not self.fetched_at:
            return None
        return max(0.0, (time.time() if now is None else now) - self.fetched_at)

    def is_old(self, now: float | None = None) -> bool:
        """Whether the prices are old enough to warn about.

        Args:
            now (float | None): Current Unix time; defaults to the clock.

        Returns:
            bool: True if there are no prices or they are older than `OLD_AFTER_S`.

        """
        age = self.age_seconds(now)
        return age is None or age > OLD_AFTER_S

    def is_low_volume(self, currency_id: str) -> bool:
        """Whether a currency trades too little for its rate to be reliable.

        Args:
            currency_id (str): Currency id.

        Returns:
            bool: True for non-core currencies with a reported volume below `LOW_VOLUME_PRIMARY`.

        """
        info = self.currencies.get(currency_id)
        if info is None or info.volume is None or currency_id in self.core:
            return False
        return info.volume < LOW_VOLUME_PRIMARY

    def rate(self, from_currency: str, to_currency: str) -> float:
        """Return how many `to_currency` one `from_currency` is worth.

        Args:
            from_currency (str): Currency id to convert from.
            to_currency (str): Currency id to convert to.

        Returns:
            float: Units of `to_currency` per one `from_currency`.

        Raises:
            LookupError: If there are no prices or a currency has no price.
            ValueError: If a price is not positive.

        """
        if not self.currencies:
            msg = f"No currency data available for league '{self.league}'"
            raise LookupError(msg)
        src = self.currencies.get(from_currency)
        dst = self.currencies.get(to_currency)
        if src is None:
            msg = f"Currency '{from_currency}' not found for league '{self.league}'"
            raise LookupError(msg)
        if dst is None:
            msg = f"Currency '{to_currency}' not found for league '{self.league}'"
            raise LookupError(msg)
        if src.value <= 0 or dst.value <= 0:
            msg = f"Invalid price for '{from_currency}' or '{to_currency}'"
            raise ValueError(msg)
        return src.value / dst.value


def parse_overview(league: str, data: object, fetched_at: float) -> PriceData | None:
    """Turn a poe.ninja exchange overview response into `PriceData`.

    Args:
        league (str): League name.
        data (object): Parsed JSON response.
        fetched_at (float): Unix time the response was downloaded.

    Returns:
        PriceData | None: The prices, or None if the response doesn't look like an overview.

    """
    if not isinstance(data, dict):
        return None
    core = data.get("core")
    lines = data.get("lines")
    if not isinstance(core, dict) or not isinstance(lines, list) or not core.get("primary"):
        return None
    items: dict[str, dict] = {}
    for item in [*(data.get("items") or []), *(core.get("items") or [])]:
        if isinstance(item, dict) and item.get("id"):
            items.setdefault(str(item["id"]), item)
    currencies: dict[str, CurrencyInfo] = {}
    for line in lines:
        if not isinstance(line, dict) or not line.get("id"):
            continue
        cur_id = str(line["id"])
        try:
            value = float(line.get("primaryValue"))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            continue
        volume_raw = line.get("volumePrimaryValue")
        try:
            volume = float(volume_raw) if volume_raw is not None else None
        except (TypeError, ValueError):
            volume = None
        item = items.get(cur_id, {})
        currencies[cur_id] = CurrencyInfo(
            id=cur_id,
            name=str(item.get("name") or cur_id),
            value=value,
            volume=volume,
            image=item.get("image"),
        )
    core_ids = frozenset(str(i.get("id")) for i in core.get("items") or [] if isinstance(i, dict))
    return PriceData(
        league=league,
        primary=str(core["primary"]),
        currencies=MappingProxyType(currencies),
        core=core_ids,
        fetched_at=fetched_at,
    )


def _write_text_atomic(path: Path, text: str) -> None:
    """Write a text file so a crash or a reader never sees it half written.

    The text goes to a temporary file in the same folder, is flushed to disk, then replaces the file.
    When Windows refuses the replace (PermissionError, e.g. an antivirus or another program has the
    file open), the file is written in place instead.

    Args:
        path (Path): File to write.
        text (str): Its new contents.

    Returns:
        None

    Raises:
        OSError: If the file can't be written at all.

    """
    tmp: Path | None = None
    try:
        fd, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
        tmp = Path(name)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(path)
        tmp = None
    except PermissionError:
        logger.warning("Could not replace %s in one step; writing it in place.", path)
        path.write_text(text, encoding="utf-8")
    finally:
        if tmp is not None:
            with contextlib.suppress(OSError):
                tmp.unlink()


def _cache_file(league: str) -> Path:
    """Return the cache file for a league's prices.

    Args:
        league (str): League name.

    Returns:
        Path: Cache file path.

    """
    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", league).strip("_") or "league"
    return paths.cache_dir() / f"prices-{safe}.json"


class CurrencyStore:
    """Thread-safe store of prices by league (the GUI and the hotkey worker both read it).

    The lock is only held to look at or change what is stored, never during a download, so
    `cached` (the hotkeys) always answers at once, even while the network worker downloads.
    """

    def __init__(self) -> None:
        """Create an empty store.

        Returns:
            None

        """
        self._lock = threading.Lock()
        self._by_league: dict[str, PriceData] = {}
        self._last_failure: dict[str, float] = {}
        self._in_flight: dict[str, threading.Event] = {}  # league -> set when its running download ends

    def clear(self) -> None:
        """Forget prices held in memory (cache files are kept).

        Returns:
            None

        """
        with self._lock:
            self._by_league.clear()
            self._last_failure.clear()

    def _held(self, league: str) -> PriceData | None:
        """Return the prices held for a league, loading the cache file into memory the first time. Hold the lock.

        Args:
            league (str): League name.

        Returns:
            PriceData | None: The prices, or None if there are none in memory or in the cache file.

        """
        current = self._by_league.get(league)
        if current is None:
            current = self._read_cache(league)
            if current is not None:
                self._by_league[league] = current
        return current

    def cached(self, league: str) -> PriceData:
        """Return the prices held now, old ones included, without downloading or waiting for a download.

        Args:
            league (str): League name.

        Returns:
            PriceData: The prices (empty, `has_prices` False, if there are none yet).

        """
        with self._lock:
            return self._held(league) or PriceData(league=league)

    def get(self, league: str, *, update: bool = True, force: bool = False) -> PriceData:
        """Return prices for a league, downloading them if they are over an hour old.

        The download runs outside the lock, so `cached` readers never wait for it. A caller that
        wants a download while one is already running for the league waits for that one's result
        instead of downloading again.

        Args:
            league (str): League name.
            update (bool): Allow downloading when the prices are old.
            force (bool): Download now, whatever the age (the Refresh button).

        Returns:
            PriceData: The prices. Check `has_prices` and `fetch_failed`.

        """
        with self._lock:
            now = time.time()
            current = self._held(league)
            fresh = current is not None and current.has_prices and (current.age_seconds(now) or 0) < REFRESH_AFTER_S
            if not force and (fresh or not update):
                return current or PriceData(league=league)
            if not force and now - self._last_failure.get(league, 0.0) < RETRY_AFTER_FAILURE_S:
                return current or PriceData(league=league, fetch_failed=True)
            running = self._in_flight.get(league)
            done = threading.Event()
            if running is None:
                self._in_flight[league] = done
        if running is not None:
            running.wait(DOWNLOAD_WAIT_S)
            with self._lock:
                return self._held(league) or PriceData(league=league, fetch_failed=True)
        downloaded: PriceData | None = None
        try:
            downloaded = self._download(league)
        finally:
            with self._lock:
                if self._in_flight.get(league) is done:
                    del self._in_flight[league]
                result = self._store_download(league, downloaded, now)
            done.set()
        return result

    def _store_download(self, league: str, downloaded: PriceData | None, attempted_at: float) -> PriceData:
        """Keep a download's result: the new prices, or the old ones marked as failed to update. Hold the lock.

        Args:
            league (str): League name.
            downloaded (PriceData | None): The downloaded prices, or None if the download failed.
            attempted_at (float): Unix time the download started, so a failure isn't retried at once.

        Returns:
            PriceData: What is held for the league now.

        """
        if downloaded is not None:
            self._by_league[league] = downloaded
            self._last_failure.pop(league, None)
            return downloaded
        self._last_failure[league] = attempted_at
        fallback = replace(self._held(league) or PriceData(league=league), fetch_failed=True)
        self._by_league[league] = fallback
        return fallback

    @staticmethod
    def _read_cache(league: str) -> PriceData | None:
        """Load a league's prices from its cache file.

        Args:
            league (str): League name.

        Returns:
            PriceData | None: Cached prices, or None if missing or unreadable.

        """
        path = _cache_file(league)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            mtime = path.stat().st_mtime
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            logger.exception("Could not read price cache %s", path)
            return None
        return parse_overview(league, data, mtime)

    @staticmethod
    def _download(league: str) -> PriceData | None:
        """Download a league's prices from poe.ninja and save them to the cache file.

        Args:
            league (str): League name.

        Returns:
            PriceData | None: The prices, or None if the download failed or returned nothing usable.

        """
        logger.info("Downloading PoE2 currency prices for '%s' from poe.ninja", league)
        try:
            response = requests.get(
                CURRENCY_API_URL,
                params={"league": league, "type": "Currency"},
                headers={"User-Agent": USER_AGENT},
                timeout=5,
            )
            response.raise_for_status()
            data = response.json()
        except (requests.RequestException, ValueError):
            logger.exception("Error downloading prices from poe.ninja")
            return None
        prices = parse_overview(league, data, time.time())
        if prices is None or not prices.has_prices:
            logger.error("poe.ninja returned no usable prices for league '%s'", league)
            return None
        path = _cache_file(league)
        try:
            _write_text_atomic(path, json.dumps(data))
        except OSError:
            logger.exception("Could not write price cache %s", path)
        return prices


def get_prices(league: str, *, autoupdate: bool = True, force: bool = False) -> PriceData:
    """Return prices for a league (see `CurrencyStore.get`).

    Args:
        league (str): League name.
        autoupdate (bool): Allow downloading when the prices are over an hour old.
        force (bool): Download now.

    Returns:
        PriceData: The prices.

    """
    return store.get(league, update=autoupdate, force=force)


def cached_prices(league: str) -> PriceData:
    """Return the prices held now for a league, never downloading (what a hotkey press uses).

    Args:
        league (str): League name.

    Returns:
        PriceData: The prices, possibly old or empty (see `CurrencyStore.cached`).

    """
    return store.cached(league)


_current_leagues: set[str] = set()  # leagues poe.ninja lists as running now, from the last get_leagues()


def current_leagues() -> set[str]:
    """Return the leagues poe.ninja listed as running now in the last downloaded league list.

    Returns:
        set[str]: League names (empty before the first successful download).

    """
    return set(_current_leagues)


def get_leagues() -> list[str] | None:
    """Return PoE2 trade leagues poe.ninja has prices for, current ones first.

    Also remembers which of them are running now (see `current_leagues`).

    Returns:
        list[str] | None: League names, or None if the list couldn't be downloaded.

    """
    try:
        response = requests.get(LEAGUES_API_URL, headers={"User-Agent": USER_AGENT}, timeout=5)
        response.raise_for_status()
        data = response.json()
    except (requests.RequestException, ValueError):
        logger.exception("Error downloading the league list from poe.ninja")
        return None
    if not isinstance(data, dict):
        return None
    names: list[str] = []
    current: set[str] = set()
    for group in ("economyLeagues", "oldEconomyLeagues"):
        for league in data.get(group) or []:
            if isinstance(league, dict) and league.get("name") and not league.get("isPrivate"):
                name = str(league["name"])
                if group == "economyLeagues":
                    current.add(name)
                if name not in names:
                    names.append(name)
    if names:
        _current_leagues.clear()
        _current_leagues.update(current)
    return names or None


def icon_file(currency_id: str, image_path: str | None) -> Path | None:
    """Return a currency's icon file, downloading it from GGG's image server once.

    Args:
        currency_id (str): Currency id, used as the file name.
        image_path (str | None): Icon path from poe.ninja (relative to GGG's image server).

    Returns:
        Path | None: The icon file, or None if it isn't cached and couldn't be downloaded.

    """
    folder = paths.cache_dir() / "icons"
    folder.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", currency_id)
    target = folder / f"{safe}.png"
    if target.exists() and target.stat().st_size > 0:
        return target
    if not image_path:
        return None
    if image_path.startswith("http") and not image_path.startswith(ICON_CDN_URL + "/"):
        return None  # only GGG's image server
    url = image_path if image_path.startswith("http") else ICON_CDN_URL + image_path
    try:
        response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=5)
        response.raise_for_status()
    except requests.RequestException:
        logger.warning("Could not download icon for %s", currency_id)
        return None
    try:
        target.write_bytes(response.content)
    except OSError:
        logger.exception("Could not save icon for %s", currency_id)
        return None
    return target


# Module-level store shared by the GUI and the hotkey worker.
store = CurrencyStore()
