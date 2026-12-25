"""Read only complete trading minutes. Never send REST prints to live consumers."""
from decimal import Decimal, InvalidOperation

import numpy as np

from .. import bars, calendars
from ..common import MarketError
from .base import History
from .tickstream_contracts import SECOND
from .tickstream_protocol import tick_ns

MINUTE = SECOND * 60


def request_seconds(start, end):
    if start >= end:
        raise ValueError("empty interval")
    return start // SECOND, (end - 1) // SECOND


def split_truncated(rows):
    cursor = rows[-1]["ts"] // 10**6
    return [r for r in rows if r["ts"] // 10**6 < cursor], cursor


def values(row):
    price, size = Decimal(str(row["price"])), row["size"]
    if not price.is_finite() or not 0 < price < 10**9 or price % Decimal("0.25"):
        raise ValueError("invalid price")
    if type(size) is not int or not 0 < size < 2**31:
        raise ValueError("invalid trade size")
    return price, size


async def minutes(source, instrument, start, end):
    now = source.clock()
    root, name = instrument["underlyingSymbol"], instrument["symbol"]
    opens, closes = calendars.bar_grid("CME", "1m", start, end)
    if not len(opens):
        return History(bars.empty(), none=[(start, end)])
    # Keep one trading session in memory. Data.fill advances via History.next.
    day = calendars.trading_day_iso("CME", int(opens[0]))
    last = next((i for i, t in enumerate(opens) if calendars.trading_day_iso("CME", int(t)) != day), len(opens))
    page_end = int(opens[last]) if last < len(opens) else end
    opens, closes = opens[:last], closes[:last]
    month = source.contracts.months.get(name)
    allowed = (opens >= start) & (closes <= min(now, page_end))
    if name != root:
        if not month:
            raise MarketError("no_data", "该合约月份尚未核实")
        allowed &= (opens >= month["start"]) & (closes <= month["end"])
    pending = {}
    complete = {}
    reason = "recording_gap"
    retry = now + 30 * SECOND
    epoch = source.epoch
    boundary = (now - 7 * calendars.DAY_NS + SECOND - 1) // SECOND * SECOND
    boundary_ok = True
    for recent in (False, True):
        # Split the boundary minute at the same second for both endpoints.
        if not allowed.any():
            break
        lo, hi = int(opens[allowed][0]), int(closes[allowed][-1])
        if recent:
            lo = max(lo, boundary)
            if not boundary_ok and lo == boundary:
                lo = (lo + MINUTE - 1) // MINUTE * MINUTE
        else:
            hi = min(hi, boundary)
        if hi <= lo:
            continue
        path, limit, cap = ("ticks", 10000, 100000) if recent else ("history/ticks", 50000, 500000)
        cursor, until = request_seconds(lo, hi)
        first_cursor = cursor
        while cursor <= until:
            try:
                payload = await source.rest(path, dict(symbol=root, start=cursor, end=until, limit=limit))
                if epoch != source.epoch:
                    raise MarketError("source_unavailable", "Tick-Stream session changed")
                rows = payload["ticks"]
                if not isinstance(rows, list) or payload.get("count", len(rows)) != len(rows):
                    raise ValueError("count mismatch")
                # Capture timestamps may regress by microseconds within an ascending
                # page. Keep equal-time prints in wire order and retry the latest
                # second of a truncated page, even if its last row was earlier.
                if payload.get("order") == "desc":
                    raise ValueError("descending page")
                rows = sorted(rows, key=lambda row: tick_ns(row, history=True))
                if payload.get("history_clamped") or payload.get("window") or payload.get("note"):
                    reason = "history_clamped"
                if payload.get("snapshot_until"):
                    reason = "snapshot_until"
                if cursor == first_cursor and rows and (payload.get("history_clamped") or payload.get("window") or payload.get("note")):
                    first = tick_ns(rows[0], history=True)
                    if first > cursor * SECOND:
                        allowed &= (closes <= lo) | (opens >= first)
                if rows and not payload.get("truncated") and payload.get("snapshot_until"):
                    allowed &= closes <= tick_ns(rows[-1],history=True)+1000
                next_cursor = until + 1
                if payload.get("truncated"):
                    if not rows:
                        reason = "empty_truncated"
                        break
                    rows, next_cursor = split_truncated(rows)
                    if next_cursor <= cursor:
                        if limit == cap:
                            reason = "second_limit"
                            break
                        limit = cap
                        continue
                for item in rows:
                    at = tick_ns(item, history=True)
                    if not max(lo, cursor * SECOND) <= at < hi:
                        continue
                    p, qty = values(item)
                    bucket = at // MINUTE * MINUTE
                    bar = pending.setdefault(bucket, [p, p, p, p, 0])
                    bar[1], bar[2], bar[3] = max(bar[1], p), min(bar[2], p), p
                    bar[4] += qty
                cursor = next_cursor
                through = min(hi, cursor * SECOND)
                for t in list(pending):
                    if t + MINUTE <= through:
                        complete[t] = pending.pop(t)
            except MarketError as exc:
                if epoch != source.epoch:
                    raise
                reason = "permission_denied" if exc.status in (401,403) else "rate_limit" if exc.status == 429 else "network_error"
                retry = exc.retry_at or retry
                pending.clear()
                break
            except (TypeError, KeyError, ValueError, InvalidOperation, OverflowError):
                reason = "invalid_page"
                pending.clear()
                break
        if not recent and cursor <= until:
            boundary_ok = False
            pending.clear()
    times, rows, gaps = [], [], []
    for left, right, ok in zip(opens, closes, allowed, strict=True):
        t, b = int(left), int(right)
        if ok and t in complete:
            times.append(t)
            rows.append(complete[t])
        else:
            why = reason if ok or reason in ("history_clamped","snapshot_until") else "unclosed" if b > now else "contract_unverified"
            if gaps and gaps[-1][1] == t and gaps[-1][3]["message"] == "Tick-Stream " + why:
                t = gaps.pop()[0]
            problem = MarketError("no_data", "Tick-Stream " + why, source_id="tickstream",
                                  retry_at=retry, details={"reason": why}).problem()
            gaps.append((t, b, retry, problem))
    cols = bars.empty()
    if rows:
        times = np.asarray(times, dtype=np.int64)
        cols = dict(time=times, close_time=times + MINUTE)
        for i, key in enumerate(("open","high","low","close","volume")):
            cols[key] = np.asarray([r[i] for r in rows], dtype=float)
    return History(cols, next=page_end if page_end < end else None, unavailable=gaps)
