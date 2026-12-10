"""Tests for the reprice history and its stats."""

import csv
import json
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from poemarcut import history
from poemarcut.history import Entry, History, day_label

NOW = datetime(2026, 12, 10, 15, 0).timestamp()  # noqa: DTZ001


def entry(at: float, name: str | None = "Hate Corona", **kw: object) -> Entry:
    """Make an entry with sensible defaults."""
    data: dict = {
        "at": at,
        "item_name": name,
        "old_price": 1,
        "old_currency": "chaos",
        "new_price": 9,
        "new_currency": "vaal",
        "cut_percent": 13.0,
        "league": "Standard",
        "old_value": 0.2,
        "new_value": 0.17,
    }
    data.update(kw)
    return Entry(**data)


def test_add_load_and_recent_round_trip(tmp_path: Path) -> None:
    h = History(tmp_path / "history.jsonl")
    h.add(entry(NOW - 60, "First"))
    h.add(entry(NOW, "Second"))

    loaded = History(tmp_path / "history.jsonl")
    loaded.load()

    assert [e.item_name for e in loaded.entries] == ["First", "Second"]
    assert [e.item_name for e in loaded.recent(1)] == ["Second"]
    assert loaded.recent(0) == []


def test_load_skips_malformed_lines(tmp_path: Path) -> None:
    good = json.dumps({"at": NOW, "old_price": 4, "new_price": 3, "cut_percent": 25})
    lines = [
        "not json",
        "[1, 2]",
        json.dumps({"at": NOW}),  # missing prices
        json.dumps({"at": 1e12, "old_price": 1, "new_price": 1, "cut_percent": 0}),  # year 33658
        json.dumps({"at": NOW, "old_price": "x", "new_price": 1, "cut_percent": 0}),
        json.dumps({"at": NOW, "item_name": 5, "old_price": 2, "new_price": 1, "cut_percent": 50}),  # bad name, kept
        good,
        "",
    ]
    path = tmp_path / "history.jsonl"
    path.write_text("\n".join(lines), encoding="utf-8")

    h = History(path)
    h.load()

    assert len(h.entries) == 2
    assert h.entries[0].item_name is None
    assert h.entries[1].old_currency is None


def test_clear_deletes_the_file(tmp_path: Path) -> None:
    path = tmp_path / "history.jsonl"
    h = History(path)
    h.add(entry(NOW))

    h.clear()

    assert h.entries == []
    assert not path.exists()


def test_export_csv_newest_first(tmp_path: Path) -> None:
    h = History(tmp_path / "history.jsonl")
    h.add(entry(NOW - 60, "Old"))
    h.add(entry(NOW, None, old_currency=None, new_currency=None, old_value=None, new_value=None))
    out = tmp_path / "out.csv"

    h.export_csv(out)

    rows = list(csv.reader(out.open(encoding="utf-8")))
    assert rows[0][:3] == ["time", "item", "old_price"]
    assert rows[1][1] == ""  # no item name
    assert rows[1][3] == ""  # unknown currency
    assert rows[2][1] == "Old"


def test_stats_counts_session_today_and_all_time(tmp_path: Path) -> None:
    h = History(tmp_path / "history.jsonl")
    h.session_start = NOW - 3600
    h.entries = [
        entry(NOW - 3 * 86400, "A", cut_percent=50.0),  # 3 days ago
        entry(NOW - 7200, "A", cut_percent=30.0),  # today, before this session
        entry(NOW - 600, "A", new_currency="chaos", cut_percent=10.0),  # this session, same currency
        entry(NOW - 60, "B", cut_percent=20.0),  # this session, switched chaos -> vaal
    ]

    s = h.stats(now=NOW)

    assert (s.session, s.today, s.all_time) == (2, 3, 4)
    assert s.avg_cut == 15.0  # session only
    assert s.avg_scope == "session"
    assert s.switched == 1
    assert len(s.per_day) == history.SPARK_DAYS
    assert s.per_day[-1] == 3
    assert s.per_day[-4] == 1
    assert abs(s.value_cut_today - 3 * 0.03) < 1e-9
    assert s.first_at == NOW - 3 * 86400
    assert [(name, count) for name, count, _latest in s.stuck] == [("A", 3)]
    assert s.stuck[0][2].at == NOW - 600


def test_stats_on_empty_history(tmp_path: Path) -> None:
    s = History(tmp_path / "none.jsonl").stats(now=NOW)

    assert (s.session, s.today, s.all_time, s.avg_cut, s.first_at, s.stuck) == (0, 0, 0, None, None, ())
    assert s.avg_scope == ""


def test_average_cut_falls_back_to_all_time_without_session_reprices(tmp_path: Path) -> None:
    h = History(tmp_path / "history.jsonl")
    h.session_start = NOW
    h.entries = [entry(NOW - 86400, cut_percent=10.0), entry(NOW - 7200, cut_percent=30.0)]

    s = h.stats(now=NOW)

    assert (s.session, s.avg_cut, s.avg_scope, s.switched) == (0, 20.0, "all", 0)


def test_only_recent_reprices_count_as_stuck(tmp_path: Path) -> None:
    h = History(tmp_path / "history.jsonl")
    old = NOW - (history.STUCK_DAYS + 1) * 86400
    h.entries = [
        entry(old, "Sold long ago"),
        entry(old + 60, "Sold long ago"),
        entry(old + 120, "Sold long ago"),
        entry(old, "Mixed"),
        entry(NOW - 600, "Mixed"),
        entry(NOW - 60, "Mixed"),
    ]

    assert h.stats(now=NOW).stuck == ()

    h.entries.append(entry(NOW - 30, "Mixed"))
    assert [(name, count) for name, count, _latest in h.stats(now=NOW).stuck] == [("Mixed", 3)]


def test_load_skips_numbers_that_overflow_or_are_not_finite(tmp_path: Path) -> None:
    base = {"at": NOW, "old_price": 2, "new_price": 1, "cut_percent": 50}
    path = tmp_path / "history.jsonl"
    path.write_text(
        "\n".join(
            [
                json.dumps({**base, "old_price": 1e400}),  # json writes Infinity
                '{"at": %s, "old_price": 1e400, "new_price": 1, "cut_percent": 1}' % NOW,  # noqa: UP031
                json.dumps({**base, "cut_percent": float("nan")}),
                json.dumps({**base, "old_value": float("inf")}),
                json.dumps({**base, "at": float("inf")}),
                "[" * 100_000,  # too deep for the JSON parser
                json.dumps(base),
            ]
        ),
        encoding="utf-8",
    )

    h = History(path)
    h.load()

    assert len(h.entries) == 1
    assert h.entries[0].old_price == 2


def test_load_survives_invalid_utf8(tmp_path: Path) -> None:
    path = tmp_path / "history.jsonl"
    good = json.dumps({"at": NOW, "item_name": "Hate Corona", "old_price": 2, "new_price": 1, "cut_percent": 50})
    path.write_bytes(b"\xff\xfe garbage \x80\n" + good.encode() + b"\n" + b'{"at": 1, "item_name": "\xe9\n')

    h = History(path)
    h.load()

    assert [e.item_name for e in h.entries] == ["Hate Corona"]


def test_old_entries_are_dropped_when_the_file_grows(tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    monkeypatch.setattr(history, "MAX_ENTRIES", 10)
    path = tmp_path / "history.jsonl"
    h = History(path)
    for i in range(12):
        h.add(entry(NOW + i, f"item {i}"))

    assert len(h.entries) == 10
    assert len(path.read_text(encoding="utf-8").splitlines()) == 10
    assert h.entries[0].item_name == "item 2"


def test_day_labels() -> None:
    today = date(2026, 12, 10)  # a Thursday

    assert day_label(today, today) == "Today"
    assert day_label(today - timedelta(days=1), today) == "Yesterday"
    assert day_label(today - timedelta(days=3), today) == "Monday"
    assert day_label(date(2026, 11, 2), today) == "Mon 2 Nov"
    assert day_label(date(2025, 12, 8), today) == "8 Dec 2025"


def test_session_start_is_now() -> None:
    before = time.time()
    assert History(Path("unused.jsonl")).session_start >= before
