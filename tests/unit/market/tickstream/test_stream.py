import asyncio
from unittest.mock import AsyncMock

from modules.market.backend.app import Market
from modules.market.backend.sources.base import Target
from .fakes import symbols, Wire
from .test_history import T


async def wait_for(check):
    async with asyncio.timeout(3):
        while not check():
            await asyncio.sleep(.01)


def test_one_connection_and_revocation(tmp_path):
    async def run():
        m = Market(None, tmp_path)
        try:
            await m.start(load_catalogs=False)
            src = m.registry.entry("tickstream").source
            wire = Wire()
            src.connect = wire.connect
            src.clock = lambda: T
            m.instruments.start_loading = lambda: None
            src.rest = AsyncMock(return_value=symbols())
            await src.panel_configure("save", {"apiKey":"test-only"})
            await m.instruments.load(src.id,"xcme","contracts")
            stream = m.live_trades.open({"symbol":"xcme:MNQ"})
            status = await asyncio.wait_for(anext(stream), 3)
            assert status["state"] == "connected"
            chart = src.live(src.id,Target(src.contracts.records["MNQ"],[]),"bars","1m","last")
            assert (await anext(chart))["type"] == "subscribed"
            assert len(wire.sockets) == 1
            ws = wire.sockets[0]
            assert ws.counts["subscribe","MNQ"] == 1
            ws.tick("MNQ",T)
            msg = await asyncio.wait_for(anext(stream), 2)
            assert msg["sequence"] == 1 and msg["sourceKind"] == "live"
            assert (await anext(chart))["row"]["volume"] == 1
            ws.frames.put_nowait({"type":"error","error":{"code":"plan_required"}})
            status = await asyncio.wait_for(anext(stream), 2)
            assert status["reason"] == "permission_revoked"
            await chart.aclose()
            await stream.aclose()
            await wait_for(lambda: ws.closed)
        finally:
            await m.close()
    asyncio.run(run())
