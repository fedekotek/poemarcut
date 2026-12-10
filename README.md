# PoE Marcut (Path of Exile 1 and 2 Market Cut)
You log in to PoE for the day and you have a bunch of unsold items in your merchant tabs.

Are you going to price check every single one of them again? No way, total waste of time.

Instead, PoEMarcut does the math for you in quickly adjusting item prices downward. Hover over an item, press F2+F3 to reduce its price by the % you set. Repeat on the next item. Do it every time you log on until items sell or they reach nothing and you vendor them.

[![ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/I2I7ROZFD) / [![patreon](https://github.com/user-attachments/assets/d52158fe-389c-446e-9054-867f88c5462e)](https://patreon.com/cdrpt) / [![discord](https://cdn.prod.website-files.com/6257adef93867e50d84d30e2/66e3d74e9607e61eeec9c91b_Logo.svg)](https://discord.gg/gRMjT5gVms)

## Usage
1. Run `poemarcut.exe`. The GUI window will open. Configure settings to your liking.
2. Hover your mouse cursor over an item in a merchant tab.
3. Press `F1` (default) to copy the item's current price and currency.
4. Press `F2` (default) or `right-click` to open the item price dialog.
5. Press `F3` (default) to adjust the price text downward by 10% (default) and close the dialog.
   (F3 can also switch to a cheaper currency in your list when that gets closer to the 10% cut, see below.)

- `F1` is needed for currency conversion: without it the item's currency is unknown, so prices are still reduced but never converted to another currency.
   
Press `F6` (default) to disable hotkeys if desired. Hotkeys can be toggled from the GUI.

### How F3 picks the new price
F3 aims for the discount percent (default 10%) and only uses whole numbers, so the real cut is usually a bit more or less.

1. It first tries the item's own currency. If it can cut there by between half the discount and `switch_currency_above` (default 25%), it uses the price closest to the discount. E.g. `100 chaos` → `90 chaos`, `5 chaos` → `4 chaos` (-20%).
2. Otherwise it tries each cheaper currency in your list, most valuable first (by live exchange rate, whatever order the list is in), and takes the first one that can. E.g. `1 divine` → `4 chaos` (-22%), `2 divine` → `9 chaos` (-12%) instead of `1 divine` (-50%).
3. If no currency can, it uses the price closest to the discount, as long as it doesn't cut more than `max_actual_discount` (default 50%). E.g. `2 exalted` → `1 exalted`.

An optional `minimum_discount` (an amount in a chosen currency) is always taken off, even past `max_actual_discount`.

A list of currency conversions is also displayed per current poe.ninja economy data.

## GGG TOS Compliance
Completely [GGG TOS policy compliant](https://www.pathofexile.com/developer/docs#policy) and legal. The tool is a simple keyboard macro that only performs one 'server action' per key press, following the policy.
You have to invoke each action of the tool on each item you want to reprice.

This product isn't affiliated with or endorsed by Grinding Gear Games in any way.

## Installation / Running

Download from [Github Releases](https://github.com/cdrg/poemarcut/releases/latest). Run `poemarcut.exe`.

Alternatively [run the source from the command line](https://github.com/cdrg/poemarcut#running-from-the-command-line) with python.

## Settings
Settings such as hotkeys, price adjustment percentage, leagues, etc can be edited in the GUI and are stored in `settings.yaml`.

`settings.yaml` is created with defaults if it doesn't exist at start.

This plain-text file can be edited with any text editor and contains descriptions of each setting.

## Credits
Inspired by the proof-of-concept by [@nickycakes](https://github.com/nickycakes/poe2price)

## Advanced

### Running from the command line
Recommend running with `poetry`, eg `poetry run python poemarcut_gui.py`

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
8. `poetry run python poemarcut_gui.py` (or `poemarcut_cli.py`)

### Building
Run `poetry run build`.
