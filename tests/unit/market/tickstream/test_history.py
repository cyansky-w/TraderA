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


def test_capture_jitter_is_stably_sorted_before_page_cut(tmp_path):
    async def run():
        m = Market(None, tmp_path)
        try:
            src = m.registry.entry("tickstream").source
            src.clock = lambda: T+5*M
            src.contracts.update(symbols(), T)
            target = Target(src.contracts.records["MNQ"], [])
            edge = T + 10**9
            src.rest = AsyncMock(side_effect=[
                dict(ticks=[trade(T+8000,101), trade(T,100), trade(edge,102),
                            trade(edge-1000,103)], truncated=True),
                dict(ticks=[trade(edge+5000,105), trade(edge,102), trade(edge+5000,104)])])
            page = await src.history(src.id,target,"bars","1m","last",T,T+M)
            assert not page.unavailable
            assert src.rest.call_args_list[1].args[1]["start"] == edge//10**9
            assert [page.columns[k][0] for k in ("open","high","low","close","volume")] == [100,105,100,104,6]
            src.rest = AsyncMock(return_value=dict(order="desc",ticks=[trade(edge),trade(T)],truncated=True))
            page = await src.history(src.id,target,"bars","1m","last",T,T+M)
            assert page.unavailable and not len(page.columns["time"])
            assert src.rest.await_count == 1
        finally:
            await m.close()
    asyncio.run(run())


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
            from modules.market.backend.models.core import Problem
            Problem.model_validate(page.unavailable[0][3])
            assert src.rest.await_count == 2
        finally:
            await m.close()
    asyncio.run(run())


def test_boundary_minute_missing_first_half_and_clamp(tmp_path):
    from modules.market.backend.common import MarketError
    async def run():
        m = Market(None,tmp_path)
        try:
            src = m.registry.entry("tickstream").source
            src.clock = lambda: T+7*1440*M+M//2
            src.contracts.update(symbols(),T)
            target = Target(src.contracts.records["MNQ"],[])
            src.rest = AsyncMock(side_effect=[MarketError("source_unavailable","denied",status=403),
                dict(ticks=[trade(T+M//2),trade(T+M)])])
            page = await src.history(src.id,target,"bars","1m","last",T,T+2*M)
            assert page.columns["time"].tolist()==[T+M]
            assert page.unavailable[0][:2]==(T,T+M)
            src.rest = AsyncMock(return_value=dict(history_clamped=True,
                ticks=[trade(T+M+1000),trade(T+2*M)]))
            page = await src.history(src.id,target,"bars","1m","last",T+M,T+3*M)
            assert page.columns["time"].tolist()==[T+2*M]
            assert page.unavailable[0][3]["message"]=="Tick-Stream history_clamped"
        finally:
            await m.close()
    asyncio.run(run())
