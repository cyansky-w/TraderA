"""Panel leases, versioned selections, shared contract subscriptions and demo controls."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace, asdict
from functools import partial
import json
import logging
import sqlite3
from uuid import uuid4

from talyx_sdk import ContractError
from .ledger import encode
from .sessions import Sessions
from .matching import check
from .ingress import Ingress
from .demo import Demo, iso, nanos, get_terms

log = logging.getLogger(__name__)


def summary(a):
    return dict(sessionId=a.sessionId, mode=a.mode, revision=a.revision, clock=a.clock,
                balance=str(a.balance), equity=str(a.equity), dailyPnl=str(a.equity-a.dayStart),
                realizedPnl=str(sum(b.realizedPnl for b in a.books.values())),
                unrealizedPnl=str(a.equity-a.balance), fees=str(sum(b.fees for b in a.books.values())),
                paused=a.paused)


def describe(a, fills):
    books = []
    for key,b in a.books.items():
        orders = [dict(asdict(o), received=str(o.received)) for o in b.orders]
        books.append(dict(asdict(b), positionId=key, unrealizedPnl=b.unrealizedPnl,
                          received=str(b.received), orders=orders))
    fills = [dict(f, time=str(f["time"])) for f in fills]
    return json.loads(encode(dict(summary(a),books=books,fills=fills)))


class Service:
    def __init__(self, ctx, path):
        self.ctx = ctx
        path.mkdir(exist_ok=True,parents=True)
        self.sessions = Sessions(path/"simulation.sqlite3")
        self.store = self.sessions.store
        self.demo = Demo(path)
        self.worker = ThreadPoolExecutor(1)
        self.lock = asyncio.Lock()
        self.drive = asyncio.Lock()
        self.refs = {}
        self.charts = {}
        self.selected = {}
        self.targets = {}
        self.errors = {}
        self.streams = {}
        self.alert = None
        self.binding = {}
        self.fault = ""
        self.acknowledged = {}
        self.current = None
        self.awaiting = {}
        self.calendar = {}
        self.tasks = set()

    def spawn(self, coro):
        task = asyncio.create_task(coro)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        return task

    async def db(self, fn, *args, **kwargs):
        return await asyncio.get_running_loop().run_in_executor(self.worker,partial(fn,*args,**kwargs))

    async def start(self):
        self.live = await self.db(self.sessions.open,"live_sim")
        self.current = self.live
        if self.demo.cases and await self.ctx.call("market.fixture_trades_ready", {}):
            latest = await self.db(self.latest_demo)
            if latest:
                self.current = await self.db(self.store.save,replace(latest,paused=True))
            else:
                await self.reset("single_step_market")
        self.spawn(self.workspaces())

    def latest_demo(self):
        for sid, in self.store.db.execute("SELECT sid FROM accounts ORDER BY rowid DESC"):
            a = self.store.load(sid)
            if a.mode=="demo" and a.owner=="" and a.scenario in self.demo.cases:
                return a

    async def reset(self,name):
        seed = self.demo.seed(name)
        terms = await get_terms(self.ctx,"xcme:"+seed["contractId"],nanos(seed["startAt"]))
        check(terms.sourceId == "futures_fixture", "需要隔离样例")
        for key in list(self.streams):
            self.stop_stream(key)
        self.current = await self.db(self.demo.begin,self.sessions,name,terms,uuid4().hex)
        self.targets.clear()
        self.acknowledged.clear()
        self.fault = ""
        for ws in self.windows():
            self.binding[ws] = self.current.sessionId
            self.spawn(self.resolve(ws,self.selected.get(ws,{})))
        await self.reconcile()
        self.notify()

    def windows(self):
        return {k[0] for k,(_,_,active) in self.refs.items() if active}

    def update_activity(self, windows, orders, qty):
        desc = None
        if len(windows)==1 and (orders or qty):
            desc = (next(iter(windows)), f"模拟交易 · 挂单 {orders} 笔 · 持仓 {qty} 手 · 关闭后暂停撮合并保留账本")
        if desc == (self.alert[0] if self.alert else None):
            return
        old = self.alert
        self.alert = (desc,self.ctx.activity(*desc,call_id=None)) if desc else None
        if old:
            old[1].finish()

    def notify(self):
        a = self.current
        self.update_activity(self.windows(),sum(o.remainingQty>0 for b in a.books.values() for o in b.orders),
                             sum(abs(b.netQty) for b in a.books.values()))
        for _,q,_ in self.refs.values():
            if not q.full():
                q.put_nowait(True)

    async def workspaces(self):
        stream = await self.ctx.subscribe("platform.workspace.changes")
        async for event in stream:
            if event.get("kind") == "closed":
                async with self.lock:
                    ws = event["workspaceId"]
                    for key in list(self.refs):
                        if key[0]==ws:
                            self.refs.pop(key)
                    self.binding.pop(ws,None)
                    await self.reconcile()

    async def events(self, ws, token, params):
        check(ws and params.panelId and params.mountId, "无活动面板")
        key = ws,params.panelId,params.mountId
        q = asyncio.Queue(1)
        active = params.mode == "active"
        async with self.lock:
            check(self.binding.get(ws)==params.sessionId if active else params.sessionId in
                  (self.current.sessionId,self.live.sessionId), "请重新连接账户")
            self.refs[key] = (token,q,active)
            await self.reconcile()
            self.notify()
        try:
            while await q.get():
                async with self.lock:
                    if key not in self.refs or self.refs[key][0] != token:
                        return
                    a = self.current if active else await self.db(self.store.load,params.sessionId)
                    view = describe(a,await self.db(self.store.fills,a.sessionId))
                    view.update(selection=self.selected.get(ws),target=self.targets.get(ws),
                                termsRevision=self.selected.get(ws,{}).get("revision") if ws in self.targets else None,
                                reason=self.fault or self.errors.get(ws,""),windows=len(self.windows()),
                                panels=sum(v[2] for v in self.refs.values()), upstream=len(self.streams))
                    if active and a.scenario:
                        view["demo"] = dict(scenario=a.scenario,cases=list(self.demo.cases),cursor=a.cursor,
                                            next=self.demo.step(a),count=len(self.demo.cases[a.scenario]["steps"]))
                yield view
        finally:
            async with self.lock:
                if key in self.refs and self.refs[key][0] == token:
                    del self.refs[key]
                    await self.reconcile()
                    self.notify()

    async def follow(self, ws):
        try:
            feed = await self.ctx.subscribe("chart.selection",{},workspace=ws)
            try:
                async for value in feed:
                    self.selected[ws] = value
                    self.targets.pop(ws,None)
                    self.errors[ws] = "正在更新合约"
                    self.notify()
                    self.spawn(self.resolve(ws,value))
            finally:
                await feed.close()
        except ContractError:
            self.errors[ws] = "图表模块不可用"
            self.notify()

    async def resolve(self,ws,value):
        sid = self.current.sessionId
        try:
            check(self.current.mode=="demo","暂无实时逐笔数据源")
            check(value.get("instrumentId"),"请选择期货图表")
            await self.ctx.call("market.instruments.get",{"symbols":[value["instrumentId"]]},workspace=ws)
            terms = await get_terms(self.ctx,value["instrumentId"],self.current.clock,ws)
            check(terms.sourceId == "futures_fixture" and self.current.mode=="demo","无适用的行情源")
            async with self.lock:
                if self.selected.get(ws)!=value or sid!=self.current.sessionId or ws not in self.windows():
                    return
                self.current = await self.db(self.sessions.ensure,sid,terms)
                self.targets[ws] = terms.contractInstrumentId
                self.errors.pop(ws,None)
                await self.reconcile()
                self.notify()
        except (ContractError,ValueError) as err:
            if self.selected.get(ws)==value and sid==self.current.sessionId:
                self.errors[ws] = str(err)
                self.notify()

    def stop_stream(self,key):
        reader,writer,_,_ = self.streams.pop(key)
        reader.cancel()
        writer.cancel()

    async def reconcile(self):
        windows = self.windows()
        for ws in set(self.charts)-windows:
            self.charts.pop(ws).cancel()
            self.selected.pop(ws,None)
            self.targets.pop(ws,None)
        for ws in windows-set(self.charts):
            self.charts[ws] = self.spawn(self.follow(ws))
        a = self.current
        needed = set(self.targets.values())
        for key,b in a.books.items():
            if b.netQty or any(o.remainingQty for o in b.orders) or b.terms.continuousSymbol=="MNQ" and a.scenario:
                needed.add(key)
            if b.status=="isolated":
                needed.discard(key)
        if not windows:
            needed.clear()
            if not a.paused:
                self.current = await self.db(self.store.save,replace(a,paused=True))
        for key in set(self.streams)-needed:
            self.stop_stream(key)
        for key in needed-set(self.streams):
            self.current = await self.db(self.sessions.status,a.sessionId,key,"waiting")
            ingress = Ingress()
            wake = asyncio.Event()
            self.streams[key] = (self.spawn(self.read(key,ingress,wake)),
                                 self.spawn(self.consume(key,ingress,wake)),ingress,wake)
        self.notify()

    async def read(self,key,ingress,wake):
        try:
            feed = await self.ctx.subscribe("market.live_trades",{"instrumentId":key})
            try:
                async for row in feed:
                    if row["type"]=="status":
                        state = row["state"]
                        if state=="connected":
                            ingress.connect(row["generation"],row["sequence"])
                        else:
                            ingress.reject(state)
                        async with self.lock:
                            if key not in self.streams or self.streams[key][2] is not ingress:
                                return
                            self.current = await self.db(self.sessions.status,self.current.sessionId,key,state,
                                                         row["generation"],row["sequence"])
                            self.confirm(key,row["generation"],row["sequence"],state)
                            self.notify()
                    elif row["sourceKind"]=="fixture" and self.current.mode=="demo":
                        if ingress.offer(row["generation"], row["sequence"],int(row["receivedAt"]),
                                         max(int(self.current.clock),int(row["receivedAt"])),row):
                            wake.set()
                        elif ingress.status in ("gap","overflow","stale"):
                            wake.set()
                            self.spawn(self.reconnect(key,ingress))
            finally:
                await feed.close()
        except ContractError as err:
            log.warning("Market subscription ended: %s",err)
        async with self.lock:
            if key in self.streams and self.streams[key][2] is ingress:
                ingress.reject("disconnected")
                self.current = await self.db(self.sessions.status,self.current.sessionId,key,"disconnected")
                self.notify()
                self.spawn(self.reconnect(key,ingress))

    async def reconnect(self,key,ingress):
        await asyncio.sleep(.5)
        async with self.lock:
            if key in self.streams and self.streams[key][2] is ingress:
                self.stop_stream(key)
                await self.reconcile()

    def confirm(self,key,gen,seq,state):
        waiter = self.awaiting.get(key)
        if waiter:
            waiter[0].add((gen,seq,state))
            waiter[1].set()

    async def consume(self,key,ingress,wake):
        while True:
            await wake.wait()
            wake.clear()
            async with self.lock:
                while ingress.depth:
                    row = ingress.take(int(self.current.clock))
                    if not row:
                        break
                    try:
                        day = await self.day_for(row["exchangeTime"])
                        self.current = await self.db(self.sessions.tick,self.current.sessionId,row,day)
                        if self.current.paused:
                            self.current = await self.db(self.store.save,replace(self.current,paused=False))
                        self.confirm(key,row["generation"],row["sequence"],"trade")
                        self.notify()
                    except (sqlite3.Error,ValueError,ContractError) as err:
                        self.fault = f"写入失败，暂停撮合 · {err}"
                        ingress.reject("gap")
                        self.notify()
                if ingress.status in ("gap","overflow","stale"):
                    self.current = await self.db(self.sessions.status,self.current.sessionId,key,ingress.status)
                    self.notify()

    async def day_for(self,at):
        date = iso(at)[:10]
        if date not in self.calendar:
            self.calendar[date] = (await self.ctx.call("market.calendar.sessions", dict(calendarId="CME",
                startDate=date,endDate=iso(int(at)+3*86400*10**9)[:10])))["sessions"]
        for day in self.calendar[date]:
            if nanos(day["open"]) <= int(at) < nanos(day["close"]):
                return day["date"]
        raise ValueError("当前为非交易时段")

    async def command(self,ws,method,data):
        async with self.lock:
            sid, rid = data.pop("sessionId"), data.pop("requestId")
            a = await self.db(self.store.load,sid)
            replay = a.mode == "replay" and a.owner == ws
            check(replay or (self.binding.get(ws)==sid==self.current.sessionId and ws in self.windows()),"不可写入该账户")
            old = await self.db(self.store.receipt,sid,rid,dict(method=method,data=data))
            if old:
                return old
            key = data["contractInstrumentId"]
            check(key in a.books, "合约不存在")
            if method=="submit" and not data.get("reduceOnly") and not replay:
                check(key in self.streams and self.streams[key][2].status=="active","等待有效行情")
                current = await self.ctx.call("chart.selection_current",{},workspace=ws)
                check(current==self.selected.get(ws) and all(current.get(k)==data.get(k)
                    for k in ("panelId","mountId","chartId","instrumentId")) and current["revision"]==data.get("selectionRevision")
                    and key==self.targets.get(ws),"图表选择已变化，请重新确认")
                terms = await get_terms(self.ctx,current["instrumentId"],a.clock,ws)
                check(terms==a.books[key].terms and not self.fault,"条款或行情已变化")
                await self.day_for(a.clock)
                check(current==self.selected.get(ws) and self.streams[key][2].status=="active","行情或选图已变化")
            result = await self.db(self.sessions.command,sid,rid,method,data)
            if not replay:
                self.current = await self.db(self.store.load,sid)
                await self.reconcile()
            return result

    async def control(self, ws, body):
        async with self.drive:
            a = self.current
            check(a.mode=="demo" and ws in self.windows() and a.sessionId==self.binding.get(ws)==body.sessionId,
                  "仅供当前演示账户使用")
            if body.command=="status":
                return self.status()
            if body.command=="reset":
                async with self.lock:
                    await self.reset(body.scenario)
                return dict(sessionId=self.current.sessionId)
            if body.command=="retry":
                return await self.db(self.sessions.retry_submit,a.sessionId)
            if body.stepId in self.acknowledged:
                return self.acknowledged[body.stepId]
            check(body.stepId==f"{a.sessionId}:{a.cursor}","步骤已更新")
            step = self.demo.step(a)
            if step.get("wait"):
                orders = [o for b in a.books.values() for o in b.orders]
                new = [o for o in orders if o.received>=int(a.clock)]
                hint = step["wait"]
                if "撤" in hint:
                    ok = any(o.cancelledQty and o.filledQty for o in orders)
                elif "平仓" in hint:
                    ok = any(o.reduceOnly and o.qty == 1 for o in new)
                elif "限价" in hint:
                    qty, count = (2,2) if "先后" in hint else (3,1)
                    ok = sum(o.side=="buy" and o.remainingQty==qty and o.limitPrice==21000 for o in new)>=count
                else:
                    ok = any(o.kind=="market" and o.side=="buy" and o.remainingQty==1 for o in new)
                check(ok,"请先完成提示操作")
            elif step.get("retry"):
                await self.db(self.sessions.retry_submit,a.sessionId)
            elif step:
                await self.advance(a,step,body.stepId)
            else:
                raise ValueError("场景已完成")
            async with self.lock:
                self.current = await self.db(self.store.save,replace(self.current,cursor=a.cursor+1))
                self.notify()
            self.acknowledged[body.stepId] = self.status()
            return self.acknowledged[body.stepId]

    def status(self):
        a = self.current
        return dict(cursor=a.cursor, revision=a.revision, clock=a.clock, upstream=len(self.streams),
                    panels=sum(v[2] for v in self.refs.values()), windows=len(self.windows()),
                    watermarks={b.terms.contractId:b.sequence for b in a.books.values()},
                    feeds={a.books[k].terms.contractId:q.metrics(int(a.clock))
                           for k,(_,_,q,_) in self.streams.items()})

    async def advance(self,a,step,stepid):
        key = next((k for k,b in a.books.items() if b.terms.continuousSymbol=="MNQ" and b.status!="isolated"),None)
        check(key in self.streams and a.books[key].status!="waiting","正在连接，请稍后重试")
        b = a.books[key]
        at = int(a.clock)+int(step.get("seconds",1))*10**9
        if "at" in step:
            at = nanos(step["at"])
        if step.get("tradeId") in ("mnq-1","mnq-2","mnq-3"):
            at = nanos("2025-12-22T14:30:00Z")+{"mnq-1":1,"mnq-2":59,"mnq-3":60}[step["tradeId"]]*10**9
        command = "status" if "state" in step else "clock" if "seconds" in step else "step"
        payload = {k:v for k,v in step.items() if k not in ("seconds","at")}
        payload.update(command=command,contractId=b.terms.contractId,stepId=stepid,at=str(at),generation=b.generation)
        seen, event = self.awaiting[key] = (set(),asyncio.Event())
        try:
            result = await self.ctx.call("market.fixture_trades_control",payload)
            expected = (result["generation"],result["sequence"],"trade" if command=="step" else result["state"])
            async with asyncio.timeout(6):
                while expected not in seen:
                    await event.wait()
                    event.clear()
            if command!="step":
                async with self.lock:
                    self.current = await self.db(self.store.save,replace(self.current,clock=str(at)))
                    if step.get("nextContractId"):
                        terms = await get_terms(self.ctx,"xcme:MNQ",at)
                        self.current = await self.db(self.sessions.ensure,a.sessionId,terms)
                        await self.reconcile()
                        for window in self.windows():
                            self.spawn(self.resolve(window,self.selected.get(window,{})))
        finally:
            self.awaiting.pop(key,None)
