from decimal import Decimal as D
import pytest
from modules.trading.backend.sessions import Sessions
from modules.trading.backend.subscriptions import describe


def terms():
    from modules.trading.backend.perpetual import contract
    return contract(dict(venueId="binance",marketType="swap",base="BTC",quote="USDT",settle="USDT",
                         contractOrientation="linear",symbol="BTC/USDT:USDT",instrumentId="btc"))


def event(seq, at, **extra):
    return dict(contractInstrumentId="btc",contractId="BTCUSDT",exchangeTime=str(at),receivedAt=str(at),
                generation=1,sequence=seq,price="50000",size="0.010",aggressorSide="sell",
                markPrice="50000",fundingRate="0.0001",nextFundingTime="100", **extra)


def order(side="buy",qty="0.01",**fields):
    return dict(contractInstrumentId="btc",side=side,qty=qty,kind="market",leverage=5,**fields)


@pytest.mark.parametrize("side,sign",[("buy",1),("sell",-1)])
def test_perpetual_replay_fee_funding_branch_and_restore(tmp_path,side,sign):
    s = Sessions(tmp_path/"db",crypto=True)
    sid = s.open("replay",clock="1").sessionId
    s.ensure(sid,terms())
    s.feed_tick(sid,event(1,10))
    s.advance_to(sid,10)
    r = s.command(sid,"open","submit",order(side))
    assert D(str(r["qty"])) == D(".01")
    s.feed_tick(sid,event(2,20))
    a = s.advance_to(sid,20)
    assert a.books["btc"].netQty == 10*sign
    assert a.books["btc"].fees == (D(50000)+D(".1")*sign)*D(".01")*D(".0005")
    snap = s.snapshot(sid,"open")
    for seq in (3,4):
        s.feed_tick(sid,event(seq,100+seq))
    a = s.advance_to(sid,110)
    assert a.books["btc"].funding == -sign*D(".05")
    assert len(a.books["btc"].fundingHistory)==1
    view = describe(a,s.store.fills(sid))
    assert D(str(view["books"][0]["netQty"])) == sign*D(".01")
    assert D(str(view["usedMargin"])) == 100
    assert s.store.replay_verify(sid)==a.balance
    assert s.restore(snap.snapshotId).books["btc"].funding==0
    assert s.branch(sid,20).books["btc"].netQty==10*sign
    s.close()


def test_precision_leverage_and_frozen_orders(tmp_path):
    s=Sessions(tmp_path/"db",crypto=True)
    sid=s.open("live_sim").sessionId
    s.ensure(sid,terms())
    s.tick(sid,event(1,1))
    for req in [order(qty="0.0009"),order(qty="6"),dict(order(),leverage=21)]:
        with pytest.raises(ValueError):
            s.command(sid,"bad","submit",req)
    s.command(sid,"one","submit",dict(order(qty="4"),kind="limit",limitPrice="49000"))
    with pytest.raises(ValueError,match="保证金"):
        s.command(sid,"two","submit",order(qty="2"))
    s.close()


def test_mark_is_not_a_trade_and_cannot_fill_orders(tmp_path):
    s=Sessions(tmp_path/"db",crypto=True)
    sid=s.open("live_sim").sessionId
    s.ensure(sid,terms())
    s.tick(sid,event(1,1))
    s.command(sid,"one","submit",order())
    s.tick(sid,event(2,2,type="mark"))
    assert not s.store.fills(sid)
    s.tick(sid,event(3,3))
    assert len(s.store.fills(sid))==1
    s.close()


def test_mark_reordering_cannot_charge_same_funding_twice(tmp_path):
    s=Sessions(tmp_path/"db",crypto=True)
    sid=s.open("live_sim").sessionId
    s.ensure(sid,terms())
    s.tick(sid,event(1,1))
    s.command(sid,"open","submit",order())
    s.tick(sid,event(2,2))
    s.tick(sid,event(3,101,type="mark"))
    s.tick(sid,dict(event(4,99),receivedAt="102"))
    b=s.tick(sid,event(5,103)).books["btc"]
    assert b.funding==D("-.05")
    assert len(b.fundingHistory)==1
    s.close()


def test_gap_price_cannot_open_an_unfunded_position(tmp_path):
    s=Sessions(tmp_path/"db",crypto=True)
    sid=s.open("live_sim").sessionId
    s.ensure(sid,terms())
    s.tick(sid,event(1,1))
    s.command(sid,"open","submit",order(qty="4.98"))
    b=s.tick(sid,dict(event(2,2),price="60000",markPrice="60000",size="5")).books["btc"]
    assert b.netQty==0 and b.orders[-1].status=="cancelled"
    s.close()


def test_mark_liquidates_without_matching_pending_limits(tmp_path):
    s=Sessions(tmp_path/"db",crypto=True)
    sid=s.open("live_sim").sessionId
    s.ensure(sid,terms())
    s.tick(sid,event(1,1))
    s.command(sid,"open","submit",order(qty="4"))
    s.tick(sid,dict(event(2,2),size="4"))
    s.command(sid,"limit","submit",dict(order(qty=".02"),kind="limit",limitPrice="49000"))
    a=s.tick(sid,dict(event(3,3,type="mark"),markPrice="37500"))
    assert not a.books["btc"].netQty and not any(o.remainingQty for o in a.books["btc"].orders)
    assert s.store.fills(sid)[-1]["source"]=="liquidation"
    assert s.store.replay_verify(sid)==a.balance
    s.close()


def test_funding_boundary_without_print_and_maker_reconciliation(tmp_path):
    s=Sessions(tmp_path/"db",crypto=True)
    sid=s.open("replay",clock="0").sessionId
    s.ensure(sid,terms())
    s.feed_tick(sid,event(1,10))
    s.advance_to(sid,10)
    r=s.command(sid,"maker","submit",dict(order(),kind="limit",limitPrice="49999"))
    assert D(r["remainingQty"])==D(".01")
    s.feed_tick(sid,dict(event(2,20),price="49998.9",size=".005"))
    b=s.advance_to(sid,20).books["btc"]
    assert b.netQty==5 and b.orders[-1].status=="partial"
    assert b.fees==D(49999)*D(".005")*D(".0002")
    a=s.advance_to(sid,100)
    assert a.books["btc"].funding==D("-.025")
    s.close()
    s=Sessions(tmp_path/"db",crypto=True)
    assert s.store.replay_verify(sid)==a.balance
    s.close()


def test_replay_fill_history_includes_funding_after_closing_and_uses_mark_only_for_valuation(tmp_path):
    s=Sessions(tmp_path/"db",crypto=True)
    sid=s.open("replay",clock="0").sessionId
    s.ensure(sid,terms())
    s.feed_tick(sid,event(1,1))
    s.advance_to(sid,1)
    s.command(sid,"open","submit",order())
    s.feed_tick(sid,event(2,2))
    s.advance_to(sid,100)
    s.command(sid,"close","submit",order("sell"))
    s.feed_tick(sid,event(3,101))
    a=s.advance_to(sid,101)
    assert a.books["btc"].netQty==0
    assert describe(a,s.store.fills(sid))["payments"][0]["contractId"]=="BTCUSDT"
    assert s.store.replay_verify(sid)==a.balance
    s.close()
