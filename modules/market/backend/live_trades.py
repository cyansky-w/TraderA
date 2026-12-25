"""One incremental feed per dated contract. Historical series never enter these queues."""
import asyncio
from collections import OrderedDict
from dataclasses import dataclass, field
from decimal import Decimal
from talyx_sdk import ContractError


@dataclass
class Channel:
    key: str
    code: str
    generation: int
    at: int
    sequence: int = 0
    state: str = "connected"
    listeners: set = field(default_factory=set)

    def identity(self):
        return dict(instrument=self.key, contractInstrumentId=self.key, contractId=self.code,
                    generation=self.generation, sequence=self.sequence)

    def status(self):
        return dict(self.identity(), type="status", at=str(self.at), state=self.state)

    def send(self, message):
        for queue in tuple(self.listeners):
            if queue.full():
                while not queue.empty():
                    queue.get_nowait()
                queue.put_nowait({**self.status(), "state": "overflow"})
                queue.put_nowait(None)
                self.listeners.remove(queue)
            else:
                queue.put_nowait(message)


class LiveTradesHub:
    def __init__(self, market):
        self.market = market
        self.channels = {}
        self.receipts = OrderedDict()
        self.counter = market.root / "trade-generation"
        self.capacity = 256

    def _next(self):
        value = int(self.counter.read_text()) + 1 if self.counter.exists() else 1
        tmp = self.counter.with_suffix(".tmp")
        tmp.write_text(str(value))
        tmp.replace(self.counter)
        return value

    def source(self):
        entry = self.market.registry.entries.get("futures_fixture")
        if not entry or not (self.market.root / "futures_fixture/p03-demo.enabled").is_file():
            raise ContractError("unavailable", "No enabled incremental demo feed")
        entry.source._check()
        return entry.source

    async def open(self, params):
        from contextlib import aclosing
        if bool(params.get("instrumentId")) == bool(params.get("symbol")):
            raise ContractError("invalid_input", "Select one instrument")
        record = await self.market.public.record(params.get("instrumentId") or params["symbol"])
        if record.get("venueId") == "binance":
            from .sources.usdm_trades import listen
            entry = self.market.registry.entries.get("binance")
            base = record.get("base")
            if (not entry or not self.market.registry.usable(entry) or base not in ("BTC","ETH")
                    or record.get("marketType") != "swap" or record.get("contractOrientation") != "linear"
                    or record.get("symbol") != f"{base}/USDT:USDT" or record.get("active") is False
                    or params.get("contractId") not in (None,base+"USDT")):
                raise ContractError("unavailable","Binance USD-M contract unavailable")
            async with aclosing(listen(self.market,entry,record["instrumentId"],base+"USDT",self._next())) as rows:
                async for row in rows:
                    yield row
            return
        entry = self.market.registry.entries.get("tickstream")
        if entry and self.market.registry.usable(entry) and not entry.source.demo:
            if record.get("venueId") != "xcme":
                raise ContractError("unavailable", "Select a CME future")
            async with aclosing(entry.source.shared().listen(record,params.get("contractId"))) as events:
                async for event in events:
                    yield event
            return
        source = self.source()
        name = record["symbol"]
        if name not in source.records or source.records[name]["instrumentId"] != record["instrumentId"]:
            raise ContractError("unavailable", "No incremental source for instrument")
        root = record["underlyingSymbol"]
        code = params.get("contractId") or (source._contract(root, source.reference) if root == name else name)
        if code not in {r[2] for r in source.intervals[root]} or name not in (root, code):
            raise ContractError("invalid_input", "Contract mismatch")
        if code not in self.channels:
            self.channels[code] = Channel(source.records[code]["instrumentId"], code, self._next(), source.reference)
        stream = self.channels[code]
        queue = asyncio.Queue(self.capacity)
        stream.listeners.add(queue)
        try:
            yield stream.status()
            while (item := await queue.get()) is not None:
                yield item
        finally:
            stream.listeners.discard(queue)
            if not stream.listeners and self.channels.get(code) is stream:
                del self.channels[code]

    async def fixture_step(self, trade_id):
        row = self.source().by_id[trade_id]
        code = row["contractId"]
        return self.control(dict(command="step", stepId=trade_id, contractId=code,
                                 at=str(row["time"]), generation=self.channels[code].generation, tradeId=trade_id))

    def control(self, cmd):
        source = self.source()
        code = cmd["contractId"]
        stream = self.channels.get(code)
        if not stream or not stream.listeners:
            raise ContractError("unavailable", "Wait for a subscriber")
        key = (code, cmd["generation"], cmd["stepId"])
        if key in self.receipts:
            original, result = self.receipts[key]
            if original != cmd:
                raise ContractError("conflict", "Step payload changed")
            return result
        if stream.generation != cmd["generation"]:
            raise ContractError("conflict", "Stale connection")
        at = int(cmd["at"])
        if cmd["command"] == "step":
            row = source.by_id.get(cmd.get("tradeId"))
            if cmd.get("tradeId") and (not row or row["contractId"] != code or row["time"] != at):
                raise ContractError("invalid_input", "Fixture trade mismatch")
            price, size, side = ((row["price"], str(row["size"]), "buy" if row["side"] == 1 else "sell")
                                 if row else (cmd.get("price"), cmd.get("size"), cmd.get("aggressorSide")))
            if (not price or Decimal(price) <= 0 or not size or not size.isdigit() or int(size) < 1
                    or side not in ("buy", "sell", "unknown") or stream.state != "connected"):
                raise ContractError("invalid_input", "Invalid trade or feed not ready")
            stream.at = at
            stream.sequence += 1
            stream.send(dict(stream.identity(), type="trade", exchangeTime=str(at), receivedAt=str(at),
                             sourceKind="fixture", price=price, size=size, aggressorSide=side,
                             tradeId=cmd.get("tradeId") or cmd["stepId"]))
        else:
            state = cmd.get("state") or "connected"
            if cmd["command"] == "clock" and at - stream.at > 90_000_000_000:
                state = "stale"
            if cmd["command"] == "reset" or (state == "connected" and stream.state != state):
                stream.generation, stream.sequence = self._next(), 0
            stream.at, stream.state = at, state
            msg = stream.status()
            if state == "contract_changed":
                new = cmd.get("nextContractId")
                if new not in source.records or source._contract(source.records[code]["underlyingSymbol"], at) != new:
                    raise ContractError("invalid_input", "Invalid rollover")
                msg.update(previousContractId=code, contractId=new,
                           contractInstrumentId=source.records[new]["instrumentId"])
            stream.send(msg)
        result = stream.status()
        self.receipts[key] = cmd, result
        if len(self.receipts) > 1024:
            self.receipts.popitem(last=False)
        return result

    def close(self):
        for stream in self.channels.values():
            for queue in stream.listeners:
                while not queue.empty():
                    queue.get_nowait()
                queue.put_nowait(None)
        self.channels.clear()
