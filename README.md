# PoE Marcut (Path of Exile 2 Market Cut)

> **This is a fork** of [PoEMarcut by cdrg](https://github.com/cdrg/poemarcut), modified by [fedekotek](https://github.com/fedekotek) in 2026: Path of Exile 2 only, a new interface, smarter currency conversion, reprice history and more. Free software under GPLv3, like the original.

You log in to PoE for the day and you have a bunch of unsold items in your merchant tabs.

Are you going to price check every single one of them again? No way, total waste of time.

Instead, PoEMarcut does the math for you in quickly adjusting item prices downward. Hover over an item, press F1, F2, F3 to reduce its price by the % you set. Repeat on the next item. Do it every time you log on until items sell or they reach nothing and you vendor them.

**[Download the latest release](https://github.com/fedekotek/poemarcut/releases/latest)** (Windows, Path of Exile 2).

<p align="center">
  <img src="docs/screenshots/overview.png" width="760" alt="Overview: what F3 turns a price of 1 into in each of your currencies, with live poe.ninja prices, reprice stats and the latest reprices">
</p>

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/guide.png" alt="The built-in guide, step by step"><br><sub><b>Guide</b>: the four presses, step by step, with your own keys and prices.</sub></td>
    <td width="50%"><img src="docs/screenshots/history.png" alt="History: every reprice by day, with search and CSV export"><br><sub><b>History</b>: every reprice by day, with search, export and items that aren't selling.</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/screenshots/pricing.png" alt="Pricing settings with live explanations"><br><sub><b>Pricing</b>: discount, when to switch currency and price endings, explained with today's prices.</sub></td>
    <td width="50%"><img src="docs/screenshots/currencies.png" alt="Currencies: league, your currencies sorted by live value"><br><sub><b>Currencies</b>: your league and currencies, sorted by live value.</sub></td>
  </tr>
</table>

<sub>Screenshots use example history.</sub>

## Usage
**First time?** PoEMarcut opens on a short **Guide** that walks through the presses per item. Try it in game while the guide is open and each step ticks off as you go. Reopen it any time from the sidebar or **How to use** on the Hotkeys page.

1. Run `poemarcut.exe`. After the guide, the window opens on **Overview**, which shows what F3 does to a price of 1 in each of your currencies, with live poe.ninja prices.
2. Hover your mouse cursor over an item in a merchant tab.
3. Press `F1` to copy the item's price and currency. Nothing visible happens in-game.
4. Press `F2` (or right-click) to open the item's price dialog.
5. Press `F3` to set the new price, switch currency if needed, and confirm.

A small pop-up near the cursor shows what F1 copied and what F3 did, including how many times PoEMarcut has lowered that item ("lowered 3 times", amber from the third time). F1 also says when it was last lowered ("lowered 3 times · last 2 d ago"), so you can spot an item that isn't selling before you cut it again. Turn these off in **Window**; problems always show. **Window → Sounds** (off by default) plays a soft click after each copy and reprice and a low tone when something goes wrong, handy when the pop-up can't show over the game. `F6` pauses the hotkeys; the switch at the bottom of the sidebar, or **Hotkeys on** in the tray icon's right-click menu, turns them back on. The keys only work while Path of Exile 2 is the active window, and you can rebind them in **Hotkeys**.

While the game isn't running, the card at the bottom of the sidebar says **Waiting for PoE2** with a grey dot instead of the green one. It only looks at the names of running programs every few seconds, never at the game itself.

If you'd rather confirm yourself, turn off **Reprice also confirms** in **Hotkeys** and press `F4` (Enter) after F3.

Without `F1` the item's currency is unknown, so F3 still lowers the number but never switches currency.

Pressing F3 twice by accident only cuts once: a second press within 0.6 s of the first one finishing is ignored (pressing F1 or F2 in between always counts as a new item).

Set a **Show PoEMarcut** key in **Hotkeys** (off by default) to bring the window to the front from any app, the game included, even when it's hidden in the tray.

### How F3 picks the new price
F3 aims for the discount (default 10%) and only uses whole numbers, so the real cut is usually a bit more or less.

1. It first tries the item's own currency. If it can cut there by between half the discount and **Switch currency above** (default 25%), it uses the price closest to the discount. E.g. `100 chaos` → `90 chaos`, `5 chaos` → `4 chaos` (−20%).
2. Otherwise it tries each cheaper currency in your list, most valuable first (by live price, whatever order you added them in), and takes the first one that can. E.g. `1 divine` → `4 chaos` (−22%), `2 divine` → `9 chaos` (−12%) instead of `1 divine` (−50%).
3. If no currency can, it uses the price closest to the discount, as long as it doesn't cut more than **Largest cut** (default 50%). E.g. `2 exalted` → `1 exalted`.

An optional **Minimum discount** (an amount in a chosen currency) is always taken off, even past the largest cut. The discount can't be set above **Switch currency above** or **Largest cut**.

An optional **Price floor** (e.g. never below `5 exalted`) is never crossed, not even for the minimum discount: F3 cuts down to the floor at most, then tells you the item is at your floor instead of cutting further, so you can vendor it or keep the price.

### Price endings
**Exact** (default) uses the price above. **Ends in 9** then drops it just below a round number (`90` → `89`, `1000` → `999`) and **Round** drops it to a round number (`484` → `480`), but only when that takes off at most 3% more of the old price (or 1 unit). They never raise the price and do nothing below 10.

Why this is the rule: in large field studies buyers react to the *leftmost digit* of a price (Lyft rides, used cars, supermarket scanner data), so `99` vs `100` matters but `86` vs `89` doesn't. The broader "prices ending in 9 sell more" claim is weak in meta-analyses, and nobody has studied it in game markets, so Exact stays the default. Sources:
- List, Muir, Pope & Sun (2023), "Left-Digit Bias at Lyft", *Review of Economic Studies* 90(6).
- Strulov-Shlain (2023), "More Than a Penny's Worth: Left-Digit Bias and Firm Pricing", *Review of Economic Studies* 90(5).
- Lacetera, Pope & Sydnor (2012), "Heuristic Thinking and Limited Attention in the Car Market", *American Economic Review* 102(5).
- Anderson & Simester (2003), "Effects of $9 Price Endings on Retail Sales", *Quantitative Marketing and Economics* 1.
- Troll et al. (2024), meta-analysis of just-below pricing (69 studies), *Journal of Consumer Psychology* 34(2).

### Currencies
Pick your league at the top of **Currencies** (the current challenge league is picked for you on first start). Add any merchant currency (Annulment, Vaal, …) there too. F3 only switches between currencies on your list; items priced in other currencies are lowered in their own currency. The list sorts itself by live price, and the add box tells you where a currency will go and whether F3 would use it. Currencies that barely trade are tagged **Low volume**, since their rate is less reliable.

Playing more than one league? Turn on **Separate settings for each league** (off by default) and each league keeps its own **Pricing** settings and currency list. Switching league saves the current ones for the league you leave and brings back the new league's; a league you haven't used yet starts with the current ones. Turning it off keeps the current league's settings for every league.

### Appearance
**Appearance** switches the window between **Dark** (the default, easy on the eyes next to the game) and **Light**, and the accent between **Mono** and a PoE-style **Gold** for primary buttons, switches, the selected page and the Guide's current step. Changes apply right away, pop-ups included, and a small preview shows the combination.

### History and stats
Every price F3 lowers is saved to `history.jsonl`. **Overview** shows reprices this session, today (with a 14-day trend), all time and your average cut, plus the latest reprices. **History** lists everything by day with search, shows items you've lowered 3+ times (probably not selling), and exports to CSV. When you quit after lowering something, a pop-up in the corner of the screen sums up the session for a few seconds ("42 items lowered · 1.30 Divine given up · average cut 12%"); click it to close right away.

**History → This week** shows the value you gave up each day over the last 7 days as small bars (hover one for that day's reprices), next to the currencies you cut most.

### About and updates
**About** checks this fork's GitHub releases for a newer version (a dot appears next to About when one is out), links to this fork and the original project, and explains the GGG rules below with quotes.

When a newer version is out, **About → Update now** downloads the new `poemarcut.exe`, checks it against the SHA-256 checksum GitHub lists for the release, swaps it in (the old one stays as `poemarcut.old.exe` until the next start) and restarts PoEMarcut. If the download fails or can't be verified, it opens the release page instead; running from source, the button just opens the release page.

## GGG TOS Compliance
Built to follow [GGG's third-party tool policy](https://www.pathofexile.com/developer/docs#policy). Each hotkey is pressed by you, does one set thing and performs one action in the game, and the clipboard is read at most once per key press. You have to invoke each step on each item you want to reprice. The optional Show PoEMarcut key only brings PoEMarcut's own window forward and sends nothing to the game. GGG hasn't reviewed or approved this tool; this is our reading of their policy, so use it at your own risk. The policy, word for word:

> Macros must be invoked manually by the user (automated invocations such as but not limited to: timers, reacting to file changes, or from reading the screen are not allowed).
>
> Each macro invocation must have one set function (it cannot cycle between actions).
>
> The resulting function may only perform one action that interacts with the game (sending a single chat message or command counts as one action).
>
> Reading from the screen or clipboard may only be performed once per manual key press.

### Developer mode (use at your own risk)
**Hotkeys → Developer mode** adds a one-key reprice (F5 by default) that copies the item, opens its price dialog and reprices it in a single press. That is three game actions and two clipboard reads per key press, which **breaks the policy above and can get your account banned**. It's off by default, asks you to confirm before it turns on (also when you turn it on from the tray menu), and the sidebar shows when it's on. F1, F2 and F3 keep working one action at a time either way. Don't turn it on unless you accept that risk.

This product isn't affiliated with or endorsed by Grinding Gear Games in any way.

## Installation / Running

Download `poemarcut.zip` (or just `poemarcut.exe`) from this fork's [GitHub Releases](https://github.com/fedekotek/poemarcut/releases/latest) and run `poemarcut.exe`. Windows may warn that the app is unrecognised because it isn't code-signed; choose **More info → Run anyway**. Every push also builds `poemarcut.exe` in GitHub Actions (download it from the run's **Artifacts**), and `v*` tags publish a release.

Alternatively [run the source from the command line](#running-from-the-command-line) with python.

## Settings
Everything is set in the window and saved to `settings.yaml` in `%APPDATA%\PoEMarcut`, together with the price cache, currency icons, `history.jsonl` and `poemarcut.log` (**About → Open folder**). A `settings.yaml` from an older version in the folder you start the app from is copied over once, and old PoE1/PoE2 settings are converted.

To share your setup, **Window → Settings file → Export…** saves your pricing, currency list, hotkeys and window choices (always on top, minimize to tray, pop-ups, sounds) to a readable `.yaml` file (or `.json`) that a friend loads with **Import…**. What belongs to one PC is left out and stays as it is on import: league and league list, paste and dialog delays, window position and size, start-up options, automatic price updates and per-league settings. Developer mode is never exported or imported, so a file can't turn it on. Import checks the whole file first; if anything is wrong it says what and changes nothing.

## Credits
- The original [PoEMarcut](https://github.com/cdrg/poemarcut) is by **cdrg**. Support them on [ko-fi](https://ko-fi.com/I2I7ROZFD) or [Patreon](https://patreon.com/cdrpt), or join their [Discord](https://discord.gg/gRMjT5gVms).
- Inspired by the proof-of-concept by [@nickycakes](https://github.com/nickycakes/poe2price).
- Currency prices and icons from [poe.ninja](https://poe.ninja) and GGG's image server; fonts are [Inter](https://rsms.me/inter/) (SIL Open Font License, `assets/fonts/OFL.txt`).

## License
GPLv3, see [LICENSE](LICENSE). Original work by cdrg; this fork was modified by fedekotek in 2026 (see the commit history for every change).

## Advanced

### Running from the command line
Recommend running with `poetry`, eg `poetry run python src/poemarcut_gui.py`

- Download the repository via one of the options in the green Code button on Github (zip, clone, etc).

- Before first use, initialize poetry's venv by running `poetry install` in the repo directory.

- If needed, [install poetry](https://python-poetry.org/docs/) (via pipx) or use your own python venv of choice.

#### Full Windows instructions
1. Install Python 3.12 or 3.13 from the Microsoft Store app, if you don't already have it installed.
2. Open terminal
3. `python -m pip install --user pipx` to get pipx
4. `.\pipx.exe ensurepath`
5. `pipx install poetry` to get poetry
6. Download/clone source from github somewhere
7. `poetry install` in the source folder to initialize poetry environment for the folder
8. `poetry run python src/poemarcut_gui.py`

### Building
Run `poetry run build` on Windows (runs the tests, then builds `dist/poemarcut.exe`).
