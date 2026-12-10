"""Keys are named one way everywhere: hotkey messages, the developer mode panel and the Hotkeys page."""

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import poemarcut
from poemarcut import hotkeys, keyboard, settings
from poemarcut.ui import widgets
from poemarcut.ui.dev_mode import DevModePanel


@pytest.mark.parametrize(
    ("binding", "label"),
    [("f3", "F3"), ("a", "A"), ("f12", "F12"), ("page_up", "Page Up"), ("print_screen", "Print Screen"), ("", "")],
)
def test_key_label(binding: str, label: str) -> None:
    assert hotkeys.key_label(binding) == label
    assert widgets.key_label(binding) == label


def test_hotkey_messages_use_the_same_label(monkeypatch: pytest.MonkeyPatch) -> None:
    keys = settings.KeySettings(copyitem_key="page_up", rightclick_key="f2")
    monkeypatch.setattr(settings, "settings_manager", SimpleNamespace(settings=SimpleNamespace(keys=keys)))

    assert keyboard._key_name("copyitem_key") == "Page Up"
    assert keyboard._key_name("rightclick_key") == "F2"


def test_dev_mode_panel_uses_the_same_label() -> None:
    panel = SimpleNamespace(sm=SimpleNamespace(settings=SimpleNamespace(keys=settings.KeySettings(combo_key="page_down"))))

    assert DevModePanel._combo_key(panel) == "Page Down"  # type: ignore[arg-type]


def test_hotkeys_module_does_not_load_qt() -> None:
    src = str(Path(poemarcut.__file__).resolve().parents[1])
    env = {**os.environ, "PYTHONPATH": src + os.pathsep + os.environ.get("PYTHONPATH", "")}
    code = "import sys, poemarcut.hotkeys; sys.exit(any(m.startswith('PyQt6') for m in sys.modules))"

    result = subprocess.run([sys.executable, "-c", code], env=env, check=False, timeout=60)  # noqa: S603

    assert result.returncode == 0
