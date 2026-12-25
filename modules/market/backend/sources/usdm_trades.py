"""Public USD-M aggregate prints and mark updates. Never uses private order endpoints."""
import asyncio
import time
from decimal import Decimal
import aiohttp

from ..common import MarketError
from .crypto_live import BINANCE_USDM

MS = 1_000_000


class Decoder:
    def __init__(self, key, symbol, generation):
        self.identity = dict(instrument=key,contractInstrumentId=key,contractId=symbol,generation=generation)
        self.sequence = 0
        self.last_id = None
        self.mark_at = 0
        self.mark = {}

    def status(self, state, reason):
        return dict(self.identity,type="status",sequence=self.sequence,at=str(time.time_ns()),state=state,reason=reason)

    def read(self, data, now):
        if data.get("s") != self.identity["contractId"]:
            return None
        kind = data.get("e")
        if kind not in ("markPriceUpdate","aggTrade"):
            return None
        at = int(data["E" if kind=="markPriceUpdate" else "T"])*MS
        if not -2_000*MS <= now-at <= 5_000*MS:
            raise ValueError("stale")
        price = Decimal(data["p"])
        if not price.is_finite() or price<=0:
            raise ValueError("invalid_price")
        if kind=="markPriceUpdate":
            if at < self.mark_at:
                return None
            self.mark_at = at
            self.mark = dict(markPrice=str(data["p"]),fundingRate=str(data["r"]),
                             nextFundingTime=str(int(data["T"])*MS))
            fields = dict(type="mark",aggressorSide="unknown",size="0")
        else:
            if not self.mark_at:
                return None
            if now-self.mark_at > 5_000*MS:
                raise ValueError("stale")
            number = int(data["a"])
            if self.last_id is not None:
                if number <= self.last_id:
                    return None
                if number != self.last_id+1:
                    raise ValueError("gap")
            self.last_id = number
            fields = dict(type="trade",aggressorSide="sell" if data["m"] else "buy",
                          size=str(data["q"]),tradeId=str(number))
        self.sequence += 1
        return dict(self.identity,**fields,**self.mark,sourceKind="live",price=str(data["p"]),
                    sequence=self.sequence,receivedAt=str(now),exchangeTime=str(at))


async def listen(market, entry, key, code, generation):
    decoder = Decoder(key,code,generation)
    name = code.lower()
    url = f"{BINANCE_USDM}?streams={name}@aggTrade/{name}@markPrice@1s"
    try:
        ws = await asyncio.wait_for(market.egress.websocket("binance",url,heartbeat=20),12)
        try:
            yield decoder.status("connected","awaiting_trade")
            while market.registry.usable(entry):
                data = await asyncio.wait_for(ws.receive_json(),8)
                row = decoder.read(data["data"],time.time_ns())
                if row is not None:
                    yield row
            yield decoder.status("disconnected","manual_disconnect")
        finally:
            await ws.close()
    except (TimeoutError,MarketError,aiohttp.ClientError,OSError,KeyError,ValueError,TypeError,ArithmeticError) as err:
        state = str(err) if str(err) in ("stale","gap") else "disconnected"
        yield decoder.status(state,{"gap":"ticks_lagged","stale":"no_trade"}.get(state,"network_error"))
