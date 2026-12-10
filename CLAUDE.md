# PoEMarcut — notes for Claude

Fork of `cdrg/poemarcut` (upstream). Windows desktop tool for **Path of Exile 2 only** (PoE1 support was
removed on purpose): hover an item in a merchant tab, press hotkeys, and it re-prices the item down by a
configured % (TOS-compliant: one game action per keypress). Python 3.12–3.14, PyQt6 GUI, Poetry, built to
a single `.exe` with PyInstaller (locally, or by `.github/workflows/build.yml` on every push).

## Layout
- `src/poemarcut_gui.py` — entry point: logging to `poemarcut.log`, fonts, style sheet, window, tray,
  `--minimized` (used by start with Windows). Network work starts after the window shows.
- `src/poemarcut/ui/` — the GUI, a frameless painted window in a dark "shadcn/Profound" style:
  `theme.py` (colours, Inter fonts in `assets/fonts`, painting helpers, style sheet), `widgets.py`
  (IconStore for poe.ninja currency icons, Panel/SettingRow, Toggle, Segmented, CurrencyCombo,
  HotkeyField), `controller.py` (app state: prices, leagues, hotkeys, recent events; network on a worker
  thread, results back via signals), `pages.py` (Overview, Pricing, Currencies, Hotkeys, Window),
  `window.py` (MainWindow, sidebar, title bar, tray), `toast.py` (pop-up after F1/F3), `snackbar.py` (in-window
  message, e.g. refresh result), `stats.py` (stat tiles, reprice row painting), `history_page.py` (+ `week_view.py`: "This week" bars and "Cut most"),
  `about_page.py` (update check, links, GGG policy quotes; keep the quotes verbatim), `fmt.py`.
- `src/poemarcut/history.py` — every F3 reprice appended to `history.jsonl` (`History`, `Entry`, `Stats`).
- `src/poemarcut/keyboard.py` — pynput listener; `on_release` dispatches hotkeys on a worker thread:
  F1 copy item (ctrl+c → parse price/currency), F2 right-click (open price dialog), F3 calc + paste new
  price (+ optional enter), F4 enter, F6 stop. Gated by `focus.is_poe_game_window()`. Reports what
  happened to the GUI as `HotkeyEvent`s.
- `src/poemarcut/logic.py` — **pure** pricing math: `choose_reprice` (discount %, switch-currency
  threshold, max cut, minimum discount, converting down the user's currencies by live value) and price
  endings (`charm_price`/`round_price`: only lower, ≤3% extra or 1 unit, ≥10). Most behaviour changes
  land here; keep it side-effect free.
- `src/poemarcut/item.py` — parses copied item text (`Item.from_text`, `parse_int_price`).
- `src/poemarcut/currency.py` — poe.ninja PoE2 prices (`PriceData`: values, volume, icons, age),
  `CurrencyStore` (memory + JSON cache, 1h refresh, falls back to old prices on failure), leagues from
  poe.ninja `index-state`, icon downloads from web.poecdn.com.
- `src/poemarcut/settings.py` — pydantic models (`KeySettings`, `LogicSettings`, `GuiSettings`,
  `CurrencySettings`) persisted to `settings.yaml`; `migrate_legacy` converts old PoE1/PoE2 files;
  `SettingsManager.update(section, **changes)` validates, saves and emits `settings_changed`.
- `src/poemarcut/paths.py` — per-user folder `%APPDATA%\PoEMarcut` (settings, cache, icons, log);
  `POEMARCUT_HOME` overrides it (tests set it in `conftest.py`).
- `src/poemarcut/startup.py` — start with Windows (HKCU Run key).
- `src/poemarcut/constants.py` — PoE2 merchant-tab currency ids/names in dropdown order, PoE exe names.
- `src/poemarcut/focus.py` — Win32 foreground-process check, and `is_poe_running` (process names only, for the
  sidebar's "Waiting for PoE2"); both always True off Windows.
- `src/poemarcut/update.py` — GitHub release check against this fork (`fedekotek/poemarcut`): `check_for_update()`
  returns latest / available / no releases / failed. It only sees published releases (push a `v*` tag).
- `src/pyinstaller.py` — `poetry run build`: runs tests (skip with `POEMARCUT_SKIP_TESTS=1`), then
  builds `dist/poemarcut.exe` + zip.

## Running tests (Linux cloud container)
Always go through Poetry. The venv uses `/usr/bin/python3.12` (it has tkinter, which pyautogui needs on
Linux); Qt needs a virtual display:

```bash
QT_QPA_PLATFORM=offscreen xvfb-run -a poetry run pytest -q
```

If the venv is missing: `poetry env use /usr/bin/python3.12 && poetry install`. System deps:
`libegl1 libgl1 libxkbcommon0 libfontconfig1 libdbus-1-3 xvfb xauth python3-tk`.

GUI tests must use the `qapp` fixture (`tests/conftest.py`) and must not depend on a real `settings.yaml`.

To look at the real window: install `libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libxcb-xkb1
libxkbcommon-x11-0`, run under `xvfb-run -a -s "-screen 0 1920x1080x24"` (xcb, not offscreen, which caps
the screen at 800x600), set `POEMARCUT_HOME` to a scratch folder and save `MainWindow.grab()`.

## GGG third-party policy (hard constraint)
https://www.pathofexile.com/developer/docs#policy — breaking it risks account bans for users.
- Each hotkey is manually invoked, has one set function, and performs **one action that interacts with
  the game**. Don't merge hotkeys (e.g. copy item + right-click in one press); F1/F2/F3 are split on purpose.
- Read the clipboard/screen at most **once per key press** (no polling loops).
- Hotkey handlers run on a single worker thread, never in the pynput callback: on Windows that thread
  services the global keyboard hook, and blocking it lags every key press on the PC (doubled letters).
- No timers, auto-repeat, screen-reaction or memory reading. `tests/test_keyboard_currency_switch.py`
  asserts the F1/F2 parts of this.
- The controller's 5 s game check timer only lists process names (`focus.is_poe_running`) for the sidebar
  status; it never touches the game, so it isn't a game action. Keep it that way (no window, screen or memory access).
- **Developer mode** (`LogicSettings.dev_mode`, `KeySettings.combo_key`, `keyboard._handle_dev_combo`) is the one
  deliberate exception, added at the user's request: F5 does copy + right-click + reprice in one press. It must
  stay **off by default**, behind the confirm dialog quoting GGG's rule, with the sidebar/About warning while on.
  Never turn it on by default, never extend it (no repeat, no auto-trigger), and keep the normal keys compliant
  in every mode. `tests/test_dev_mode.py` asserts the combo key does nothing while it's off.

## Conventions
- Lint/format: ruff, effectively `select = ALL` with inline `# noqa` where needed; Google-style docstrings
  with `Args:` / `Returns:` on every function. Match the existing style; don't mass-reformat (the repo is
  not `ruff format`-clean and line length is long).
- Version lives in both `pyproject.toml` and `src/poemarcut/__init__.py` — bump together.
- Hotkey/clipboard/Win32 behaviour can't be exercised here; cover logic in `logic.py`/`item.py` with unit
  tests and say clearly what still needs a manual check on Windows in-game.
- Upstream links (`cdrg/poemarcut` in README credits and the About page) point at the original repo on
  purpose; don't change them unless asked. `update.py` and `USER_AGENT` name this fork (the user asked).
- License is GPLv3 (inherited from upstream): keep `LICENSE`, ship it with builds (`LICENSE.txt` in the
  zip/release), keep the credit to cdrg and the "modified by" notice in README and About.
