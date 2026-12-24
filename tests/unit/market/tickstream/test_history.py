import asyncio
from unittest.mock import AsyncMock

from modules.market.backend.app import Market
from modules.market.backend.sources.base import Target
from modules.market.backend.public_identity import instant

from .fakes import symbols

T = instant("2026-12-21T15:00:00Z", "CME")
M = 60 * 10**9


def trade(at, price=100, size=1):
    return dict(ts=at//1000, price=price, size=size, side="buy")


def test_pagination_rebuilds_minute(tmp_path):
    async def run():
        m = Market(None, tmp_path)
        try:
            src = m.registry.entry("tickstream").source
            src.clock = lambda: T+5*M
            src.contracts.update(symbols(), T)
            duplicate = trade(T+10**9, 101)
            src.rest = AsyncMock(side_effect=[
                dict(ticks=[trade(T),duplicate],truncated=True),
                dict(ticks=[duplicate,duplicate,trade(T+M,102),trade(T+2*M)],truncated=False)])
            target = Target(src.contracts.records["MNQ"], [])
            page = await src.history(src.id,target,"bars","1m","last",T,T+2*M)
            assert page.columns["volume"].tolist() == [3,1]
            assert page.columns["close"].tolist() == [101,102]
            assert not page.unavailable
            assert src.rest.call_args_list[1].args[1]["start"] == T//10**9+1
            src.rest = AsyncMock(return_value=dict(ticks=[trade(T)],truncated=True))
            page = await src.history(src.id,target,"bars","1m","last",T,T+M)
            assert page.unavailable and not len(page.columns["time"])
            assert src.rest.await_count == 2
        finally:
            await m.close()
    asyncio.run(run())
