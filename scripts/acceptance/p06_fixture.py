"""Offline adapter installed only in temporary test copies of Market and Trading."""
import asyncio
import json
import shutil
import time
from pathlib import Path

from tests.unit.market.tickstream.fakes import ROOTS, Socket, symbols

REPO = Path(__file__).resolve().parents[2]


def install(base, *, load=False, chart=False, manual=False, rollover=False):
    base = Path(base).resolve()
    root = base/"installed"
    root.mkdir(parents=True, exist_ok=False)
    for name in ("market","trading", *(("chart",) if chart else ())):
        shutil.copytree(REPO/"modules"/name,root/name,ignore=shutil.ignore_patterns("__pycache__"))
    def inject(module, anchor, code):
        path = root/module/"backend/entry.py"
        text = path.read_text(encoding="utf-8")
        assert text.count(anchor) == 1
        path.write_text(text.replace(anchor,anchor+"\n    "+code),encoding="utf-8")
    inject("market","    market.jobs.on_started = job_started",
           f"from scripts.acceptance.p06_fixture import setup_market\n    await setup_market(market, Path({str(base)!r}), {load}, {manual})")
    if load:
        inject("trading","    await service.start()",
               f"from scripts.acceptance.p06_fixture import setup_trading\n    setup_trading(service, Path({str(base)!r}))")
    elif rollover:
        (base/"offset").write_text(str(1797256800_000000000-time.time_ns()))
        inject("market","    market.jobs.on_started = job_started",
               f"from .common import set_clock\n    import time\n    offset = int(Path({str(base)!r},'offset').read_text())\n    set_clock(lambda: time.time_ns()+offset)")
        inject("trading","    await service.start()",
               f"import time\n    offset = int(Path({str(base)!r},'offset').read_text())\n    service.clock = lambda: time.time_ns()+offset")
    if manual:
        inject("market","    await market.start()",
               f"from scripts.acceptance.p06_ui import backfill_trial\n    from .live import Upstream\n    market.track_task(asyncio.create_task(backfill_trial(market, Path({str(base)!r}), Upstream)))")
        inject("trading","    await service.start()",
               f"from scripts.acceptance.p06_fixture import delay_consumer\n    delay_consumer(service, Path({str(base)!r}))")
    return root


def delay_consumer(service, base):
    original = service.consume
    async def consume(key,ingress,wake):
        import asyncio
        flag = base/"mode"
        if flag.exists() and flag.read_text().strip()=="overflow":
            await asyncio.sleep(4)
        await original(key,ingress,wake)
    service.consume = consume


def write(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data),encoding="utf-8")
    tmp.replace(path)


async def setup_market(market, base, load, manual):
    src = market.registry.entry("tickstream").source
    if manual and (base/"offset").exists():
        # Bound chart warmup for the synthetic rollover trial.
        original_describe = src.describe
        async def describe(source_id):
            result = await original_describe(source_id)
            for entry in result["rows"]:
                for period in entry["periods"]:
                    period["depth"] = "P7D"
            return result
        src.describe = describe
    if (base/"offset").exists():
        src.clock = lambda: time.time_ns()+json_offset
        json_offset = int((base/"offset").read_text())
    def start_loading(**kwargs):
        if manual and market.registry.enabled(src.id) and src.key_configured:
            market.instruments.load(src.id,"xcme","contracts")
    market.instruments.start_loading = start_loading
    async def offline(*args, **kwargs):
        from modules.market.backend.common import MarketError
        raise MarketError("source_unavailable", "模拟行情 · 仅 Tick-Stream")
    market.egress.request = offline
    for name in market.registry.entries:
        if name != "tickstream":
            market.registry.set_enabled(name,False)
    def mode():
        p = base/"mode"
        return p.read_text().strip() if p.exists() else "normal"
    async def rest(path,params=None,key=None):
        if key and key not in ("synthetic-only","synthetic-test"):
            from modules.market.backend.common import MarketError
            raise MarketError("source_unavailable","模拟行情 · API Key 无效",status=401)
        if path=="symbols":
            if manual and (base/"offset").exists():
                if mode()=="freeze":
                    from modules.market.backend.common import MarketError
                    raise MarketError("source_unavailable","模拟行情 · 月份刷新中断")
                if mode()=="roll":
                    return symbols("H7","2026-12-14T14:00:00Z")
                return symbols("Z6","2026-09-14T14:00:00Z")
            return symbols()
        a,b = params["start"],params["end"]
        import math
        ticks = [dict(ts=t*10**6,price=100+round(6*math.sin(t/900)+3*math.sin(t/103)+
                       4*math.cos(t/3600)+math.sin(t/37))*.25,size=1+t%7,side="buy")
                 for t in range(a,b+1,15)]
        return dict(ticks=ticks,truncated=False)
    async def connect():
        socket = Socket("free" if mode()=="delayed" else "realtime")
        async def send():
            last = 0
            started = False
            while not socket.closed:
                roots = sorted(r for r in ROOTS if socket.counts["subscribe",r]>socket.counts["unsubscribe",r])
                if not roots:
                    await asyncio.sleep(.01)
                    continue
                if load and not started and len(roots)==4 and (base/"go.json").exists():
                    started = True
                    config = json.loads((base/"go.json").read_text())
                    rate,count = config["rate"],config["count"]
                    # Aim just above the minimum so scheduler jitter on the
                    # final event never turns an underspeed run into a pass.
                    pace = rate * 1.005
                    start = time.perf_counter()
                    for i in range(count):
                        due = start+i/pace
                        if due>time.perf_counter():
                            await asyncio.sleep(due-time.perf_counter())
                        socket.tick(ROOTS[i%4],src.clock(),price=100,side="sell",size=2)
                        if i%16==0:
                            await asyncio.sleep(0)
                    write(base/"sent.json",dict(count=count,pace=pace,elapsed=time.perf_counter()-start,
                                                ended=time.time_ns()))
                if not started and time.monotonic()-last>.5:
                    last = time.monotonic()
                    if mode()=="paused":
                        socket.frames.put_nowait({"type":"ping"})
                    for r in roots:
                        if mode()=="overflow":
                            for _ in range(90):
                                socket.tick(r,src.clock(),price=101,side="buy")
                        elif mode()=="revoked":
                            socket.frames.put_nowait({"type":"error","error":{"code":"plan_required"}})
                        elif mode()!="paused" and not (mode()=="stale" and r=="MNQ"):
                            socket.tick(r,src.clock(),price=101,side="buy")
                await asyncio.sleep(.01 if load else .2)
        market.track_task(asyncio.create_task(send()))
        return socket
    src.rest,src.connect = rest,connect
    src.descriptor = dict(src.descriptor,name="Tick-Stream · 模拟行情")
    market.registry.entry(src.id).descriptor["name"] = src.descriptor["name"]
    if not manual:
        await market.secrets_set("source:tickstream:apiKey","synthetic-only")
        market.registry.set_enabled(src.id,True)
        await src.load_secrets(src.id)
        await market.registry.refresh(src.id)
        await market.instruments.load(src.id,"xcme","contracts")


def setup_trading(service, base):
    offset = int((base/"offset").read_text())
    service.clock = lambda: time.time_ns()+offset
    service.spawn(load_trading(service,base))


async def load_trading(s, base):
    try:
        await measure(s,base)
    except Exception as exc:
        write(base/"done.json",dict(passed=False,error=type(exc).__name__))


async def measure(s,base):
    from dataclasses import replace
    from decimal import Decimal
    from modules.trading.backend.market_time import get_terms
    from modules.trading.backend.models import Order
    while not (base/"start.json").exists():
        await asyncio.sleep(.05)
    cfg = json.loads((base/"start.json").read_text())
    ws = cfg["workspace"]
    keys, seen, delays, peaks, reasons = {}, {}, [], {}, []
    sid = "live_sim"
    for root in ROOTS:
        terms = await get_terms(s.ctx,"xcme:"+root,s.clock(),ws)
        key = terms.contractInstrumentId
        keys[key] = root
        seen[key] = []
        s.current = await s.db(s.sessions.ensure,sid,terms)
    books = {}
    for k,b in s.current.books.items():
        done = tuple(Order(k+str(i),"buy",1,"limit",Decimal("99"),0,False,1,k,
                           status="cancelled",cancelledQty=1) for i in range(cfg["prior"]//4))
        order = Order(k+"pending","buy",3,"limit",Decimal("100.25"),3,False,1,k)
        cancel = replace(order, orderId=k+"cancel",limitPrice=Decimal("98"))
        books[k]=replace(b,orders=done+(order,cancel))
    s.current = await s.db(s.store.save,replace(s.current,books=books))
    s.refs[ws,"load","load"] = ("load",asyncio.Queue(1),True)
    s.binding[ws]=sid
    s.charts[ws]=s.spawn(asyncio.sleep(300))
    s.targets.update({v:k for k,v in keys.items()})
    original = s.sessions.tick
    commit_end = []
    def measured(sid,row,day):
        account = original(sid,row,day)
        k = row["contractInstrumentId"]
        if int(row["size"])==2 and account.books[k].sequence==row["sequence"]:
            seen[k].append((row["generation"],row["sequence"]))
            delays.append((s.clock()-int(row["receivedAt"]))/1e6)
            commit_end.append(time.time_ns())
        return account
    s.sessions.tick = measured
    dropped = []
    old_stop = s.stop_stream
    def stop(k):
        q = s.streams[k][2]
        dropped.append((keys[k],q.status,q.dropped,q.peak))
        old_stop(k)
    s.stop_stream = stop
    original_consume = s.consume
    block = cfg["profile"]=="fault"
    if block:
        async def stalled(key,ingress,wake):
            nonlocal block
            if keys[key]=="MNQ" and block:
                block = False
                await asyncio.sleep(6)
            await original_consume(key,ingress,wake)
        s.consume = stalled
    await s.reconcile()
    async with asyncio.timeout(25):
        while not all(b.status=="active" or (cfg["profile"]=="fault" and keys[k]=="MNQ")
                      for k,b in s.current.books.items()):
            await asyncio.sleep(.02)
    if cfg["profile"]!="fault":
        await asyncio.sleep(1.5)
    write(base/"go.json",cfg)
    start = time.monotonic()
    cancel_ms = None
    cancellation = {}
    max_age = 0
    while True:
        await asyncio.sleep(.02)
        if cancel_ms is None and len(delays)>100:
            began = time.perf_counter()
            for k in keys:
                args = dict(contractInstrumentId=k,sessionId=sid,orderId=k+"cancel")
                await s.command(ws,"amend",dict(args,requestId=k+"amend",expectedVersion=1,remainingQty=1))
                sent_at = time.perf_counter()
                await s.command(ws,"cancel",dict(args,requestId=k+"cancel",expectedVersion=2))
                cancellation[keys[k]]=round((time.perf_counter()-sent_at)*1000,3)
            cancel_ms = (time.perf_counter()-began)*1000
        for k,(_,_,q,_) in list(s.streams.items()):
            peaks[keys[k]]=max(peaks.get(keys[k],0),q.peak)
            if q.queue:
                max_age=max(max_age,(s.clock()-q.queue[0][0])/1e6)
            if q.status in ("gap","stale","overflow","disconnected") and q.status not in reasons:
                reasons.append(q.status)
        if (base/"sent.json").exists() and len(delays)>=cfg["count"]:
            break
        if time.monotonic()-start > cfg["count"]/cfg["rate"]+4:
            break
    sent = json.loads((base/"sent.json").read_text())
    async with s.lock:
        account = await s.db(s.store.load,sid)
        fills = await s.db(s.store.fills,sid)
        total = await s.db(s.store.replay_verify,sid)
    normal = cfg["profile"]!="fault"
    n = cfg["count"]//4
    summary = {}
    for k,root in keys.items():
        seq = seen[k]
        summary[root] = dict(committed=len(seq),gaps=sum(b!=(a[0],a[1]+1) for a,b in zip(seq,seq[1:])),
                             duplicates=len(seq)-len(set(seq)),peak=peaks.get(root,0))
    passed = all(d["committed"]==n and not d["gaps"] and not d["duplicates"]
                 for root,d in summary.items() if normal or root!="MNQ")
    passed &= cancel_ms is not None and all(b.orders[-1].cancelledQty==1 and b.orders[-1].qty==1
                                          and b.orders[-1].version==3 for b in account.books.values())
    for book in account.books.values():
        expected = [(q,Decimal("100.25"),q*book.terms.feePerSide) for q in (2,1)]
        actual = [(f["qty"],Decimal(f["price"]),Decimal(f["fee"])) for f in fills
                  if f["contractId"]==book.terms.contractId]
        passed &= actual==expected and book.netQty==3 and book.average==Decimal("100.25")
    if normal:
        passed &= (not dropped and not reasons and total==Decimal("49981.40") and
                   all(b.netQty==3 for b in account.books.values()) and len(fills)==8 and
                   all([f["qty"] for f in fills if f["contractId"]==b.terms.contractId]==[2,1]
                       for b in account.books.values()))
    else:
        passed &= (len(dropped)==1 and dropped[0][:3]==("MNQ","overflow",257)
                   and 0 < summary["MNQ"]["committed"] < n and not summary["MNQ"]["duplicates"]
                   and not summary["MNQ"]["gaps"]
                   and len(fills)==8 and total==Decimal("49981.40"))
    delays.sort()
    def pct(q):
        return round(delays[int((len(delays)-1)*q)],3) if delays else None
    actual=sent["count"]/sent["elapsed"]
    write(base/"done.json",dict(passed=bool(passed and actual>=cfg["rate"] and not s.fault),
          senderPace=sent["pace"],sendSeconds=sent["elapsed"],
          actualRate=round(actual,2),sent=sent["count"],committed=len(delays),perSymbol=summary,
          amendCancelFourMs=cancel_ms,cancelMs=cancellation,dropped=dropped,uncommitted=sent["count"]-len(delays),
          pauses=reasons,fault=s.fault,balance=str(total),fills=len(fills),
          maxQueueAgeMs=round(max_age,3),latencyMs=dict(p50=pct(.5),p95=pct(.95),p99=pct(.99),maximum=pct(1)),
          drainMs=max(0,(commit_end[-1]-sent["ended"])/1e6) if commit_end else None))
