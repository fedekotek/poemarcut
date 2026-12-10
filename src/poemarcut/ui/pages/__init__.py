"""The window's pages: Overview, Pricing, Currencies, Hotkeys and General (WindowPage), and their base, Page.

Each page lives in its own module; this package re-exports their names, so `from poemarcut.ui.pages import X` works.
"""

from poemarcut.ui.pages.base import Page
from poemarcut.ui.pages.currencies import CurrenciesPage, CurrencyListView
from poemarcut.ui.pages.general import WindowPage
from poemarcut.ui.pages.hotkeys import APP_KEYS, HOTKEYS, HOTKEYS_SUBTITLE, HotkeysPage
from poemarcut.ui.pages.overview import (
    LadderView,
    OverviewPage,
    RecentView,
    TryResult,
    UpdatedLabel,
)
from poemarcut.ui.pages.pricing import (
    DEFAULT_FLOOR,
    ENDING_SAMPLES,
    PricingPage,
    ending_hint,
)

__all__ = [
    "APP_KEYS",
    "DEFAULT_FLOOR",
    "ENDING_SAMPLES",
    "HOTKEYS",
    "HOTKEYS_SUBTITLE",
    "CurrenciesPage",
    "CurrencyListView",
    "HotkeysPage",
    "LadderView",
    "OverviewPage",
    "Page",
    "PricingPage",
    "RecentView",
    "TryResult",
    "UpdatedLabel",
    "WindowPage",
    "ending_hint",
]
