import asyncio
import sys
from pathlib import Path
import numpy as np
from modules.market.backend.app import Market
from modules.market.backend.store import SeriesKey
from scripts.acceptance.harness import _seed_offline_fixtures

def add_minutes(market):
    iid = market.identity.find_code("okx", "BTC/USDT")
    assert iid
    step = 60 * 10**9
    start = 1766361600000000000
    times = start + np.arange(1440, dtype=np.int64) * step
    px = 90000.0 + np.arange(len(times)) % 100
    cols = dict(time=times, close_time=times + step, open=px, high=px + 1,
                low=px - 1, close=px + 0.5, volume=np.ones(len(px)))
    market.store.write(SeriesKey(iid, "ohlcv", "last", "continuous", "1m"), cols,
                       fetched=[(start, start + len(times) * step)])

async def seed(data_dir, *, empty=False):
    if data_dir.exists():
        raise FileExistsError(data_dir)
    await _seed_offline_fixtures(data_dir)
    market = Market(None, data_dir / "modules/market")
    try:
        market.registry.set_enabled("okx", False)
        if not empty:
            add_minutes(market)
    finally:
        await market.close()

if __name__ == "__main__":
    asyncio.run(seed(Path(sys.argv[1]).resolve(), empty="--empty" in sys.argv))
