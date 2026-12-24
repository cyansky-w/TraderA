from decimal import Decimal as D
from modules.trading.backend.models import State, Terms, Tick
from modules.trading.backend.matching import MatchingEngine

def test_mnq_round_trip():
    engine = MatchingEngine()
    terms = Terms("MNQH2026", D("0.25"), D("2"), D("0.60"))
    initial = State.ready(terms, balance=D("50000"), sequence=2)
    buy = engine.submit_order(initial, side="buy", qty=1, kind="market").state
    opened = engine.process_tick(buy, Tick.at(buy, 3, "21002", 3, "sell"))
    assert opened.fills[0].price == D("21002.25")
    assert opened.state.unrealizedPnl == D("-0.50")
    assert opened.state.equity == D("49998.90")
    sell = engine.submit_order(opened.state, side="sell", qty=1, kind="market", reduceOnly=True).state
    closed = engine.process_tick(sell, Tick.at(sell, 4, "21012.50", 1, "buy"))
    assert closed.fills[0].price == D("21012.25")
    assert closed.state.balance == closed.state.equity == D("50018.80")
    assert closed.state.fees == D("1.20") and closed.state.netQty == 0
    assert initial.balance == D("50000") and initial.netQty == 0

import pytest

engine = MatchingEngine()
terms = Terms("MNQH2026", D("0.25"), D("2"), D("0.60"))

def test_limit_and_priority():
    s = State.ready(terms)
    for qty in (2,2):
        s = engine.submit_order(s, "buy", qty, "limit", D("21000")).state
    for i, (price, side) in enumerate([("21000","sell"),("20999.75","buy"),("20999.75","unknown")],1):
        s = engine.process_tick(s, Tick.at(s, i, price, 3, side)).state
        assert s.netQty == 0
    r = engine.process_tick(s, Tick.at(s, 4,"20999.75",3,"sell"))
    assert [f.qty for f in r.fills] == [2,1]
    assert r.state.netQty == 3 and r.state.average == 21000
    assert engine.cancel_order(r.state, r.state.orders[-1].orderId).state.orders[-1].remainingQty == 0

def test_reverse_and_emergency():
    s = engine.submit_order(State.ready(terms), "sell", 2, "market").state
    s = engine.process_tick(s, Tick.at(s,1,"101",2,"buy")).state
    assert s.average == D("100.75") and s.netQty == -2
    s = engine.submit_order(s, "buy", 3, "market").state
    s = engine.process_tick(s, Tick.at(s,2,"99",3,"buy")).state
    assert s.realizedPnl == D("6") and s.netQty == 1
    s = engine.apply_status(s, "disconnected").state
    with pytest.raises(ValueError):
        engine.submit_order(s, "buy", 1, "market")
    for _ in range(2):
        s = engine.submit_order(s, "sell", 1, "market", reduceOnly=True).state
    s = engine.apply_status(s, "connected").state
    s = engine.process_tick(s, Tick.at(s,3,"100",2,"sell")).state
    assert s.netQty == 0 and not any(o.remainingQty for o in s.orders)

@pytest.mark.parametrize("side,aggressor,mark", [("buy","sell","99.75"),("sell","buy","100.25")])
def test_fifo_across_aliases_and_changes(side,aggressor,mark):
    s = State.ready(terms)
    for name in ("MNQ","MNQH2026"):
        s = engine.submit_order(s,side,3,"limit",D(100),instrumentId=name).state
    a,b = s.orders
    s = engine.amend_order(s,a.orderId,2).state
    assert s.orders[0].orderId==a.orderId
    s = engine.amend_order(s,a.orderId,4,received=1).state
    assert s.orders[0]==b
    for i,px,direction in [(1,"100",aggressor),(2,mark,side),(3,mark,"unknown")]:
        result = engine.process_tick(s,Tick.at(s,i,px,4,direction))
        assert not result.fills
        s = result.state
    result = engine.process_tick(s,Tick.at(s,4,mark,4,aggressor))
    assert [(f.price,f.qty) for f in result.fills]==[(D(100),3),(D(100),1)]
    assert abs(result.state.netQty)==4
    with pytest.raises(ValueError):
        engine.cancel_order(result.state,a.orderId,1)


@pytest.mark.parametrize("health",["disconnected","stale","overflow","gap"])
def test_degraded_reductions_and_cancel(health):
    s = engine.submit_order(State.ready(terms),"buy",3,"limit",D(100)).state
    s = engine.apply_status(s,health).state
    order=s.orders[0].orderId
    for qty,price in [(4,100),(2,101)]:
        with pytest.raises(ValueError):
            engine.amend_order(s,order,qty,D(price))
    s = engine.amend_order(s,order,2).state
    assert engine.cancel_order(s,order).state.orders[0].cancelledQty==2


def test_isolated_settlement_no_slippage():
    s = engine.submit_order(State.ready(terms),"buy",2,"market").state
    s = engine.process_tick(s,Tick.at(s,1,"101",2,"sell")).state
    s = engine.submit_order(s,"buy",1,"limit",D(99)).state
    s = engine.apply_status(s,"contract_changed").state
    assert engine.process_tick(s,Tick.at(s,2,"98",3,"sell")).state==s
    with pytest.raises(ValueError):
        engine.settle_isolated_position(s,D("100.01"),2,3)
    result = engine.settle_isolated_position(s,D(100),2,3)
    assert result.fills[0].source=="settlement" and result.fills[0].price==100
    assert result.state.balance==D("-7.40") and not any(o.remainingQty for o in result.state.orders)
