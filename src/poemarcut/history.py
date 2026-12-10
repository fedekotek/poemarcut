"""Every reprice F3 makes, saved to ``history.jsonl`` in the app folder, plus stats over it."""

import csv
import json
import logging
import math
import time
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from poemarcut import paths
from poemarcut.i18n import N_, tr

logger = logging.getLogger(__name__)

FILE_NAME = "history.jsonl"
MAX_ENTRIES = 20000  # older entries are dropped when the file is compacted
STUCK_AFTER = 3  # an item repriced this many times probably isn't selling
STUCK_DAYS = 7  # only recent reprices count: an item that sold weeks ago isn't stuck
SPARK_DAYS = 14
WEEK_DAYS = 7  # the History page's "This week": today and the 6 days before
MIN_TIME = 946684800.0  # 2000-01-01; saved times outside this range are treated as corrupt
MAX_TIME = 4102444800.0  # 2100-01-01
# Day and month names in the UI's language (strftime would follow the C locale, so always English).
MONTHS = (N_("Jan"), N_("Feb"), N_("Mar"), N_("Apr"), N_("May"), N_("Jun"), N_("Jul"), N_("Aug"), N_("Sep"), N_("Oct"), N_("Nov"), N_("Dec"))
WEEKDAYS = (N_("Mon"), N_("Tue"), N_("Wed"), N_("Thu"), N_("Fri"), N_("Sat"), N_("Sun"))  # datetime.weekday() order
WEEKDAY_NAMES = (N_("Monday"), N_("Tuesday"), N_("Wednesday"), N_("Thursday"), N_("Friday"), N_("Saturday"), N_("Sunday"))


def _text(value: object) -> str | None:
    """Return a saved text field, or None if it's empty or not text.

    Args:
        value (object): Saved value.

    Returns:
        str | None: The text.

    """
    return value if isinstance(value, str) and value else None


def _finite(value: object) -> float | None:
    """Return a saved number as a finite float, or None if it's missing.

    Args:
        value (object): Saved value.

    Returns:
        float | None: The number.

    Raises:
        ValueError: If the value is NaN or infinite.

    """
    if value is None:
        return None
    number = float(value)  # type: ignore[arg-type]
    if not math.isfinite(number):
        msg = f"not a finite number: {value!r}"
        raise ValueError(msg)
    return number


@dataclass(frozen=True)
class Entry:
    """One reprice.

    Attributes:
        at: Unix time of the reprice.
        item_name: Item name, if F1 copied it.
        old_price: Price before.
        old_currency: Currency before (None when F1 wasn't used).
        new_price: Price after.
        new_currency: Currency after (None when unknown).
        cut_percent: Real value cut, in percent.
        league: League whose prices were used.
        old_value: Old price in the league's primary currency (usually divines), if known.
        new_value: New price in the primary currency, if known.
        item_text: The item's full text as F1 copied it, if known.

    """

    at: float
    item_name: str | None
    old_price: int
    old_currency: str | None
    new_price: int
    new_currency: str | None
    cut_percent: float
    league: str = ""
    old_value: float | None = None
    new_value: float | None = None
    item_text: str | None = None

    @property
    def kind(self) -> str:
        """Event kind, so entries can be shown like hotkey events.

        Returns:
            str: Always "repriced".

        """
        return "repriced"

    @property
    def switched_currency(self) -> bool:
        """Whether the reprice moved to another currency.

        Returns:
            bool: True if both currencies are known and differ.

        """
        return self.old_currency is not None and self.new_currency is not None and self.old_currency != self.new_currency

    @property
    def value_cut(self) -> float:
        """Value given up by the reprice, in the primary currency at the prices of that moment.

        Returns:
            float: Old value minus new value (never negative), or 0 when either value is unknown.

        """
        if self.old_value is None or self.new_value is None:
            return 0.0
        return max(0.0, self.old_value - self.new_value)

    @classmethod
    def from_dict(cls, data: dict) -> "Entry | None":
        """Build an entry from a saved line, or None if it's malformed.

        Args:
            data (dict): Parsed JSON line.

        Returns:
            Entry | None: The entry.

        """
        try:
            at = float(data["at"])
            if not MIN_TIME <= at <= MAX_TIME:
                return None
            return cls(
                at=at,
                item_name=_text(data.get("item_name")),
                old_price=int(data["old_price"]),
                old_currency=_text(data.get("old_currency")),
                new_price=int(data["new_price"]),
                new_currency=_text(data.get("new_currency")),
                cut_percent=_finite(float(data["cut_percent"])) or 0.0,
                league=str(data.get("league") or ""),
                old_value=_finite(data.get("old_value")),
                new_value=_finite(data.get("new_value")),
                item_text=_text(data.get("item_text")),
            )
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
            return None


@dataclass(frozen=True)
class Stats:
    """Numbers shown on Overview and History.

    Attributes:
        session: Reprices since the app started.
        today: Reprices today (local time).
        all_time: Reprices in the saved history.
        avg_cut: Average cut this session (or overall if none this session), in percent.
        avg_scope: What `avg_cut` covers: "session", "all" (no reprices this session) or "" (none at all).
        switched: Reprices that moved to another currency, this session.
        per_day: Reprices per day for the last `SPARK_DAYS` days, oldest first, today last.
        value_cut_today: Value given up today, in the primary currency (usually divines).
        value_cut_session: Value given up this session, in the primary currency.
        first_at: Time of the oldest saved reprice, or None.
        stuck: Items repriced `STUCK_AFTER`+ times in the last `STUCK_DAYS` days, most first: (name, count, latest entry).

    """

    session: int = 0
    today: int = 0
    all_time: int = 0
    avg_cut: float | None = None
    avg_scope: str = ""
    switched: int = 0
    per_day: tuple[int, ...] = ()
    value_cut_today: float = 0.0
    value_cut_session: float = 0.0
    first_at: float | None = None
    stuck: tuple[tuple[str, int, Entry], ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class Day:
    """Reprices on one local day.

    Attributes:
        day: The day.
        reprices: Number of reprices.
        value_cut: Value given up, in the primary currency (usually divines) at the prices of each reprice.

    """

    day: date
    reprices: int = 0
    value_cut: float = 0.0


@dataclass(frozen=True)
class Week:
    """The last `WEEK_DAYS` days of reprices, for the History page's "This week".

    Attributes:
        days: One per day, oldest first, today last; days without reprices are included.
        currencies: Listing currency (before the cut) and its number of reprices, most first.
            Reprices whose currency is unknown (F1 wasn't used) aren't counted here.

    """

    days: tuple[Day, ...]
    currencies: tuple[tuple[str, int], ...] = ()

    @property
    def reprices(self) -> int:
        """Total reprices in the week.

        Returns:
            int: Number of reprices.

        """
        return sum(d.reprices for d in self.days)

    @property
    def value_cut(self) -> float:
        """Total value given up in the week.

        Returns:
            float: Value in the primary currency.

        """
        return sum(d.value_cut for d in self.days)

    def share(self, count: int) -> float:
        """Return a count as a share of the week's reprices.

        Args:
            count (int): Number of reprices, e.g. one currency's.

        Returns:
            float: Share between 0 and 1 (0 for an empty week).

        """
        total = self.reprices
        return count / total if total else 0.0


class History:
    """The saved reprices, oldest first."""

    def __init__(self, path: Path | None = None) -> None:
        """Create the history (call `load` to read the file).

        Args:
            path (Path | None): File to use; defaults to ``history.jsonl`` in the app folder.

        Returns:
            None

        """
        self.path = path if path is not None else paths.app_dir() / FILE_NAME
        self.entries: list[Entry] = []
        self.session_start = time.time()

    def load(self) -> None:
        """Read the saved history, skipping malformed lines.

        Returns:
            None

        """
        entries: list[Entry] = []
        try:
            with self.path.open(encoding="utf-8", errors="replace") as f:  # a corrupt file must not stop the app
                for line in f:
                    line = line.strip()  # noqa: PLW2901
                    if not line:
                        continue
                    try:
                        data = json.loads(line)
                    except (ValueError, RecursionError):
                        continue
                    entry = Entry.from_dict(data) if isinstance(data, dict) else None
                    if entry is not None:
                        entries.append(entry)
        except FileNotFoundError:
            pass
        except OSError:
            logger.exception("Could not read the reprice history %s", self.path)
        entries.sort(key=lambda e: e.at)
        self.entries = entries[-MAX_ENTRIES:]

    def add(self, entry: Entry) -> None:
        """Record a reprice and append it to the file.

        Args:
            entry (Entry): The reprice.

        Returns:
            None

        """
        self.entries.append(entry)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(asdict(entry)) + "\n")
        except OSError:
            logger.exception("Could not save the reprice history %s", self.path)
        if len(self.entries) > MAX_ENTRIES * 1.1:
            self.entries = self.entries[-MAX_ENTRIES:]
            self._rewrite()

    def times_lowered(self, item_name: str | None, league: str | None = None) -> int:
        """Count the saved reprices of an item (by name), in one league or all of them.

        Args:
            item_name (str | None): Item name, as F1 copied it.
            league (str | None): Only count reprices in this league; None for every league.

        Returns:
            int: Number of reprices, 0 when the name is unknown.

        """
        if not item_name:
            return 0
        return sum(1 for e in self.entries if e.item_name == item_name and (league is None or e.league == league))

    def last_lowered(self, item_name: str | None, league: str | None = None) -> float | None:
        """Return when an item (by name) was last repriced, in one league or any of them.

        Args:
            item_name (str | None): Item name, as F1 copied it.
            league (str | None): Only look at reprices in this league; None for every league.

        Returns:
            float | None: Unix time of the latest reprice, or None if it was never lowered or the name is unknown.

        """
        if not item_name:
            return None
        return next((e.at for e in reversed(self.entries) if e.item_name == item_name and (league is None or e.league == league)), None)

    def _rewrite(self) -> None:
        """Write all entries to the file again (after dropping old ones), atomically so a crash can't lose them.

        Returns:
            None

        """
        try:
            paths.write_text_atomic(self.path, "".join(json.dumps(asdict(e)) + "\n" for e in self.entries))
        except OSError:
            logger.exception("Could not save the reprice history %s", self.path)

    def remove(self, entry: Entry) -> bool:
        """Delete one reprice and save the rest.

        Args:
            entry (Entry): The reprice to delete (an entry from `entries`, or an equal one).

        Returns:
            bool: True if it was found and deleted.

        """
        index = next((i for i, e in enumerate(self.entries) if e is entry), None)
        if index is None:
            index = next((i for i, e in enumerate(self.entries) if e == entry), None)
        if index is None:
            return False
        del self.entries[index]
        self._rewrite()
        return True

    def clear(self) -> None:
        """Delete the saved history.

        Returns:
            None

        """
        self.entries = []
        try:
            self.path.unlink(missing_ok=True)
        except OSError:
            logger.exception("Could not delete the reprice history %s", self.path)

    def recent(self, limit: int) -> list[Entry]:
        """Return the latest reprices, newest first.

        Args:
            limit (int): How many.

        Returns:
            list[Entry]: Entries.

        """
        return list(reversed(self.entries[-limit:])) if limit > 0 else []

    def export_csv(self, path: Path) -> None:
        """Write the history to a CSV file, newest first.

        Args:
            path (Path): Target file.

        Returns:
            None

        """
        with path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(
                ["time", "item", "old_price", "old_currency", "new_price", "new_currency", "cut_percent", "league", "old_value_div", "new_value_div"]
            )
            for e in reversed(self.entries):
                writer.writerow(
                    [
                        datetime.fromtimestamp(e.at).isoformat(timespec="seconds"),  # noqa: DTZ006 - local time is what the user expects
                        e.item_name or "",
                        e.old_price,
                        e.old_currency or "",
                        e.new_price,
                        e.new_currency or "",
                        f"{e.cut_percent:.2f}",
                        e.league,
                        "" if e.old_value is None else f"{e.old_value:.6g}",
                        "" if e.new_value is None else f"{e.new_value:.6g}",
                    ]
                )

    def stats(self, now: float | None = None) -> Stats:
        """Work out the stats.

        Args:
            now (float | None): Current Unix time; defaults to the clock.

        Returns:
            Stats: The numbers.

        """
        now = time.time() if now is None else now
        today = datetime.fromtimestamp(now).date()  # noqa: DTZ006
        first_day = today - timedelta(days=SPARK_DAYS - 1)
        per_day = dict.fromkeys((first_day + timedelta(days=i) for i in range(SPARK_DAYS)), 0)
        session = [e for e in self.entries if e.at >= self.session_start]
        stuck_since = now - STUCK_DAYS * 86400
        value_cut_today = 0.0
        names: Counter[str] = Counter()
        latest: dict[str, Entry] = {}
        for e in self.entries:
            day = datetime.fromtimestamp(e.at).date()  # noqa: DTZ006
            if day in per_day:
                per_day[day] += 1
            if day == today:
                value_cut_today += e.value_cut
            if e.item_name and e.at >= stuck_since:
                names[e.item_name] += 1
                latest[e.item_name] = e
        cuts = [e.cut_percent for e in (session or self.entries)]
        scope = "session" if session else ("all" if cuts else "")
        stuck = tuple((name, count, latest[name]) for name, count in names.most_common() if count >= STUCK_AFTER)
        value_cut_session = sum(max(0.0, e.old_value - e.new_value) for e in session if e.old_value is not None and e.new_value is not None)
        return Stats(
            session=len(session),
            today=per_day[today],
            all_time=len(self.entries),
            avg_cut=sum(cuts) / len(cuts) if cuts else None,
            avg_scope=scope,
            switched=sum(1 for e in session if e.switched_currency),
            per_day=tuple(per_day.values()),
            value_cut_today=value_cut_today,
            value_cut_session=value_cut_session,
            first_at=self.entries[0].at if self.entries else None,
            stuck=stuck,
        )

    def week(self, now: float | None = None, league: str | None = None) -> Week:
        """Sum up the last `WEEK_DAYS` days: reprices and value given up per day, and the currencies cut most.

        Args:
            now (float | None): Current Unix time; defaults to the clock.
            league (str | None): Only count reprices in this league; None for every league.

        Returns:
            Week: Per-day totals (today last) and listing currencies, most reprices first.

        """
        now = time.time() if now is None else now
        today = datetime.fromtimestamp(now).date()  # noqa: DTZ006
        first_day = today - timedelta(days=WEEK_DAYS - 1)
        counts = dict.fromkeys((first_day + timedelta(days=i) for i in range(WEEK_DAYS)), 0)
        values = dict.fromkeys(counts, 0.0)
        currencies: Counter[str] = Counter()
        for e in self.entries:
            if league is not None and e.league != league:
                continue
            day = datetime.fromtimestamp(e.at).date()  # noqa: DTZ006
            if day not in counts:
                continue
            counts[day] += 1
            values[day] += e.value_cut
            if e.old_currency:
                currencies[e.old_currency] += 1
        return Week(
            days=tuple(Day(d, counts[d], values[d]) for d in counts),
            currencies=tuple(sorted(currencies.items(), key=lambda kv: (-kv[1], kv[0]))),
        )


def short_month(day: date) -> str:
    """Return a date's short month name in the UI's language.

    Args:
        day (date): The date.

    Returns:
        str: e.g. "Dec" ("dic" in Spanish).

    """
    return tr(MONTHS[day.month - 1])


def short_weekday(day: date) -> str:
    """Return a date's short weekday name in the UI's language.

    Args:
        day (date): The date.

    Returns:
        str: e.g. "Mon" ("lun" in Spanish).

    """
    return tr(WEEKDAYS[day.weekday()])


def day_label(day: date, today: date) -> str:
    """Name a day for group headers.

    Args:
        day (date): The day.
        today (date): Today.

    Returns:
        str: "Today", "Yesterday", "Monday" (this week) or "Mon 8 Dec" / "8 Dec 2025".

    """
    if day == today:
        return tr("Today")
    if day == today - timedelta(days=1):
        return tr("Yesterday")
    if today - day < timedelta(days=7):
        return tr(WEEKDAY_NAMES[day.weekday()])
    if day.year == today.year:
        return f"{short_weekday(day)} {day.day} {short_month(day)}"
    return f"{day.day} {short_month(day)} {day.year}"
