"""Tests for the version number and the build script (nothing is built)."""

import importlib
import tomllib
from pathlib import Path

import pytest

import poemarcut

ROOT = Path(__file__).resolve().parent.parent


def test_pyproject_version_matches_the_package() -> None:
    with (ROOT / "pyproject.toml").open("rb") as f:
        project = tomllib.load(f)["project"]

    assert project["version"] == poemarcut.__version__


def test_pyinstaller_is_not_a_runtime_dependency() -> None:
    with (ROOT / "pyproject.toml").open("rb") as f:
        data = tomllib.load(f)

    assert not any(dep.lower().startswith("pyinstaller") for dep in data["project"]["dependencies"])
    assert any(dep.lower().startswith("pyinstaller") for dep in data["dependency-groups"]["dev"])


class _Built(Exception):  # noqa: N818
    """Stands in for running PyInstaller."""


@pytest.fixture
def build_script(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # noqa: ANN201
    module = importlib.import_module("pyinstaller")  # src/pyinstaller.py, run by `poetry run build`
    monkeypatch.setattr(module, "PROJ_ROOT", tmp_path)  # so nothing touches the repo's dist folder
    monkeypatch.delenv("POEMARCUT_SKIP_TESTS", raising=False)
    return module


def test_build_fails_when_tests_fail(build_script, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: ANN001
    monkeypatch.setattr(build_script, "run_tests", lambda: False)

    def never(_args: list[str]) -> None:
        raise AssertionError

    monkeypatch.setattr(build_script.PyInstaller.__main__, "run", never)

    with pytest.raises(SystemExit) as exc:
        build_script.install()

    assert exc.value.code == 1


def test_build_bundles_pydirectinput(build_script, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: ANN001
    monkeypatch.setattr(build_script, "run_tests", lambda: True)
    seen: list[list[str]] = []

    def fake_run(args: list[str]) -> None:
        seen.append(args)
        raise _Built

    monkeypatch.setattr(build_script.PyInstaller.__main__, "run", fake_run)

    with pytest.raises(_Built):
        build_script.install()

    assert "--hidden-import=pydirectinput" in seen[0]
