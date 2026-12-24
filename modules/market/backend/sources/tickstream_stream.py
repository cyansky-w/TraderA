"""A single supervised transport per source. Each listener owns its bounded queue."""
import asyncio
from contextlib import aclosing
import random
import time
from dataclasses import dataclass, field
from decimal import InvalidOperation

import aiohttp

from ..common import MarketError
from .tickstream_contracts import SECOND, is_open
from .tickstream_history import MINUTE, values
from .tickstream_protocol import tick_ns


@dataclass
class Feed:
    root: str
    code: str
    iid: str
    generation: int
    listeners: set = field(default_factory=set)
    sequence: int = 0
    state: str = "waiting"
    reason: str = ""
    last: int = 0
    lag: int = 0

    def identity(self):
        return dict(instrument=self.iid, contractInstrumentId=self.iid, contractId=self.code,
                    generation=self.generation, sequence=self.sequence)

    def status(self, now):
        return dict(**self.identity(), type="status", state=self.state, reason=self.reason, at=str(now))

    def publish(self, row, reset=False):
        for q in tuple(self.listeners):
            if reset or q.full():
                while not q.empty():
                    q.get_nowait()
                if not reset:
                    q.put_nowait(dict(self.status(self.last), state="overflow", reason="slow_consumer"))
                    q.put_nowait(None)
                    self.listeners.remove(q)
                    continue
            q.put_nowait(row)


class Pool:
    def __init__(self, source):
        self.source = source
        self.contracts = source.contracts
        self.clock = source.clock
        self.feeds = {}
        self.task = self.ws = None
        self.permission = "permission_unknown"
        self.sent = set()
        self.blocked = {}
        self.send_lock = asyncio.Lock()

    def generation(self):
        return self.source.market.live_trades._next()

    def state(self, f, state, reason, **extra):
        if f.state == "contract_changed" or (f.state, f.reason) == (state, reason):
            return
        if state == "connected":
            f.generation, f.sequence, f.last = self.generation(), 0, self.clock()
        f.state, f.reason = state, reason
        f.publish({**f.status(self.clock()), **extra}, reset=True)

    def check(self, f, now):
        if self.contracts.current.get(f.root) != f.code:
            old = self.contracts.months[f.code]
            review = {k:old[k] for k in ("reviewFrom","reviewUntil") if k in old}
            self.state(f, "contract_changed", "rollover", previousContractId=f.code, **review)
        elif self.permission or f.root in self.blocked:
            self.state(f, "disconnected", self.permission or self.blocked[f.root])
        elif not self.contracts.valid(f.root, now):
            self.state(f, "gap", "mapping_uncertain")
        elif not is_open(now):
            self.state(f, "disconnected", "market_closed")
        elif f.state == "connected" and now-f.last >= 10*SECOND:
            self.state(f, "stale", "no_trade")
        elif f.state in ("waiting", "disconnected") or f.reason == "mapping_uncertain":
            self.state(f, "connected", "awaiting_trade")

    async def sync(self):
        async with self.send_lock:
            if not self.ws:
                return
            roots = {f.root for f in self.feeds.values() if f.listeners and f.state != "contract_changed"}
            for op, group in (("unsubscribe", self.sent-roots), ("subscribe", roots-self.sent)):
                if group:
                    await self.ws.send_json(dict(op=op,channel="ticks",symbols=sorted(group)))
            self.sent = roots

    async def listen(self, record, requested=None):
        root = record["underlyingSymbol"]
        await self.source.refresh()
        code = requested or (self.contracts.current.get(root) if record["symbol"] == root else record["symbol"])
        if (code not in self.contracts.months or self.contracts.months[code]["root"] != root
                or record["symbol"] not in (root, code)):
            raise MarketError("invalid_input", "合约月份待核实")
        f = self.feeds.get(code)
        if not f:
            iid = self.contracts.records[code]["instrumentId"]
            f = self.feeds[code] = Feed(root,code,iid,self.generation())
        q = asyncio.Queue(256)
        f.listeners.add(q)
        try:
            if self.contracts.current.get(root) != code:
                self.check(f,self.clock())
                yield {**f.status(self.clock()), **{k:self.contracts.months[code][k]
                      for k in ("reviewFrom","reviewUntil") if k in self.contracts.months[code]}}
                return
            if self.task is None or self.task.done():
                self.task = asyncio.create_task(self.run())
            elif self.ws:
                await self.sync()
                self.check(f,self.clock())
            if f.state != "waiting" and q.empty():
                yield f.status(self.clock())
            while (item := await q.get()) is not None:
                yield item
                if item.get("state") in ("overflow","contract_changed"):
                    return
        finally:
            f.listeners.discard(q)
            if not f.listeners and self.feeds.get(code) is f:
                del self.feeds[code]
            if not self.feeds:
                await self.close()
            elif self.ws:
                await self.sync()

    async def close(self):
        task, self.task = self.task, None
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        for f in self.feeds.values():
            self.state(f, "disconnected", "manual_disconnect")
            f.publish(None)
        self.feeds.clear()

    def trade(self, row, now):
        root = row.get("symbol")
        f = self.feeds.get(self.contracts.current.get(root))
        if not f or root not in self.sent:
            return
        self.check(f,now)
        if f.state not in ("connected", "stale", "gap") or f.reason == "mapping_uncertain":
            return
        try:
            at = tick_ns(row)
            price, size = values(row)
            if row.get("exch") != "CME":
                raise ValueError()
        except (ValueError, KeyError, TypeError, InvalidOperation):
            self.state(f,"gap","invalid_tick")
            return
        if not -2*SECOND <= now-at <= 5*SECOND or now < f.last:
            self.state(f,"stale","clock_skew")
            return
        if at < self.contracts.months[f.code]["start"] or not is_open(at):
            return
        if f.state != "connected":
            self.state(f,"connected","awaiting_trade")
        f.last, f.lag = now, now-at
        f.sequence += 1
        side = row.get("side")
        f.publish(dict(**f.identity(), type="trade", exchangeTime=str(at), receivedAt=str(now),
                       sourceKind="live", price=str(price), size=str(size),
                       aggressorSide=side if side in ("buy","sell") else "unknown"))

    async def monitor(self, ws):
        last_refresh = self.clock()
        was_open = is_open(last_refresh)
        while self.ws is ws:
            await asyncio.sleep(.5)
            now = self.clock()
            opened = is_open(now)
            reopening = opened and not was_open
            was_open = opened
            if reopening:
                self.contracts.confirmed.clear()
            for f in tuple(self.feeds.values()):
                self.check(f,now)
            if not reopening and not any(now-last_refresh >= self.contracts.interval(r,now) for r in self.sent):
                continue
            last_refresh = now
            try:
                await self.source.refresh(force=True)
            except MarketError as exc:
                if exc.status in (401,403):
                    self.permission = "permission_revoked"
                if exc.retry_at:
                    last_refresh = max(now,exc.retry_at-10*SECOND)
                for root in self.sent:
                    if self.contracts.interval(root,now) == 10*SECOND:
                        self.contracts.confirmed.pop(root,None)
            for f in tuple(self.feeds.values()):
                self.check(f,self.clock())
            await self.sync()

    async def run(self):
        attempt = 0
        while self.feeds:
            delay = min(30, 2**min(attempt,5)) + random.random()
            retry = True
            monitor = ws = None
            try:
                await self.source.refresh(force=True)
                ws = await self.source.connect()
                welcome = await asyncio.wait_for(ws.receive_json(), 15)
                if welcome.get("type") == "error":
                    code = welcome.get("error",{}).get("code")
                    if code in ("too_many_connections","reconnecting_too_fast"):
                        delay = 45 if code == "too_many_connections" else 60
                    else:
                        retry = False
                    raise ConnectionError()
                plan = str(welcome.get("plan","")).lower().replace(" ","")
                self.permission = ("delayed" if plan == "free" or welcome.get("delayed") else
                    "" if welcome.get("type") == "welcome" and plan in
                    ("realtime","realtime+l2","realtime_l2","l3") else "permission_unknown")
                self.ws = ws
                self.blocked.clear()
                await self.sync()
                for f in tuple(self.feeds.values()):
                    self.check(f,self.clock())
                monitor = asyncio.create_task(self.monitor(ws))
                while True:
                    if monitor.done():
                        monitor.result()
                        raise ConnectionError()
                    msg = await asyncio.wait_for(ws.receive_json(), 45)
                    now = self.clock()
                    kind = msg.get("type")
                    if kind == "ping":
                        await ws.send_json({"op":"pong"})
                    elif kind == "tick":
                        self.trade(msg,now)
                        attempt = 0
                    elif kind in ("warning","feed"):
                        for f in self.feeds.values():
                            if not msg.get("symbol") or msg["symbol"] == f.root:
                                self.state(f,"gap","ticks_lagged")
                    elif kind in ("error","welcome"):
                        err = msg.get("error") or {}
                        root = msg.get("symbol") or err.get("symbol")
                        code = err.get("code")
                        if code in ("too_many_connections","reconnecting_too_fast"):
                            delay = 45 if code == "too_many_connections" else 60
                            raise ConnectionError()
                        if root and code in ("unknown_symbol","symbol_limit_reached","plan_required"):
                            self.blocked[root] = "permission_revoked" if code == "plan_required" else code
                        else:
                            self.permission = "permission_revoked"
                        for f in self.feeds.values():
                            self.check(f,now)
            except (MarketError,aiohttp.ClientError,OSError,TimeoutError,ValueError,TypeError,AttributeError) as exc:
                if isinstance(exc,MarketError):
                    retry = exc.status not in (401,403)
                    if exc.retry_at:
                        delay = max(delay, (exc.retry_at-time.time_ns())/SECOND)
                for f in self.feeds.values():
                    self.state(f,"disconnected","network_error" if retry else "permission_revoked")
            finally:
                self.ws = None
                self.sent.clear()
                if monitor:
                    monitor.cancel()
                    await asyncio.gather(monitor,return_exceptions=True)
                if ws:
                    if getattr(ws,"close_code",None) == 4029:
                        delay = max(delay,45)
                    await ws.close()
            if not retry:
                return
            attempt += 1
            await asyncio.sleep(delay)


async def display(pool, record, kind):
    bar = None
    while True:
        async with aclosing(pool.listen(record)) as events:
            async for msg in events:
                if msg["type"] == "status":
                    if bar and bar["close_time"] <= pool.clock():
                        yield dict(type="bar", row=bar, closed=True)
                    bar = None
                    if msg["state"] == "connected":
                        yield {"type":"subscribed"}
                    else:
                        yield {"type":"gap"}
                    if msg["state"] == "contract_changed" and record["symbol"] == record["underlyingSymbol"]:
                        break
                    continue
                at = int(msg["exchangeTime"])
                if kind == "trades":
                    yield dict(type="trades",rows=[dict(time=str(at),price=msg["price"],
                               amount=msg["size"],side=msg["aggressorSide"],id=None)])
                    continue
                t = at // MINUTE * MINUTE
                p, v = float(msg["price"]), int(msg["size"])
                if bar and t < bar["time"]:
                    continue
                if bar and bar["time"] != t:
                    yield dict(type="bar", row=bar, closed=True)
                    bar = None
                if not bar:
                    bar = dict(time=t,close_time=t+MINUTE,open=p,high=p,low=p,close=p,volume=0)
                bar.update(high=max(bar["high"],p),low=min(bar["low"],p),close=p,volume=bar["volume"]+v)
                yield dict(type="bar",row=bar.copy(),closed=False)
            else:
                return
