"""Tests for the GitHub update check (no network)."""

import pytest
import requests

from poemarcut import update


class FakeResponse:
    """A stand-in for requests.Response."""

    def __init__(self, status_code: int, data: object = None) -> None:
        """Store the fake status and body."""
        self.status_code = status_code
        self._data = data

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))

    def json(self) -> object:
        if self._data is None:
            msg = "no json"
            raise ValueError(msg)
        return self._data


@pytest.fixture
def respond(monkeypatch: pytest.MonkeyPatch):  # noqa: ANN201
    def set_response(response: object) -> None:
        def fake_get(*_a: object, **_k: object) -> object:
            if isinstance(response, Exception):
                raise response
            return response

        monkeypatch.setattr(update.requests, "get", fake_get)

    return set_response


def test_newer_release_is_available(respond, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: ANN001
    monkeypatch.setattr(update, "__version__", "0.7.1")
    respond(FakeResponse(200, {"tag_name": "v0.8.0"}))

    result = update.check_for_update()

    assert (result.state, result.latest) == (update.AVAILABLE, "v0.8.0")


def test_same_or_older_release_is_latest(respond) -> None:  # noqa: ANN001
    respond(FakeResponse(200, {"tag_name": "v0.0.1"}))

    assert update.check_for_update().state == update.LATEST


def test_no_releases_yet(respond) -> None:  # noqa: ANN001
    respond(FakeResponse(404))

    assert update.check_for_update().state == update.NO_RELEASES


@pytest.mark.parametrize(
    "response",
    [requests.ConnectionError("offline"), FakeResponse(500), FakeResponse(200, None), FakeResponse(200, ["x"]), FakeResponse(200, {})],
)
def test_failures_are_reported(respond, response: object) -> None:  # noqa: ANN001
    respond(response)

    assert update.check_for_update().state == update.FAILED


def test_is_newer_compares_numbers() -> None:
    assert update.is_newer("v0.10.0", "0.9.9")
    assert not update.is_newer("v0.7.1", "0.7.1")
    assert not update.is_newer("nightly", "0.7.1")


def test_is_newer_reads_this_version_at_call_time(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(update, "__version__", "0.9.0")

    assert not update.is_newer("v0.8.0")
    assert not update.is_newer("v0.9.0")
    assert update.is_newer("v0.10.0")


def test_older_release_is_latest_whatever_this_version_is(respond, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: ANN001
    monkeypatch.setattr(update, "__version__", "1.2.0")
    respond(FakeResponse(200, {"tag_name": "v0.8.0"}))

    assert update.check_for_update().state == update.LATEST
