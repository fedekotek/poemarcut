# PoE Marcut (Path of Exile 2 Market Cut)

> **This is a fork** of [PoEMarcut by cdrg](https://github.com/cdrg/poemarcut), modified by [fedekotek](https://github.com/fedekotek) in 2026. It's Path of Exile 2 only, with a new interface, smarter currency switching, reprice history and more. Free software under GPLv3, like the original.

You log in for the day and your merchant tabs are full of things that didn't sell. Price checking each one again is a waste of an evening.

PoEMarcut does the maths instead. Hover an item, press F1, F2, F3, and its price drops by the percentage you set. Move to the next item. Do it each time you log in until things sell, or get cheap enough to vendor.

**[Download the latest release](https://github.com/fedekotek/poemarcut/releases/latest)** (Windows, Path of Exile 2).

<p align="center">
  <img src="docs/screenshots/overview.png" width="760" alt="Overview: what F3 turns a price of 1 into in each of your currencies, with live poe.ninja prices, reprice stats and the latest reprices">
</p>

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/guide.png" alt="The built-in guide, step by step"><br><sub><b>Guide</b>: the four presses, shown with your own keys and prices.</sub></td>
    <td width="50%"><img src="docs/screenshots/history.png" alt="History: every reprice by day, with search and CSV export"><br><sub><b>History</b>: every reprice by day, what you gave up this week, and items that aren't selling.</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/screenshots/pricing.png" alt="Pricing settings with live explanations"><br><sub><b>Pricing</b>: how big a cut, when to switch currency, and limits, explained with today's prices.</sub></td>
    <td width="50%"><img src="docs/screenshots/currencies.png" alt="Currencies: league, your currencies sorted by live value"><br><sub><b>Currencies</b>: your league and currencies, sorted by live value.</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/screenshots/hotkeys.png" alt="Hotkeys: the game keys, PoEMarcut's own keys and developer mode"><br><sub><b>Hotkeys</b>: rebind any key; the game keys are kept apart from PoEMarcut's own.</sub></td>
    <td width="50%"><img src="docs/screenshots/light.png" alt="Overview in the light theme with the gold accent"><br><sub><b>Appearance</b>: dark or light, mono or gold.</sub></td>
  </tr>
</table>

<sub>Screenshots use example history.</sub>

## Quick start
1. Download `poemarcut.exe` and run it. Windows may say it doesn't recognise the app, because it isn't code-signed: click **More info**, then **Run anyway**.
2. The first time, a short **Guide** opens. Leave it open, go into the game and follow along; each step ticks off as you do it.
3. For each item: hover it in your merchant tab, then
   - `F1` copies its price and currency (nothing shows in game),
   - `F2` opens its price dialog (a right-click works too),
   - `F3` types the new price, switches currency if it should, and confirms.

A small note by the cursor tells you what F1 copied and what F3 did. Once an item has been lowered before, it also says how often ("lowered 3 times", in amber from the third time), so you can see what isn't selling before you cut it again.

`F6` pauses the hotkeys. Switch them back on at the bottom of the sidebar, or from the tray icon's menu. The keys only work while Path of Exile 2 is the window in front. You can rebind all of them on the **Hotkeys** page.

## How F3 picks the new price
F3 aims for your **Discount** (10% by default). Prices are whole numbers, so the real cut is usually a little more or less.

1. **Same currency first.** If the item's own currency can be cut by at least half the discount and at most **Switch currency above** (25% by default), F3 picks the price closest to the discount. `100 chaos` becomes `90 chaos`; `5 chaos` becomes `4 chaos` (−20%).
2. **Then cheaper currencies.** Otherwise it goes down your currency list, most valuable first, and uses the first one that can. `1 divine` becomes `4 chaos` (−22%), and `2 divine` becomes `9 chaos` (−12%) rather than `1 divine` (−50%).
3. **Otherwise the closest it can get**, as long as that isn't more than **Largest cut** (50% by default). `2 exalted` becomes `1 exalted`. If even that is too much, F3 leaves the price alone.

Without F1, F3 doesn't know the currency. It still lowers the number but won't switch currency.

Two optional limits on the Pricing page:
- **Minimum cut** always takes off at least a set amount, e.g. 1 chaos, even past the largest cut.
- **Price floor** is a line F3 never crosses, e.g. 5 exalted. It cuts down to the floor at most, then tells you the item is there so you can vendor it or leave it.

### Price endings
**Exact** (the default) uses the price above. **Ends in 9** nudges it just under a round number (`90` → `89`, `1000` → `999`), and **Round** takes it down to one (`484` → `480`). Either only kicks in when it takes off at most 3% more of the old price, or 1 unit. They never raise a price, and do nothing under 10.

Why only round numbers: large field studies find that buyers react to the *leftmost digit* of a price (Lyft rides, used cars, supermarket scanner data). So `99` against `100` matters, but `86` against `89` doesn't. The wider claim that "prices ending in 9 sell more" holds up poorly in meta-analyses, and nobody has tested it in game markets, so Exact stays the default. Sources:
- List, Muir, Pope & Sun (2023), "Left-Digit Bias at Lyft", *Review of Economic Studies* 90(6).
- Strulov-Shlain (2023), "More Than a Penny's Worth: Left-Digit Bias and Firm Pricing", *Review of Economic Studies* 90(5).
- Lacetera, Pope & Sydnor (2012), "Heuristic Thinking and Limited Attention in the Car Market", *American Economic Review* 102(5).
- Anderson & Simester (2003), "Effects of $9 Price Endings on Retail Sales", *Quantitative Marketing and Economics* 1.
- Troll et al. (2024), meta-analysis of just-below pricing (69 studies), *Journal of Consumer Psychology* 34(2).

## The pages
**Overview** shows what F3 would turn a price of 1 into for each of your currencies, using live poe.ninja prices. Below that: a box to try any price, your stats (this session, today, all time, average cut) and the latest reprices.

**History** lists every reprice by day, with search and CSV export. It also shows what you gave up each day this week, the currencies you cut most, and items you've lowered 3 or more times, which probably aren't selling. When you quit after repricing, a note in the corner sums up the session.

**Pricing** is everything above: the discount, when to switch currency, the largest cut, price endings and the two limits.

**Currencies** is where you pick your league (the current challenge league is picked for you the first time) and the currencies F3 may switch between. Add any merchant currency, like Annulment or Vaal. The list sorts itself by live price, and the add box tells you where a new currency would go and whether F3 would ever use it. Currencies that barely trade are tagged **Low volume**, because their price is less reliable. Items priced in a currency that isn't on your list are lowered in their own currency.

Playing more than one league? Turn on **Separate settings for each league**, and each league keeps its own Pricing settings and currency list.

**Hotkeys** has the game keys (copy, open, reprice, confirm) and PoEMarcut's own keys: pause, and an optional **Show PoEMarcut** key that brings the window to the front from anywhere, the game included. If you'd rather press Enter yourself, turn off **Reprice also confirms** and use `F4` after F3. A second F3 within 0.6 s is ignored, so a double tap can't cut twice.

**General** covers start-up (start with Windows, start in the tray), the window (always on top, minimize to tray), feedback (pop-ups, and optional sounds for when pop-ups can't show over a fullscreen game), and sharing: **Export…** saves your pricing, currencies, hotkeys and window choices to a file a friend can **Import…**. League, delays, start-up and developer mode are never in that file.

**Appearance** switches between Dark and Light, and between a plain Mono accent and a PoE-style Gold. It also switches the language between English and Español, after a restart (the first start follows Windows).

**Guide** replays the walkthrough. **About** shows your version and checks GitHub for a newer one. When there is one, **Update now** downloads it, checks it against the checksum GitHub publishes, swaps it in and restarts. If anything goes wrong it opens the release page instead.

While the game isn't running, the sidebar says **Waiting for PoE2**. It finds out by looking at the names of running programs every few seconds, and never touches the game itself.

## GGG's rules
PoEMarcut is built to follow [GGG's third-party tool policy](https://www.pathofexile.com/developer/docs#policy). You press every key yourself, each key always does the same thing, each press does one thing in the game, and the clipboard is read at most once per press. GGG hasn't reviewed or approved this tool. This is our reading of their policy, so use it at your own risk. The rules, word for word:

> Macros must be invoked manually by the user (automated invocations such as but not limited to: timers, reacting to file changes, or from reading the screen are not allowed).
>
> Each macro invocation must have one set function (it cannot cycle between actions).
>
> The resulting function may only perform one action that interacts with the game (sending a single chat message or command counts as one action).
>
> Reading from the screen or clipboard may only be performed once per manual key press.

### Developer mode (at your own risk)
**Hotkeys → Developer mode** adds one key (F5 by default) that copies, opens and reprices in a single press. That's three game actions and two clipboard reads per press, which **breaks the rules above and can get your account banned**. It's off by default, asks you to confirm before it turns on, and the sidebar shows when it's on. F1, F2 and F3 keep working one step at a time either way.

This product isn't affiliated with or endorsed by Grinding Gear Games in any way.

## Where your files live
Settings, history, the price cache, currency icons and the log are in `%APPDATA%\PoEMarcut` (**About → Open folder**). A `settings.yaml` from an older version, sitting next to the exe, is copied over once, and old PoE1/PoE2 settings are converted.

## Credits
- The original [PoEMarcut](https://github.com/cdrg/poemarcut) is by **cdrg**. Support them on [ko-fi](https://ko-fi.com/I2I7ROZFD) or [Patreon](https://patreon.com/cdrpt), or join their [Discord](https://discord.gg/gRMjT5gVms).
- Inspired by the proof of concept by [@nickycakes](https://github.com/nickycakes/poe2price).
- Currency prices and icons come from [poe.ninja](https://poe.ninja) and GGG's image server. The font is [Inter](https://rsms.me/inter/) (SIL Open Font License, `assets/fonts/OFL.txt`).

## License
GPLv3, see [LICENSE](LICENSE). Original work by cdrg; this fork was modified by fedekotek in 2026 (the commit history has every change).

## Running from source
You need Python 3.12 or newer and [Poetry](https://python-poetry.org/docs/).

1. Download or clone this repository.
2. In its folder, run `poetry install` once.
3. Start the app with `poetry run python src/poemarcut_gui.py`.

On a fresh Windows PC: install Python from the Microsoft Store, then in a terminal run `python -m pip install --user pipx`, `pipx ensurepath` and `pipx install poetry`, and carry on from step 1.

To build the exe yourself, run `poetry run build` on Windows. It runs the tests, then writes `dist/poemarcut.exe`. Every push to GitHub also builds the exe (under the run's **Artifacts**), and pushing a `v*` tag publishes a release.
