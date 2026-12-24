import pytest
from modules.trading.backend.sessions import Sessions

def test_replay_time_and_branch_are_independent(tmp_path):
    sessions = Sessions(tmp_path / "book.db")
    source = sessions.open(mode="replay", clock="100")
    sessions.snapshot(source.sessionId, name="start")
    sessions.advance_to(source.sessionId, at="300")
    with pytest.raises(ValueError, match="clock"):
        sessions.advance_to(source.sessionId, at="200")
    branch = sessions.branch(source.sessionId, at="200")
    assert branch.sessionId != source.sessionId and branch.clock == "200"
    assert sessions.snapshot(source.sessionId, name="end").clock == "300"
    sessions.close()

def test_branch_contains_open_order_not_its_future_cancel(tmp_path):
    from modules.trading.backend.models import Terms
    from decimal import Decimal as D
    s = Sessions(tmp_path/"b")
    sid = s.open("replay", clock="100").sessionId
    terms = Terms("MNQH2026", D(".25"), D("2"), D(".60"), "mnq")
    s.ensure(sid, terms)
    row = dict(contractInstrumentId="mnq", contractId="MNQH2026", exchangeTime="110", price="21000",
               size="1", aggressorSide="buy", generation=1, sequence=1)
    assert s.feed_tick(sid,row) == "queued"
    assert s.feed_tick(sid,row) == "duplicate"
    s.advance_to(sid,"110")
    payload = dict(contractInstrumentId="mnq",side="buy",qty="1",kind="limit",limitPrice="20999")
    first = s.command(sid,"a","submit",payload)
    assert first == s.command(sid,"a","submit",payload)
    with pytest.raises(ValueError):
        s.command(sid,"a","submit",dict(payload,qty="2"))
    snap = s.snapshot(sid,"before")
    s.advance_to(sid,"160")
    s.command(sid,"b","cancel",dict(contractInstrumentId="mnq",orderId=first["orderId"],expectedVersion=1))
    assert s.branch(sid,"140").books["mnq"].orders[0].remainingQty == 1
    assert s.restore(snap.snapshotId).books["mnq"].orders[0].remainingQty == 1
    assert s.store.load(sid).books["mnq"].orders[0].remainingQty == 0
    with pytest.raises(ValueError):
        s.feed_tick(s.open("live_sim").sessionId,row)
    s.close()
