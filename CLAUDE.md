# PoEMarcut — notes for Claude

Fork of `cdrg/poemarcut` (upstream). Windows desktop tool for **Path of Exile 2 only** (PoE1 support was
removed on purpose): hover an item in a merchant tab, press hotkeys, and it re-prices the item down by a
configured % (TOS-compliant: one game action per keypress). Python 3.12–3.14, PyQt6 GUI, Poetry, built to
a single `.exe` with PyInstaller (locally, or by `.github/workflows/build.yml` on every push).

## Layout
- `src/poemarcut_gui.py` — entry point: single-instance check first, then logging to `poemarcut.log`, then
  settings, `i18n.set_language` (before any widget), fonts, style sheet, window, tray, `--minimized` (used by
  start with Windows). Network work starts after the window shows.
- `src/poemarcut/ui/` — the GUI, a frameless painted window in a "shadcn/Profound" style:
  - `theme.py` — colour tokens mutated in place by `theme.apply(mode, accent)` (dark/light, mono/gold; emits
    `theme.changes.changed`), Inter fonts in `assets/fonts`, painting helpers, style sheet. No `QColor("#…")`
    literals outside theme.py (a test checks).
  - `widgets.py` — IconStore (poe.ninja icons), Panel/SettingRow, Toggle, Segmented, CurrencyCombo,
    HotkeyField, PointerTip, `controls()`/`indent()` row helpers.
  - `controller.py` — app state: prices, leagues, hotkeys, recent events, previews, update check/download,
    5 s game check, price refresh timer. Network on a worker thread, results back via signals.
  - `window.py` — `PAGES` (ordered `PageSpec` list: the only place page order lives; sections main /
    settings / help), MainWindow, tray. `chrome.py` — title bar, sidebar, nav icons, logo mark, app icon.
  - `pages/` — `base.py` (`Page`, `section()` headings), `overview.py`, `pricing.py`, `currencies.py`,
    `hotkeys.py`, `general.py` (`WindowPage`, shown as "General"). Re-exported from `pages/__init__.py`.
  - `history_page.py` (+ `week_view.py`), `guide_page.py` (animated walkthrough), `appearance_page.py`,
    `about_page.py` (update check, links, GGG policy quotes; keep the quotes verbatim), `dev_mode.py`
    (developer mode panel and confirm dialog), `toast.py` (pop-up after F1/F3, quit summary), `snackbar.py`,
    `stats.py` (stat tiles), `fmt.py`.
- `src/poemarcut/history.py` — every F3 reprice appended to `history.jsonl` (`History`, `Entry` incl. the copied
  `item_text` shown as a tooltip, `remove()`, `Stats`, `week()`). Rows are drawn by `ui/stats.py` (`draw_entry_row`, `RowHover`).
- `src/poemarcut/keyboard.py` — pynput listener; `on_release` matches the key to a hotkey first (other keys
  return at once), then checks `focus.is_poe_game_window()` and dispatches on a single worker thread:
  F1 copy item (ctrl+c → parse price/currency), F2 right-click (open price dialog), F3 calc + paste new
  price (+ optional enter; a second F3 within 0.6 s is ignored; with `LogicSettings.require_copy`, on by default, F3
  sends nothing to the game until F1 copied the item), F4 enter, F6 stop, F5 dev combo (opt-in),
  show-window key (no focus gate, never touches the game). F3 uses one settings snapshot and cached prices
  (`currency.cached_prices`), never a download. Reports what happened to the GUI as `HotkeyEvent`s.
- `src/poemarcut/hotkeys.py` — key parsing and `key_label` (one display name for keys everywhere); no Qt.
- `src/poemarcut/i18n.py` — `tr(english, **values)`, `trn` (plurals), `tr_in` (a given language), `N_` (mark a
  module-level constant, translate it where it's shown); no Qt, safe from the hotkey worker. The language is
  `GuiSettings.language` ("en"/"es"; a first run follows the system locale, older files stay "en"), set once
  at start-up, so switching needs a restart. `src/poemarcut/locales/es.py` — the Spanish catalog
  `{english: spanish}` (neutral Latin American, "tú"; its docstring lists the words to keep consistent).
- `src/poemarcut/restart.py` — "Restart now" after a language change: releases the single-instance lock,
  starts a detached copy with `--restarted` (waits for the lock, opens its window), then the window quits.
- `src/poemarcut/logic.py` — **pure** pricing math: `choose_reprice` (discount %, switch-currency
  threshold, max cut, minimum cut, price floor, converting down the user's currencies by live value), price
  endings (`charm_price`/`round_price`: only lower, ≤3% extra or 1 unit, ≥10) and `reprice_with`, the one
  call both F3 and the GUI preview use (`tests/test_price_reprice_with.py` fails if a `PricingSettings`
  field isn't passed on). Most behaviour changes land here; keep it side-effect free.
- `src/poemarcut/item.py` — parses copied item text (`Item.from_text`, `parse_int_price`).
- `src/poemarcut/currency.py` — poe.ninja PoE2 prices (`PriceData`: values, volume, icons, age),
  `CurrencyStore` (memory + JSON cache, 1h refresh, downloads outside its lock, falls back to old prices on
  failure), leagues from poe.ninja `index-state`, icon downloads from web.poecdn.com.
- `src/poemarcut/settings.py` — pydantic models (`KeySettings`, `LogicSettings`, `GuiSettings`,
  `CurrencySettings`, `PricingSettings` base) persisted to `settings.yaml`; created lazily
  (`get_settings_manager()`, `settings.settings_manager` via module `__getattr__`); `migrate_legacy` converts
  old PoE1/PoE2 files; a broken file is backed up as `settings.yaml.bad-<time>`;
  `SettingsManager.update(section, **changes)` validates, saves atomically and emits `settings_changed`.
  `SHARED_FIELDS` is the allow-list for export/import (never league, delays, start-up or dev mode).
  Per-league profiles swap `PricingSettings` + currency list on league change when enabled.
- `src/poemarcut/paths.py` — per-user folder `%APPDATA%\PoEMarcut` (settings, cache, icons, log, history);
  `POEMARCUT_HOME` overrides it (tests set it in `conftest.py`); `write_text_atomic`.
- `src/poemarcut/single_instance.py` — QLockFile + QLocalServer: a second launch asks the first to show
  itself and exits (two copies would mean two keyboard hooks and doubled actions).
- `assets/make_icon.py` — draws `assets/icon.ico` and `assets/splash.png` (the splash must have no half-transparent
  pixels: PyInstaller's Windows splash keys out magenta).
- `src/poemarcut/sound.py` — optional click/error sounds (`assets/sounds`).
- `src/poemarcut/startup.py` — start with Windows (HKCU Run key).
- `src/poemarcut/constants.py` — PoE2 merchant-tab currency ids/names in dropdown order, PoE exe names.
- `src/poemarcut/focus.py` — Win32 foreground-process check, `is_poe_running` (process names only, for the
  sidebar's "Waiting for PoE2"), `bring_to_front`; checks are always True off Windows.
- `src/poemarcut/update.py` — GitHub release check against this fork (`fedekotek/poemarcut`) and the
  one-click update (download, SHA-256 check against the release digest, swap exe, restart). It only sees
  published releases (push a `v*` tag; the release job checks the tag matches the pyproject version).
- `src/pyinstaller.py` — `poetry run build`: runs tests (skip with `POEMARCUT_SKIP_TESTS=1`, exits 1 if they
  fail), then builds `dist/poemarcut.exe` + zip.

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
  status, and its price timer only talks to poe.ninja; neither touches the game, so they aren't game actions.
  Keep it that way (no window, screen or memory access).
- **Developer mode** (`LogicSettings.dev_mode`, `KeySettings.combo_key`, `keyboard._handle_dev_combo`) is the one
  deliberate exception, added at the user's request: F5 does copy + right-click + reprice in one press. It must
  stay **off by default**, behind the confirm dialog quoting GGG's rule, with the sidebar/About warning while on.
  Never turn it on by default, never extend it (no repeat, no auto-trigger), and keep the normal keys compliant
  in every mode. `tests/test_dev_mode.py` asserts the combo key does nothing while it's off.

## Conventions
- Lint/format: `ruff check src tests` (config in pyproject: `select = ALL` minus E501/COM812/CPY001/D203/D213,
  inline `# noqa` where needed). Never run `ruff --fix` with a narrow `--select`: it strips other noqa codes.
  Google-style docstrings with `Args:` / `Returns:` on every function. Match the existing style; don't
  mass-reformat (the repo is not `ruff format`-clean and line length is long).
- UI copy: plain, short sentences in the user's words ("cut", not "discount" in prose); name the user's bound
  keys via `controller.key(...)` rather than hard-coding F1/F3.
- User-facing strings go through `i18n.tr` (or `trn`/`N_`) with `{placeholders}`, never an f-string, and need
  a Spanish entry in `locales/es.py`; `tests/test_i18n.py` fails on a missing, stale or mismatched entry.
  Not translated: log messages, currency and key names, PoEMarcut/poe.ninja/GitHub, and GGG's policy quotes
  (About page, developer-mode dialog), which stay word for word in English. Check that longer Spanish fits.
- Version lives in both `pyproject.toml` and `src/poemarcut/__init__.py` — bump together (`tests/test_build.py`
  checks they match).
- Hotkey/clipboard/Win32 behaviour can't be exercised here; cover logic in `logic.py`/`item.py` with unit
  tests and say clearly what still needs a manual check on Windows in-game.
- Upstream links (`cdrg/poemarcut` in README credits and the About page) point at the original repo on
  purpose; don't change them unless asked. `update.py` and `USER_AGENT` name this fork (the user asked).
- License is GPLv3 (inherited from upstream): keep `LICENSE`, ship it with builds (`LICENSE.txt` in the
  zip/release), keep the credit to cdrg and the "modified by" notice in README and About.
