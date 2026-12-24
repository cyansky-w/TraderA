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

def test_retry_after_cancel_and_restart(tmp_path):
    from modules.trading.backend.models import Terms
    from decimal import Decimal as D
    s = Sessions(tmp_path/"db")
    sid = s.open("demo",clock="100").sessionId
    s.ensure(sid,Terms("MNQ",D(".25"),D(2),D(".6"),"m"))
    s.status(sid,"m","active")
    p = dict(contractInstrumentId="m",side="buy",qty="3",kind="limit",limitPrice="21000")
    first = s.command(sid,"first","submit",p)
    s.command(sid,"cancel","cancel",dict(contractInstrumentId="m",orderId=first["orderId"],expectedVersion=1))
    s.close()
    s = Sessions(tmp_path/"db")
    assert s.retry_submit(sid) == first
    assert s.store.load(sid).books["m"].orders[0].status == "cancelled"
    s.close()

def test_branch_at_0942_new_york(tmp_path):
    from modules.trading.backend.demo import nanos
    from modules.trading.backend.models import Terms
    from decimal import Decimal as D
    s = Sessions(tmp_path/"db")
    def at(m):
        return str(nanos(f"2025-12-22T14:{m}:00Z"))
    sid = s.open("replay",clock=at(30)).sessionId
    s.ensure(sid,Terms("MNQ",D(".25"),D(2),D(".6"),"m"))
    def advance(i,m):
        s.feed_tick(sid,dict(contractInstrumentId="m",contractId="MNQ",exchangeTime=at(m),
                    price="21000",size="2",aggressorSide="buy",generation=1,sequence=i))
        return s.advance_to(sid,at(m))
    buy = dict(contractInstrumentId="m",side="buy",qty="1",kind="market")
    advance(1,30)
    s.command(sid,"open","submit",buy)
    advance(2,31)
    s.advance_to(sid,at(35))
    s.command(sid,"add","submit",buy)
    advance(3,36)
    s.advance_to(sid,at(40))
    o=s.command(sid,"limit","submit",dict(buy,kind="limit",limitPrice="20999"))
    s.advance_to(sid,at(45))
    s.command(sid,"cancel","cancel",dict(contractInstrumentId="m",orderId=o["orderId"],expectedVersion=1))
    s.advance_to(sid,at(50))
    s.command(sid,"close","submit",dict(buy,side="sell",qty="2"))
    assert advance(4,51).books["m"].netQty==0
    fork=s.branch(sid,at(42))
    assert fork.books["m"].netQty==2 and fork.books["m"].orders[-1].remainingQty==1
    assert len(s.store.fills(fork.sessionId))==2
    assert not s.store.receipt(fork.sessionId,"cancel",{})
    s.close()

def test_demo_forks_are_owned_replays_not_active_demo(tmp_path):
    s = Sessions(tmp_path/"db")
    source = s.open("demo",clock="100")
    sid = source.sessionId
    snap = s.snapshot(sid,"saved","A")
    for fork in (s.branch(sid,"100","A"),s.restore(snap.snapshotId,"A")):
        assert (fork.mode, fork.owner)==("replay","A")
        assert s.advance_to(fork.sessionId,"200").clock=="200"
    with pytest.raises(ValueError):
        s.restore(snap.snapshotId,"B")
    assert s.store.load(sid)==source
    s.close()


def test_same_sequence_distinct_contracts_daily_roll_and_resume(tmp_path):
    from modules.trading.backend.models import Terms
    from decimal import Decimal as D
    s=Sessions(tmp_path/"db")
    sid=s.open("replay",clock="1").sessionId
    def push(k,n,px,day,target=sid):
        row=dict(contractInstrumentId=k,contractId=k,exchangeTime=str(10*n),generation=1,sequence=n,
                 price=str(px),size="3",aggressorSide="buy",day=day)
        assert s.feed_tick(target,row)=="queued"
    for k in ("MNQ","NQ"):
        s.ensure(sid,Terms(k,D(".25"),D(2),D(".6"),k))
        push(k,1,100,"day1")
    a=s.advance_to(sid,"10")
    assert [b.sequence for b in a.books.values()]==[1,1]
    s.command(sid,"buy","submit",dict(contractInstrumentId="MNQ",side="buy",qty="1",kind="market"))
    push("MNQ",2,101,"day1")
    before=s.advance_to(sid,"20")
    snap=s.snapshot(sid,"before roll")
    for target in (sid,s.restore(snap.snapshotId).sessionId):
        push("MNQ",3,105,"day2",target)
        a=s.advance_to(target,"30")
        assert a.dayStart==before.equity and a.equity-a.dayStart==8
        assert a.books["NQ"].mark==100
    s.close()
