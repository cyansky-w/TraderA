import asyncio
import shutil
from modules.market.backend.app import Market

def test_open_only_sends_new_ticks(tmp_path):
    async def scenario():
        shutil.copytree("tests/fixtures/tradera/futures_fixture", tmp_path / "futures_fixture")
        (tmp_path / "futures_fixture/p03-demo.enabled").touch()
        m = Market(None, tmp_path)
        try:
            await m.start(load_catalogs=False)
            await m.instruments.load("futures_fixture", "xcme", "contracts")
            hub = m.live_trades
            a = hub.open({"symbol": "xcme:MNQ"})
            assert (await anext(a))["state"] == "connected"
            await hub.fixture_step("mnq-1")
            assert (await anext(a))["sequence"] == 1
            b = hub.open({"symbol": "xcme:MNQH2026"})
            status = await anext(b)
            terms = await m.public.terms({"symbols": ["xcme:MNQ"], "futuresAt": "2025-12-22T14:30:00Z"})
            actual = terms["items"][0]["futures"]["contractInstrumentId"]
            assert status["sequence"] == 1 and status["contractInstrumentId"] == actual
            await hub.fixture_step("mnq-2")
            left, right = await asyncio.wait_for(asyncio.gather(anext(a), anext(b)), 2)
            assert left["tradeId"] == right["tradeId"] == "mnq-2"
            assert left["generation"] == right["generation"]
            assert left["sequence"] == right["sequence"] == 2
            assert left["instrument"] == right["instrument"] == actual
            await a.aclose()
            await b.aclose()
        finally:
            await m.close()
    asyncio.run(scenario())

def test_status_isolation_overflow_and_retry(tmp_path):
    async def scenario():
        import pytest
        from talyx_sdk import ContractError
        shutil.copytree("tests/fixtures/tradera/futures_fixture", tmp_path / "futures_fixture")
        m = Market(None, tmp_path)
        try:
            await m.start(load_catalogs=False)
            await m.instruments.load("futures_fixture", "xcme", "contracts")
            hub = m.live_trades
            with pytest.raises(ContractError):
                await anext(hub.open({"symbol": "xcme:MNQ"}))
            (tmp_path / "futures_fixture/p03-demo.enabled").touch()
            hub.capacity = 2
            slow = hub.open({"symbol": "xcme:MNQ"})
            first = await anext(slow)
            fast = hub.open({"symbol": "xcme:MNQH2026"})
            await anext(fast)
            for i in range(1, 4):
                tick = f"mnq-{i}"
                assert await hub.fixture_step(tick) == await hub.fixture_step(tick)
                assert (await anext(fast))["sequence"] == i
            assert (await anext(slow))["state"] == "overflow"
            await slow.aclose()
            assert len(hub.channels) == 1
            await fast.aclose()
            assert not hub.channels
            fast = hub.open({"symbol": "xcme:MNQ"})
            assert (await anext(fast))["generation"] > first["generation"]
            await fast.aclose()
        finally:
            await m.close()
    asyncio.run(scenario())
