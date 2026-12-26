"""Read Sierra Chart v1 CME equity-index .scid files without modifying or copying them."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
import struct

import numpy as np

from . import bars


MINUTE = 60_000_000_000
EPOCH_US = 25569 * 86400 * 1_000_000  # 1899-12-30 to Unix epoch
_ROW = np.dtype([("us", "<i8"), ("open", "<f4"), ("ask", "<f4"), ("bid", "<f4"),
                 ("price", "<f4"), ("count", "<u4"), ("volume", "<u4"), ("sell", "<u4"), ("buy", "<u4")])
# ACS_Source/IntradayRecord.h identifies normal trades and the ends of unbundled trades.
_FLAGS = np.array([0, -1.99900095e37, -1.99900197e37], dtype="<f4")


@contextmanager
def _records(path: Path):
    stat = path.stat()
    with path.open("rb") as stream:
        if stream.read(14) != struct.pack("<4sIIH", b"SCID", 56, _ROW.itemsize, 1):
            raise ValueError("Expected Sierra Chart SCID v1, 56-byte header and 40-byte records")
        count, tail = divmod(stat.st_size - 56, _ROW.itemsize)
        if count < 0 or tail:
            raise ValueError("Incomplete SCID file, retry after download")
        rows = np.memmap(stream, dtype=_ROW, mode="r", offset=56, shape=(count,)) if count else np.empty(0, _ROW)
        yield rows
    after = path.stat()
    if (stat.st_size, stat.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError("SCID changed during read, retry after download")


def _check(rows):
    if (rows["us"] < EPOCH_US).any() or (rows["us"] > EPOCH_US + 4_102_444_800_000_000).any():
        raise ValueError("Invalid SCID timestamp")
    if (rows["us"][1:] < rows["us"][:-1]).any():
        raise ValueError("Out-of-order SCID timestamps")
    if (rows["count"] != 1).any() or not np.isin(rows["open"], _FLAGS).all():
        raise ValueError("Expected 1 Tick storage, found aggregated records")
    traded = rows["volume"] > 0
    prices = rows["price"]
    if (traded & (~np.isfinite(prices) | (prices <= 0) | (prices * 4 != np.round(prices * 4)))).any():
        raise ValueError("Invalid CME equity index trade price")
    for side in ("buy", "sell"):
        if ((rows[side] != 0) & (rows[side] != rows["volume"])).any():
            raise ValueError("Partial side volume on a single trade")
    if ((rows["buy"] > 0) & (rows["sell"] > 0)).any():
        raise ValueError("Both sides on a single trade")
    return traded


def inspect_file(path: Path) -> tuple[dict, set[int]]:
    """Return file status and UTC minute numbers with trades, bounding memory by chunk."""
    minutes = set()
    total = 0
    first = last = None
    with _records(path) as rows:
        for offset in range(0, len(rows), 500_000):
            part = rows[offset:offset + 500_000]
            if offset and part["us"][0] < rows["us"][offset - 1]:
                raise ValueError("Out-of-order SCID timestamps")
            times = part["us"][_check(part)] - EPOCH_US
            if times.size:
                total += len(times)
                if first is None:
                    first = int(times[0])
                last = int(times[-1])
                keys = times // 60_000_000
                minutes.add(int(keys[0]))
                minutes.update(keys[1:][keys[1:] != keys[:-1]].tolist())
    if not total:
        return {"status": "empty", "trades": 0}, minutes
    # A growing download can stop part way through a trading minute.
    minutes.discard(last // 60_000_000)
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    return {"status": "ok", "trades": total, "first": (epoch + timedelta(microseconds=first)).isoformat(),
            "last": (epoch + timedelta(microseconds=last)).isoformat()}, minutes


def read_trades(path: Path, start: int, before: int) -> bars.Columns:
    """Market trades for [start, before) in UTC ns from an inspected, sorted SCID file."""
    if not 0 < before - start <= 24 * 60 * MINUTE:
        raise ValueError("Read at most one trading day at a time")
    with _records(path) as rows:
        lo, hi = np.searchsorted(rows["us"], [EPOCH_US + (t + 999) // 1000 for t in (start, before)])
        part = rows[lo:hi]
        index = np.flatnonzero(_check(part))
        trades = part[index]
        side = (trades["buy"] > 0).astype(np.int8) - (trades["sell"] > 0).astype(np.int8)
        return dict(time=(trades["us"] - EPOCH_US) * 1000, price=trades["price"].astype(float),
                    size=trades["volume"].astype(float), side=side,
                    id=np.array([f"{path.stem}:{i}" for i in index + lo], dtype=object))


def minute_bars(trades: bars.Columns) -> bars.Columns:
    """Use Market's reducer. Unclassified trades contribute to volume only."""
    stamp, price, volume = trades["time"], trades["price"], trades["size"]
    if not len(stamp):
        return bars.empty((*bars.BAR_COLUMNS, "buyVolume", "sellVolume", "delta"))
    keys = stamp - stamp % MINUTE
    buy = np.where(trades["side"] == 1, volume, 0)
    sell = np.where(trades["side"] == -1, volume, 0)
    return bars.group(dict(time=stamp, open=price, high=price, low=price, close=price,
                           volume=volume, buyVolume=buy, sellVolume=sell, delta=buy - sell),
                      keys, keys + MINUTE)
