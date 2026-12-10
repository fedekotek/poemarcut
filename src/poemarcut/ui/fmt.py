"""Text formatting shared by the window and the pop-up."""

from datetime import datetime

from poemarcut.history import short_month
from poemarcut.i18n import tr
from poemarcut.keyboard import currency_name

MINUS = "\u2212"  # typographic minus for cuts, e.g. "\u221210%"

SHORT_NAMES = {
    "divine": "Divine",
    "chaos": "Chaos",
    "exalted": "Exalted",
    "annul": "Annulment",
    "vaal": "Vaal",
    "alch": "Alchemy",
    "regal": "Regal",
    "transmute": "Transmutation",
    "aug": "Augmentation",
    "chance": "Chance",
    "artificers": "Artificer's",
    "mirror": "Mirror",
    "wisdom": "Wisdom",
}


def short_name(currency_id: str | None) -> str:
    """Return a compact currency name for tight spaces ("Chaos" for "Chaos Orb").

    Args:
        currency_id (str | None): Currency id.

    Returns:
        str: Short name.

    """
    if currency_id is None:
        return "?"
    if currency_id in SHORT_NAMES:
        return SHORT_NAMES[currency_id]
    return currency_name(currency_id).replace(" Orb of ", " ").replace("Orb of ", "").replace(" Orb", "")


def fmt_amount(value: float) -> str:
    """Format a currency amount with sensible precision.

    Args:
        value (float): Amount.

    Returns:
        str: e.g. "1,545", "53.2", "2.52".

    """
    if value >= 100:  # noqa: PLR2004
        return f"{value:,.0f}"
    if value >= 10:  # noqa: PLR2004
        return f"{value:,.1f}"
    return f"{value:,.2f}"


def fmt_age(seconds: float | None) -> str:
    """Describe an age in words.

    Args:
        seconds (float | None): Age in seconds.

    Returns:
        str: e.g. "just now", "12 min ago", "3 h ago".

    """
    if seconds is None:
        return tr("never")
    if seconds < 60:  # noqa: PLR2004
        return tr("just now")
    if seconds < 3600:  # noqa: PLR2004
        return tr("{n} min ago", n=int(seconds // 60))
    if seconds < 86400:  # noqa: PLR2004
        return tr("{n} h ago", n=int(seconds // 3600))
    return tr("{n} d ago", n=int(seconds // 86400))


def local_time(ts: float) -> datetime | None:
    """Convert a Unix time to local time, or None if it's out of range.

    Args:
        ts (float): Unix time.

    Returns:
        datetime | None: Local time.

    """
    try:
        return datetime.fromtimestamp(ts)  # noqa: DTZ006
    except (OverflowError, OSError, ValueError):
        return None


def day_month(when: datetime) -> str:
    """Format a date as day and short month, e.g. "8 Dec" ("8 dic" in Spanish).

    Args:
        when (datetime): The date.

    Returns:
        str: Day and month.

    """
    return f"{when.day} {short_month(when)}"


def clock(ts: float) -> str:
    """Format a Unix time as "14:02" (with the date when it isn't today).

    Args:
        ts (float): Unix time.

    Returns:
        str: e.g. "14:02" or "8 Dec 14:02"; "" if out of range.

    """
    when = local_time(ts)
    if when is None:
        return ""
    if when.date() == datetime.now().date():  # noqa: DTZ005
        return when.strftime("%H:%M")
    return f"{day_month(when)} {when.strftime('%H:%M')}"
