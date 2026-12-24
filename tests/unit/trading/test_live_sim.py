from decimal import Decimal as D

from modules.trading.backend.models import Terms
from modules.trading.backend.sessions import Sessions


def test_closed_reason_uses_verified_market_calendar():
    import asyncio
    from unittest.mock import AsyncMock
    from modules.trading.backend.market_time import closed_reason, nanos
    ctx = AsyncMock()
    ctx.call.return_value = {"evidence":"verified","sessions":[{"open":"2026-12-27T23:00:00Z"}]}
    at = nanos("2026-12-24T18:15:00Z")
    assert "2026-12-27 23:00 UTC" in asyncio.run(closed_reason(ctx,at))
    ctx.call.return_value["evidence"] = "unknown"
    assert "待核实" in asyncio.run(closed_reason(ctx,at))


def test_buffered_print_and_reconnect(tmp_path):
    s = Sessions(tmp_path/"db")
    sid = s.open("live_sim").sessionId
    s.ensure(sid,Terms("MNQH2027",D(".25"),D(2),D(".6"),"m","MNQ",sourceId="tickstream"))
    s.status(sid,"m","active",4,7)
    body = dict(contractInstrumentId="m",side="buy",qty="2",kind="market")
    first = s.command(sid,"a","submit",body,at=101,watermark=(4,7))
    assert "acceptedSequence" not in first
    def tick(seq,at,gen=4):
        return s.tick(sid,dict(contractInstrumentId="m",contractId="MNQH2027",generation=gen,
                     sequence=seq,receivedAt=str(at),price="100",size="1",aggressorSide="buy",
                     tradeId="raw-sentinel")).books["m"]
    assert tick(8,100).netQty == 0
    assert tick(9,103).netQty == 1
    assert b"raw-sentinel" not in s.store.db.execute("SELECT data FROM accounts").fetchone()[0]
    s.close()
    s = Sessions(tmp_path/"db")
    assert s.command(sid,"a","submit",body,at=108,watermark=(4,9)) == first
    assert s.store.load(sid).books["m"].orders[0].acceptedSequence == 7
    s.status(sid,"m","connected",5,0)
    assert tick(1,111,5).netQty == 2
    assert tick(10,112,4).generation == 5
    assert s.store.replay_verify(sid) == D("49998.80")
    s.close()
