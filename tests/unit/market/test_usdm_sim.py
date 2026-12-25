from decimal import Decimal
import pytest


def test_mark_trade_gap_and_stale():
    from modules.market.backend.sources.usdm_trades import Decoder
    from modules.market.backend.models.actions import LiveTradeMessage
    d = Decoder("btc","BTCUSDT",4)
    t = 1765000000000
    now = t*1000000
    mark = dict(e="markPriceUpdate",s="BTCUSDT",E=t,T=t+10000,p="50000.234",r="-0.00006")
    trade = dict(e="aggTrade",s="BTCUSDT",E=t,T=t,a=7,m=True,p="50000.10",q="0.002")
    assert d.read(trade,now) is None
    a = d.read(mark,now)
    assert a["type"]=="mark" and a["sequence"]==1
    assert a["nextFundingTime"]==str(now+10000000000)
    b = d.read(trade,now)
    assert LiveTradeMessage.model_validate(b).aggressorSide=="sell"
    assert Decimal(b["size"])==Decimal(".002") and b["sequence"]==2
    assert d.read(trade,now) is None
    with pytest.raises(ValueError,match="gap"):
        d.read(dict(trade,a=9),now)
    with pytest.raises(ValueError,match="stale"):
        d.read(mark,now+12000000000)
