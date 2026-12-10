"""Update checking functionality for PoEMarcut."""

import logging
import re
import time
from dataclasses import dataclass, field

import requests

from poemarcut import __version__

# This fork's releases (built by .github/workflows/build.yml). The original project is cdrg/poemarcut.
GITHUB_REPO = "fedekotek/poemarcut"
GITHUB_RELEASE_URL = f"https://github.com/{GITHUB_REPO}/releases/latest"
GITHUB_RELEASES_API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
GITHUB_REPO_URL = f"https://github.com/{GITHUB_REPO}"
UPSTREAM_REPO_URL = "https://github.com/cdrg/poemarcut"
LICENSE_URL = f"{GITHUB_REPO_URL}/blob/main/LICENSE"
GGG_POLICY_URL = "https://www.pathofexile.com/developer/docs#policy"

logger = logging.getLogger(__name__)


def version_str_to_tuple(version_str: str) -> tuple:
    """Convert a version string into a tuple of ints for comparison.

    Args:
        version_str (str): the version string to convert

    Returns:
        tuple: A tuple of integers representing the numeric parts of the version,
            or a tuple with the original string when numeric parsing fails.

    """
    if not version_str:
        return ()
    v = version_str.lstrip("vV")
    parts = [p for p in re.split(r"[^0-9]+", v) if p != ""]
    try:
        return tuple(int(p) for p in parts)
    except ValueError:
        # Fallback: compare lexicographically if non-numeric
        return (v,)


# What a check found.
LATEST = "latest"  # this is the newest release
AVAILABLE = "available"  # a newer release exists
NO_RELEASES = "no_releases"  # the repo has no releases yet
FAILED = "failed"  # GitHub couldn't be reached


@dataclass(frozen=True)
class UpdateResult:
    """The outcome of an update check.

    Attributes:
        state: LATEST, AVAILABLE, NO_RELEASES or FAILED.
        latest: The newest release's version, when known.
        checked_at: Unix time of the check.

    """

    state: str
    latest: str | None = None
    checked_at: float = field(default_factory=time.time)


def _fetch_latest_release() -> tuple[str, str | None]:
    """Ask GitHub for the latest release.

    Returns:
        tuple[str, str | None]: ("ok", version), (NO_RELEASES, None) or (FAILED, None).

    """
    try:
        response = requests.get(GITHUB_RELEASES_API_URL, timeout=5)
        if response.status_code == 404:  # noqa: PLR2004 - no releases published yet
            logger.info("No GitHub releases published yet")
            return NO_RELEASES, None
        response.raise_for_status()
    except requests.RequestException:
        logger.exception("Error fetching current GitHub version number")
        return FAILED, None

    try:
        data = response.json()
    except (ValueError, requests.exceptions.JSONDecodeError):
        logger.exception("Error: No JSON in response while fetching GitHub version number")
        return FAILED, None

    remote_ver = (data.get("tag_name") or data.get("name")) if isinstance(data, dict) else None
    if not remote_ver:
        return FAILED, None
    return "ok", str(remote_ver)


def get_github_version() -> str | None:
    """Get the version of the latest GitHub release.

    Returns:
        str | None: the version string of the latest release, or None on error

    """
    status, version = _fetch_latest_release()
    return version if status == "ok" else None


def is_newer(remote: str, local: str = __version__) -> bool:
    """Return whether a release version is newer than this one.

    Args:
        remote (str): Release version, e.g. "v0.7.2".
        local (str): This version.

    Returns:
        bool: True if `remote` is newer.

    """
    remote_vt: tuple = version_str_to_tuple(str(remote))
    local_vt: tuple = version_str_to_tuple(str(local))
    try:
        return bool(remote_vt and local_vt and remote_vt > local_vt)
    except TypeError:  # one side didn't parse as numbers
        return False


def check_for_update() -> UpdateResult:
    """Check GitHub for a newer release of this fork.

    Returns:
        UpdateResult: What was found.

    """
    logger.info("Checking for updates on GitHub...")
    status, version = _fetch_latest_release()
    if status != "ok" or version is None:
        return UpdateResult(status)
    if is_newer(version):
        logger.info("GitHub update available: %s", version)
        return UpdateResult(AVAILABLE, version)
    logger.info("Checked for update, none available.")
    return UpdateResult(LATEST, version)


def is_github_update_available() -> tuple[bool, str | None]:
    """Check the latest GitHub release for a newer version.

    Returns:
        tuple[bool, str | None]: Whether an update is available, and the latest version (None if unknown).

    """
    result = check_for_update()
    return result.state == AVAILABLE, result.latest
