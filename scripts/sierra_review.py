"""Prepare Sierra Chart download lists and index common replay windows locally."""
from __future__ import annotations

import argparse
from datetime import date, datetime, time, timedelta
import json
from pathlib import Path
import random
import re
import time as clock
import tomllib
from zoneinfo import ZoneInfo

from modules.market.backend import bars, calendars
from modules.market.backend.sierra_history import MINUTE, inspect_file, minute_bars, read_trades

NY = ZoneInfo("America/New_York")


def windows(first: date, last: date, start_ny: str, minutes: int):
    schedule = calendars.sessions("CME", first, last)
    if schedule["evidence"] != "verified":
        raise ValueError(f"Outside verified CME calendar {schedule['coveredFrom']} .. {schedule['coveredUntil']}")
    hour = time.fromisoformat(start_ny)
    if hour.second or hour.microsecond or hour.tzinfo or not 1 <= minutes <= 1380:
        raise ValueError("Use New York HH:MM and 1..1380 minutes")
    for session in schedule["sessions"]:
        day = date.fromisoformat(session["date"])
        if hour >= time(18):
            day -= timedelta(days=1)
        start = int(datetime.combine(day, hour, NY).timestamp()) * 10**9
        end = start + minutes * MINUTE
        if not int(session["open"]) <= start < end <= int(session["close"]):
            continue
        if any(start < int(b["end"]) and end > int(b["start"]) for b in session["breaks"]):
            continue
        yield session["date"], start, end


def _plan(settings):
    with settings.open("rb") as file:
        cfg = tomllib.load(file)
    roots = cfg["symbols"]
    if not roots or len(set(roots)) != len(roots) or set(roots) - {"NQ", "MNQ", "ES", "MES"}:
        raise ValueError("Use unique CME equity index symbols")
    previous = None
    for code, (first, last) in sorted(cfg["contracts"].items(), key=lambda item: item[1][0]):
        if not re.fullmatch("[HMUZ][0-9]{2}", code) or first > last or (previous and previous >= first):
            raise ValueError(f"Invalid or overlapping contract dates for {code}")
        previous = last
        names = {root: f"{root}{code}-CME" for root in roots}
        ids = {root: f"{root}{code[0]}20{code[1:]}" for root in roots}
        yield names, ids, list(windows(first, last, cfg["start_ny"], cfg["minutes"]))


def _signature(path):
    stat = path.stat()
    return stat.st_size, stat.st_mtime_ns


def _inspect(path, cache):
    try:
        signature = _signature(path)
        if path not in cache or cache[path][0] != signature:
            info, minutes = inspect_file(path)
            if _signature(path) != signature:
                raise ValueError("File changed, retry after download")
            cache[path] = signature, dict(info, bytes=signature[0], modifiedNs=str(signature[1])), minutes
        return cache[path][1:]
    except FileNotFoundError:
        return {"status": "missing"}, set()
    except (ValueError, OSError) as exc:
        return {"status": "invalid", "reason": str(exc)}, set()


def run(settings, data, out, seed=None, cache=None):
    plan = list(_plan(settings))
    if not plan:
        raise ValueError("No contracts configured")
    out.mkdir(parents=True, exist_ok=True)
    symbols = [name for names, _, _ in plan for name in names.values()]
    for filename, names in [("symbols.txt", symbols), ("pilot.txt", list(plan[-1][0].values()))]:
        (out / filename).write_text("".join(name + "\n" for name in names), encoding="ascii")

    cache = {} if cache is None else cache
    files, available = {}, []
    for names, ids, candidates in plan:
        coverage = {}
        for root, name in names.items():
            path = data / f"{name}.scid"
            files[name], coverage[root] = _inspect(path, cache)
        common = set.intersection(*coverage.values())
        for day, start, end in candidates:
            if all(key in common for key in range(start // MINUTE, end // MINUTE)):
                available.append(dict(sessionDate=day, start=str(start), before=str(end),
                                      contracts=ids, symbols=names))
    selected = random.Random(seed).choice(available) if available else None
    report = dict(version=1, calendarId="CME", timezone=NY.key, seed=seed, files=files,
                  windows=available, selected=selected)
    temp = out / "coverage.json.tmp"
    temp.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    temp.replace(out / "coverage.json")
    print(f"{sum(f['status'] == 'ok' for f in files.values())}/{len(files)} SCID files,"
          f" {len(available)} common windows. Output: {out}", flush=True)
    return report


def load_selected(data: Path, report: dict):
    """Fetch one draw only. The future Review clock must still gate every visible bar/trade."""
    selected = report["selected"]
    if not selected:
        raise ValueError("No common replay window")
    result = {}
    for root, name in selected["symbols"].items():
        path = data / f"{name}.scid"
        info = report["files"][name]
        signature = info["bytes"], int(info["modifiedNs"])
        if _signature(path) != signature:
            raise ValueError("SCID changed since selection, rescan")
        start, before = int(selected["start"]), int(selected["before"])
        ticks = read_trades(path, start, before)
        one = minute_bars(ticks)
        candles = {"1m": one}
        for tf in ("5m", "30m"):
            agg = bars.aggregate(one, "1m", tf, "CME")
            candles[tf] = bars.take(agg, (agg["time"] >= start) & (agg["close_time"] <= before))
        result[root] = dict(contractId=selected["contracts"][root], trades=ticks, bars=candles)
    return result


def watch(settings, data, out, seed):
    """Poll without repeatedly rescanning multi-GB files during a download."""
    cache = {}
    previous = indexed = None
    while True:
        snapshot = [_signature(settings)]
        for names, _, _ in _plan(settings):
            for name in names.values():
                try:
                    snapshot.append(_signature(data / f"{name}.scid"))
                except FileNotFoundError:
                    snapshot.append(None)
        report = None
        if snapshot != indexed:
            if snapshot == previous or (previous is None and not any(snapshot[1:])):
                report = run(settings, data, out, seed, cache)
                if not any(f["status"] == "invalid" for f in report["files"].values()):
                    indexed = snapshot
            else:
                size = sum(item[0] for item in snapshot[1:] if item)
                print(f"{size / 1e9:.2f} GB found. Waiting for stable files...", flush=True)
        previous = snapshot
        yield report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("examples/sierra-review.toml"))
    parser.add_argument("--data", type=Path, required=True, help="Sierra Chart Data Files Folder")
    parser.add_argument("--out", type=Path, default=Path("output/sierra-review"))
    parser.add_argument("--seed", type=int)
    parser.add_argument("--watch", action="store_true", help="Refresh after files stabilize, Ctrl+C to exit")
    args = parser.parse_args()
    if not args.data.is_dir():
        parser.error(f"Missing data folder: {args.data}")
    params = args.config, args.data, args.out, args.seed
    reports = watch(*params) if args.watch else [run(*params)]
    for report in reports:
        if report and report["selected"]:
            try:
                for root, item in load_selected(args.data, report).items():
                    print(root, len(item["trades"]["time"]), "trades",
                          {tf: len(b["time"]) for tf, b in item["bars"].items()}, flush=True)
            except (OSError, ValueError) as exc:
                if not args.watch:
                    raise
                print(exc, flush=True)
        if args.watch:
            clock.sleep(30)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
