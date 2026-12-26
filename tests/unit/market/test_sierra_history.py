import json
import struct
from datetime import datetime

import pytest


def write_ticks(path, rows):
    with path.open("wb") as file:
        file.write(struct.pack("<4sIIH42x", b"SCID", 56, 40, 1))
        for utc, volume, bid, ask, count in rows:
            stamp = (datetime.fromisoformat(utc) - datetime(1899, 12, 30))
            us = (stamp.days * 86400 + stamp.seconds) * 1000000 + stamp.microseconds
            file.write(struct.pack("<q4f4I", us, 0, 21000.5, 21000, 21000.25, count, volume, bid, ask))


def config(tmp_path):
    file = tmp_path / "settings.toml"
    file.write_text('''symbols = ["NQ", "MNQ"]
start_ny = "09:30"
minutes = 2
[contracts]
Z25 = [2025-12-11, 2025-12-14]
H26 = [2025-12-15, 2025-12-16]
''')
    return file


def test_list_pairs_and_excludes_missing_partial_and_gapped_sessions(tmp_path):
    from scripts import sierra_review as review

    settings = config(tmp_path)
    review.run(settings, tmp_path, tmp_path, seed=5)
    assert (tmp_path / "symbols.txt").read_text().splitlines() == [
        "NQZ25-CME", "MNQZ25-CME", "NQH26-CME", "MNQH26-CME"]
    assert not json.loads((tmp_path / "coverage.json").read_text())["windows"]
    rows = [(f"2025-12-{day}T14:{minute}:00", 1, 0, 1, 1)
            for day in (11, 12) for minute in (30, 31, 32)]
    write_ticks(tmp_path / "NQZ25-CME.scid", rows)
    write_ticks(tmp_path / "MNQZ25-CME.scid", rows[:4] + rows[5:])
    write_ticks(tmp_path / "NQH26-CME.scid", [])
    review.run(settings, tmp_path, tmp_path, seed=5)
    report = json.loads((tmp_path / "coverage.json").read_text())
    assert report["files"]["NQH26-CME"]["status"] == "empty"
    assert report["files"]["MNQH26-CME"]["status"] == "missing"
    assert [w["sessionDate"] for w in report["windows"]] == ["2025-12-11"]
    assert report["selected"]["contracts"] == {"NQ": "NQZ2025", "MNQ": "MNQZ2025"}
    assert report["selected"]["start"] == "1765463400000000000"
    assert report["selected"]["before"] == "1765463520000000000"


def test_trade_columns_preserve_duplicates_and_skip_quotes(tmp_path):
    from modules.market.backend.sierra_history import read_trades, minute_bars

    path = tmp_path / "NQZ25-CME.scid"
    t = "2025-12-11T14:30:00.000001"
    write_ticks(path, [(t, 3, 0, 3, 1), (t, 3, 0, 3, 1), (t, 0, 0, 0, 1),
                       (t, 2, 2, 0, 1), (t, 1, 0, 0, 1), ("2025-12-11T14:31:00", 7, 7, 0, 1)])
    ticks = read_trades(path, 1765463400000000000, 1765463460000000000)
    assert list(ticks["time"]) == [1765463400000001000] * 4
    assert list(ticks["side"]) == [1, 1, -1, 0]
    assert len(set(ticks["id"])) == 4
    assert list(ticks["price"]) == [21000.25] * 4
    bars = minute_bars(ticks)
    assert [bars[k][0] for k in ("volume", "buyVolume", "sellVolume", "delta")] == [9, 6, 2, 4]


@pytest.mark.parametrize("error", ["mixed", "truncated", "unsorted"])
def test_bad_files_never_enter_draw(tmp_path, error):
    from scripts import sierra_review as review

    for symbol in ["NQ", "MNQ"]:
        path = tmp_path / f"{symbol}Z25-CME.scid"
        rows = [(f"2025-12-11T14:{m}:00", 2, 2, 0, 1) for m in (30, 31, 32)]
        if error == "mixed":
            rows[1] = (*rows[1][:-1], 2)
        if error == "unsorted":
            rows.reverse()
        write_ticks(path, rows)
        if error == "truncated":
            with path.open("ab") as file:
                file.write(b"x")
    review.run(config(tmp_path), tmp_path, tmp_path, seed=1)
    report = json.loads((tmp_path / "coverage.json").read_text())
    assert report["files"]["NQZ25-CME"]["status"] == "invalid"
    assert report["selected"] is None


def test_summer_evening_is_previous_ny_date_and_short_days_filtered():
    from scripts.sierra_review import windows
    from datetime import date

    values = list(windows(date(2025, 6, 20), date(2025, 6, 20), "19:00", 240))
    assert values == [("2025-06-20", 1750374000000000000, 1750388400000000000)]
    assert not list(windows(date(2025, 11, 27), date(2025, 11, 30), "09:30", 240))
    with pytest.raises(ValueError, match="calendar"):
        list(windows(date(2018, 1, 2), date(2018, 1, 3), "09:30", 240))


def test_cache_refresh_and_partial_bars_are_not_published_as_full(tmp_path):
    from scripts import sierra_review as review

    cache = {}
    settings = config(tmp_path)
    for symbol in ["NQ", "MNQ"]:
        path = tmp_path / f"{symbol}H26-CME.scid"
        write_ticks(path, [(f"2025-12-15T14:{minute}:00", 3, 3, 0, 1) for minute in [30, 31, 32]])
    report = review.run(settings, tmp_path, tmp_path, seed=3, cache=cache)
    assert (tmp_path / "pilot.txt").read_text().splitlines() == ["NQH26-CME", "MNQH26-CME"]
    selected = review.load_selected(tmp_path, report)
    assert selected["MNQ"]["contractId"] == "MNQH2026"
    assert list(selected["NQ"]["bars"]["1m"]["delta"]) == [-3, -3]
    assert len(selected["NQ"]["bars"]["5m"]["time"]) == 0
    write_ticks(path, [])
    with pytest.raises(ValueError, match="rescan"):
        review.load_selected(tmp_path, report)
    assert review.run(settings, tmp_path, tmp_path, seed=3, cache=cache)["selected"] is None


def test_last_minute_still_downloading_is_not_eligible(tmp_path):
    from scripts import sierra_review as review

    for symbol in ["NQ", "MNQ"]:
        path = tmp_path / f"{symbol}H26-CME.scid"
        write_ticks(path, [(f"2025-12-15T14:{minute}:00", 3, 3, 0, 1) for minute in [30, 31]])
    assert review.run(config(tmp_path), tmp_path, tmp_path)["selected"] is None


def test_watch_waits_for_stable_files_and_ignores_unchanged_files(tmp_path):
    from scripts import sierra_review as review

    data = tmp_path / "Data"
    data.mkdir()
    settings = config(tmp_path)
    polls = review.watch(settings, data, tmp_path, 42)
    assert next(polls)["selected"] is None
    for symbol in ["NQ", "MNQ"]:
        write_ticks(data / f"{symbol}H26-CME.scid",
                    [(f"2025-12-15T14:{minute}:00", 3, 3, 0, 1) for minute in [30, 31, 32]])
    assert next(polls) is None
    assert next(polls)["selected"]["sessionDate"] == "2025-12-15"
    assert next(polls) is None
