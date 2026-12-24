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


def test_held_print_revoked_and_rollover(tmp_path):
    from modules.market.backend.sources.tickstream_contracts import instant
    async def run():
        m = Market(None,tmp_path)
        try:
            await m.start(load_catalogs=False)
            src = m.registry.entry("tickstream").source
            now = instant("2026-12-14T14:00:00Z","CME")
            src.clock = lambda: now
            wire = Wire()
            src.connect = wire.connect
            src.rest = AsyncMock(return_value=symbols("Z6",None))
            m.instruments.start_loading = lambda **kwargs: None
            await src.panel_configure("save",{"apiKey":"test-only"})
            await m.instruments.load(src.id,"xcme","contracts")
            pool = src.shared()
            old = pool.listen(src.contracts.records["MNQ"])
            assert (await anext(old))["contractId"]=="MNQZ2026"
            ws = wire.sockets[0]
            ws.tick("MNQ",now)
            await wait_for(lambda: pool.feeds["MNQZ2026"].sequence==1)
            src.contracts.confirmed.pop("MNQ")
            pool.check(pool.feeds["MNQZ2026"],now)
            assert (await anext(old))["reason"]=="mapping_uncertain"
            now += 10**10
            src.rest.return_value=symbols("H7","2026-12-14T14:00:05Z")
            await src.refresh(force=True)
            pool.check(pool.feeds["MNQZ2026"],now)
            status = await anext(old)
            assert status["state"]=="contract_changed" and int(status["reviewFrom"]) < now
            assert (await m.public.record("xcme:MNQH2027"))["symbol"]=="MNQH2027"
            await old.aclose()
            assert ws.closed
        finally:
            await m.close()
    asyncio.run(run())
