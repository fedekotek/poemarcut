"""PyInstaller build script."""

import os
import shutil
import sys
from pathlib import Path

import PyInstaller.__main__
import pytest

SRC_ROOT = Path(__file__).parent.absolute()
PROJ_ROOT = SRC_ROOT.parent.absolute()

path_to_main = str(SRC_ROOT / "poemarcut_gui.py")


def run_tests() -> bool:
    """Run all tests using pytest.

    Returns:
        True if all tests passed, False otherwise.

    """
    return pytest.main([str(PROJ_ROOT / "tests")]) == 0


def install() -> None:
    """Build release executable using PyInstaller and package it into a zip file.

    Set ``POEMARCUT_SKIP_TESTS=1`` to skip the test run (CI runs the tests in a separate step).
    Exits with status 1 if the tests fail, so a script or CI step running the build fails too.

    Returns:
        None

    """
    if os.environ.get("POEMARCUT_SKIP_TESTS") != "1" and not run_tests():
        print("Tests failed, aborting build.")  # noqa: T201
        sys.exit(1)

    # delete contents of existing dist directory so it's clean
    if (PROJ_ROOT / "dist").exists():
        shutil.rmtree(PROJ_ROOT / "dist")

    # build exe with pyinstaller
    PyInstaller.__main__.run(
        [
            path_to_main,
            "--onefile",
            "--name=poemarcut",
            "--noconsole",
            "--workpath=" + str(PROJ_ROOT / "build"),
            "--distpath=" + str(PROJ_ROOT / "dist"),
            "--icon=" + str(PROJ_ROOT / "assets" / "icon.ico"),
            "--splash=" + str(PROJ_ROOT / "assets" / "splash.png"),
            # keyboard.py imports it with __import__ (Windows only), which PyInstaller can't see; without it
            # the exe falls back to pyautogui's right-click, which the game doesn't register
            "--hidden-import=pydirectinput",
            "--add-data=" + str(PROJ_ROOT / "assets" / "icon.ico") + os.pathsep + "assets",
            "--add-data=" + str(PROJ_ROOT / "assets" / "fonts") + os.pathsep + "assets/fonts",
            "--add-data=" + str(PROJ_ROOT / "assets" / "sounds" / "*.wav") + os.pathsep + "assets/sounds",
        ]
    )

    # GPLv3: ship the license next to the exe (and inside the zip)
    shutil.copyfile(PROJ_ROOT / "LICENSE", PROJ_ROOT / "dist" / "LICENSE.txt")

    # make a zip of the dist directory contents. need to create in other dir then move or the zip will contain itself.
    shutil.make_archive(base_name="poemarcut", format="zip", root_dir=PROJ_ROOT / "dist")
    shutil.move("poemarcut.zip", PROJ_ROOT / "dist")
