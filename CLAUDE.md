# PoEMarcut — notes for Claude

Fork of `cdrg/poemarcut` (upstream). Windows desktop tool for Path of Exile 1 & 2: hover an item in a
merchant tab, press hotkeys, and it re-prices the item down by a configured % (TOS-compliant: one server
action per keypress). Python 3.12–3.14, PyQt6 GUI, Poetry, built to a single `.exe` with PyInstaller.

## Layout
- `src/poemarcut_gui.py` — main entry (PyQt6 `PoEMarcutGUI`, ~2.5k lines): settings sidebar, currency
  table, league picker, tray icon, hotkey toggle. Network calls (leagues, prices, GitHub update check) are
  deferred to after first show.
- `src/poemarcut_cli.py` — legacy console entry.
- `src/poemarcut/keyboard.py` — pynput listener; `on_release` dispatches hotkeys:
  F1 copy item (ctrl+c → parse price/currency), F2 right-click (open price dialog), F3 calc + paste new
  price (+ optional enter), F4 enter, F6 stop. Gated by `focus.is_poe_game_window()`.
- `src/poemarcut/logic.py` — **pure** pricing math (discount %, max actual discount, minimum discount,
  converting down the currency chain). Most behaviour changes land here; keep it side-effect free.
- `src/poemarcut/item.py` — parses copied item text (`Item.from_text`, `parse_int_price`).
- `src/poemarcut/currency.py` — poe.ninja exchange data + GGG league APIs, cached to `<league>-<game>.yaml`
  in CWD (1h TTL); exchange rates and currency ordering.
- `src/poemarcut/settings.py` — pydantic models (`KeySettings`, `LogicSettings`, `GuiSettings`,
  `CurrencySettings`) persisted to `settings.yaml` in CWD; `SettingsManager` (QObject, emits on change).
- `src/poemarcut/constants.py` — merchant-tab currency ids/names and dropdown prefixes per game, PoE exe names.
- `src/poemarcut/focus.py` — Win32 foreground-process check (always True off Windows).
- `src/pyinstaller.py` — `poetry run build`: runs tests, then builds `dist/poemarcut.exe` + zip.

## Running tests (Linux cloud container)
Always go through Poetry. The venv uses `/usr/bin/python3.12` (it has tkinter, which pyautogui needs on
Linux); Qt needs a virtual display:

```bash
QT_QPA_PLATFORM=offscreen xvfb-run -a poetry run pytest -q
```

If the venv is missing: `poetry env use /usr/bin/python3.12 && poetry install`. System deps:
`libegl1 libgl1 libxkbcommon0 libfontconfig1 libdbus-1-3 xvfb xauth python3-tk`.

GUI tests must use the `qapp` fixture (`tests/conftest.py`) and must not depend on a real `settings.yaml`.

## GGG third-party policy (hard constraint)
https://www.pathofexile.com/developer/docs#policy — breaking it risks account bans for users.
- Each hotkey is manually invoked, has one set function, and performs **one action that interacts with
  the game**. Don't merge hotkeys (e.g. copy item + right-click in one press); F1/F2/F3 are split on purpose.
- Read the clipboard/screen at most **once per key press** (no polling loops).
- Hotkey handlers run on a single worker thread, never in the pynput callback: on Windows that thread
  services the global keyboard hook, and blocking it lags every key press on the PC (doubled letters).
- No timers, auto-repeat, screen-reaction or memory reading. `tests/test_keyboard_currency_switch.py`
  asserts the F1/F2 parts of this.

## Conventions
- Lint/format: ruff, effectively `select = ALL` with inline `# noqa` where needed; Google-style docstrings
  with `Args:` / `Returns:` on every function. Match the existing style; don't mass-reformat (the repo is
  not `ruff format`-clean and line length is long).
- Version lives in both `pyproject.toml` and `src/poemarcut/__init__.py` — bump together.
- Hotkey/clipboard/Win32 behaviour can't be exercised here; cover logic in `logic.py`/`item.py` with unit
  tests and say clearly what still needs a manual check on Windows in-game.
- Upstream links (`cdrg/poemarcut` in README, `update.py`, `USER_AGENT`) point at the original repo on
  purpose; don't change them unless asked.
