"""Constants for PoEMarcut."""

from types import MappingProxyType

S_IN_HOUR = 3600

# Mapping of PoE2 merchant tab currency trade id (poe.ninja id) to full name, in the order of the
# merchant tab's currency dropdown. F3 moves the dropdown with arrow keys by the difference in position,
# so this order must match the game.
MERCHANT_CURRENCIES = MappingProxyType(
    {
        "exalted": "Exalted Orb",
        "greater-exalted-orb": "Greater Exalted Orb",
        "perfect-exalted-orb": "Perfect Exalted Orb",
        "divine": "Divine Orb",
        "chaos": "Chaos Orb",
        "greater-chaos-orb": "Greater Chaos Orb",
        "perfect-chaos-orb": "Perfect Chaos Orb",
        "alch": "Orb of Alchemy",
        "annul": "Orb of Annulment",
        "regal": "Regal Orb",
        "greater-regal-orb": "Greater Regal Orb",
        "perfect-regal-orb": "Perfect Regal Orb",
        "transmute": "Orb of Transmutation",
        "greater-orb-of-transmutation": "Greater Orb of Transmutation",
        "perfect-orb-of-transmutation": "Perfect Orb of Transmutation",
        "aug": "Orb of Augmentation",
        "greater-orb-of-augmentation": "Greater Orb of Augmentation",
        "perfect-orb-of-augmentation": "Perfect Orb of Augmentation",
        "chance": "Orb of Chance",
        "vaal": "Vaal Orb",
        "artificers": "Artificer's Orb",
        "fracturing-orb": "Fracturing Orb",
        "mirror": "Mirror of Kalandra",
        "wisdom": "Scroll of Wisdom",
    }
)

# Position of each currency in the merchant tab's dropdown.
MERCHANT_CURRENCY_ORDER = MappingProxyType({cur: i for i, cur in enumerate(MERCHANT_CURRENCIES)})

# Known Path of Exile Windows game client executable basenames, including standalone, Steam, Epic Games
# Store and Kakao Games versions, normalized to lowercase. The PoE1-style names stay because PoE2 clients
# can use them too.
POE_GAME_EXECUTABLES = frozenset(
    {
        "pathofexile.exe",
        "pathofexile_x64.exe",
        "pathofexilesteam.exe",
        "pathofexile_x64steam.exe",
        "pathofexile_kg.exe",
        "pathofexile_x64_kg.exe",
        "pathofexile_egs.exe",
        "pathofexile_x64_egs.exe",
        "pathofexile2.exe",
        "pathofexile2_x64.exe",
        "pathofexile2steam.exe",
        "pathofexile2_x64steam.exe",
        "pathofexile2_egs.exe",
        "pathofexile2_x64_egs.exe",
    }
)
