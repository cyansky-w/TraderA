"""P06 offline reconciliation. No daily account, secrets or provider traffic."""
import argparse
import asyncio
import json
import tempfile
from decimal import Decimal
from pathlib import Path
from unittest.mock import AsyncMock

from vocabulary.instruments import MarketInstrument, ohlcv_series
from modules.market.backend import bars
from modules.market.backend.app import Market
from modules.market.backend.live import Upstream
from modules.market.backend.sources.base import Target
from modules.market.backend.store import SeriesStore, Spans
from modules.trading.backend.sessions import Sessions
from modules.trading.backend.models import Terms
from tests.unit.market.tickstream.fakes import symbols, Wire
from tests.unit.market.tickstream.test_history import trade, T, M


def ledger(s):
    a = s.store.load("live_sim")
    b = a.books["m"]
    return dict(revision=a.revision, balance=str(s.store.replay_verify(a.sessionId)), qty=b.netQty,
                watermark=[b.generation,b.sequence], fills=len(s.store.fills(a.sessionId)),
                orders=[[o.orderId,o.status,o.remainingQty] for o in b.orders])


def setup_account(path):
    s = Sessions(path)
    sid = s.open("live_sim").sessionId
    s.ensure(sid,Terms("MNQH2027",Decimal(".25"),Decimal(2),Decimal(".6"),"m","MNQ",sourceId="tickstream"))
    s.status(sid,"m","active",4,7)
    s.command(sid,"offline","submit",dict(contractInstrumentId="m",side="buy",qty="2",kind="market"),
              at=T,watermark=(4,7))
    s.tick(sid,dict(contractInstrumentId="m",contractId="MNQH2027",generation=4,
           sequence=8,receivedAt=str(T+10),price="100",size="1",aggressorSide="buy"))
    return s


async def scenario(name, root, report):
    m = Market(None,root)
    s = setup_account(root/"trial.sqlite")
    try:
        await m.start(load_catalogs=False)
        src = m.registry.entry("tickstream").source
        m.instruments.start_loading = lambda **kwargs: None
        src.rest = AsyncMock(return_value=symbols())
        src.clock = lambda: T+72*60*M
        wire = Wire()
        src.connect = wire.connect
        await src.panel_configure("save",{"apiKey":"synthetic-only"})
        await m.instruments.load(src.id,"xcme","contracts")
        rec = await m.public.record("xcme:MNQ")
        plan = m.data.plan(rec,ohlcv_series(MarketInstrument.from_wire(rec),"1m"),T)
        assert plan.source_id=="tickstream"
        report["ledgerBefore"] = ledger(s)
        async def page(start,end,ticks,**options):
            src.rest = AsyncMock(return_value=dict(ticks=ticks,**options))
            return await src.history(src.id,Target(rec,[]),"bars","1m","last",start,end)
        def coverage(end):
            ptr = SeriesStore(root).pointer(plan.key)
            return dict(spans=ptr["spans"],waiting=[[a,b,retry,p["message"]] for a,b,retry,p in ptr["unavailable"]],
                        missing=Spans.missing(ptr["spans"],T,end))
        if name=="retry":
            end = T+3*M
            report.update(request=[T,end],retries=[])
            gap = T+M,T+2*M
            base = src.clock()
            for seconds in (0,6,22):
                src.clock = lambda: base+seconds*10**9
                a,b=(T,end) if not seconds else gap
                p = await page(a,b,[] if seconds else [trade(T),trade(T+2*M)])
                await m.data.commit(plan,p,a,b)
                fresh = coverage(end)
                report["retries"].append(dict(seconds=seconds,requested=[a,b],reopened=fresh))
                assert fresh["missing"]==[gap] and len(fresh["waiting"])==1
                retry = p.unavailable[0][2]
                assert not m.data.missing(plan,T,end,now=retry-1)
                assert m.data.missing(plan,T,end,now=retry)==[gap]
            old = p
            p = await page(*gap,[trade(T+M)])
            for _ in range(2):
                await m.data.commit(plan,p,*gap)
            await m.data.commit(plan,old,*gap)
            report["repaired"] = coverage(end)
            assert not report["repaired"]["waiting"] and not report["repaired"]["missing"]
            assert m.store.read(plan.key,T,end)["volume"].tolist()==[1,1,1]
        elif name=="fragmented":
            # 18 hours of a single CME session, starting at its opening.
            start = T-16*60*M
            end = start+1080*M
            p = await page(start,end,[trade(t) for t in range(start,end,2*M)])
            await m.data.commit(plan,p,start,end)
            ptr = SeriesStore(root).pointer(plan.key)
            gaps = [(i,i+M) for i in range(start+M,end,2*M)]
            report.update(request=[start,end],gaps=len(ptr["unavailable"]),have=len(ptr["spans"]))
            assert Spans.missing(ptr["spans"],start,end)==gaps
            assert m.data.missing(plan,start,end,now=src.clock()+M)==gaps
        elif name=="correction":
            end = T+30*M
            report.update(request=[T,end],periods={})
            up = Upstream(m.sessions,plan.key,src.id,rec,plan,"production")
            up.unwritten = (await page(T,end,[trade(t) for t in range(T,end,M)])).columns
            await up.flush()
            initial = m.store.read(plan.key,T,end)
            src.rest = AsyncMock(return_value=dict(ticks=[]))
            await up.settle()
            report["failedCorrection"] = coverage(end)
            assert len(up.provisional["time"])==30 and report["failedCorrection"]["missing"]==[(T,end)]
            src.rest = AsyncMock(return_value=dict(ticks=[trade(t,101,2) for t in range(T,end,M)]))
            await m.data.fill(plan,T,end,retry_unavailable=True)
            await up.settle()
            final = m.store.read(plan.key,T,end)
            report["corrected"] = coverage(end)
            assert not len(up.provisional["time"]) and not report["corrected"]["missing"]
            for n in (1,5,30):
                tf = str(n)+"m"
                a,b = [bars.aggregate(data,"1m",tf,"CME") for data in (initial,final)]
                diff = {k:int((a[k]!=b[k]).sum()) for k in ("open","high","low","close","volume")}
                report["periods"][tf]=dict(differences=diff,beforeVolume=int(sum(a["volume"])),
                                               afterVolume=int(sum(b["volume"])),count=len(b["time"]))
                assert b["time"].tolist()==list(range(T,end,n*M))
                assert all(v==30//n for v in diff.values()) and all(b["volume"]==2*n)
                assert all((b[k]==101).all() for k in ("open","high","low","close"))
        elif name=="boundary":
            src.clock = lambda: T+7*1440*M+M//2
            p = await page(T,T+M,[trade(T),trade(T+M//2)])
            report.update(request=[T,T+M],paths=[a.args[0] for a in src.rest.call_args_list])
            assert report["paths"]==["history/ticks","ticks"] and p.columns["volume"].tolist()==[2]
            for reason,opts in (("second_limit",dict(truncated=True)),("history_clamped",dict(history_clamped=True))):
                p = await page(T+M,T+2*M,[trade(T+M)] if reason=="second_limit" else [],**opts)
                assert p.unavailable[0][3]["message"]=="Tick-Stream "+reason
                report[reason]=list(p.unavailable[0][:3])
        elif name=="shared":
            src.clock = lambda: T
            src.rest = AsyncMock(return_value=symbols())
            await src.refresh(force=True)
            pool = src.shared()
            streams = [pool.listen(src.contracts.records[r]) for r in ("MNQ","MNQ","MNQ","MNQH2027","MES")]
            for feed in streams:
                assert (await anext(feed))["state"]=="connected"
            ws = wire.sockets[0]
            report.update(connections=len(wire.sockets),refs={f.root:len(f.listeners) for f in pool.feeds.values()},
                          subscriptions={r:ws.counts["subscribe",r] for r in ("MNQ","MES")})
            assert report["connections"]==1 and report["refs"]=={"MNQ":4,"MES":1}
            assert list(report["subscriptions"].values())==[1,1]
            ws.tick("MNQ",T)
            assert (await anext(streams[0]))["sequence"]==1
            ws.frames.put_nowait({"type":"error","error":{"code":"plan_required"}})
            assert (await anext(streams[0]))["reason"]=="permission_revoked"
            assert (await anext(streams[1]))["reason"]=="permission_revoked"
            for feed in streams:
                await feed.aclose()
            assert ws.closed and not pool.feeds
            report["closed"]=True
        else:
            raise ValueError(name)
        if name!="shared":
            assert not wire.sockets
        report["ledgerAfter"]=ledger(s)
        assert report["ledgerBefore"]==report["ledgerAfter"]
    finally:
        s.close()
        await m.close()


async def run():
    names = ("retry","fragmented","correction","boundary","shared")
    cases=[]
    for name in names:
        row=dict(name=name,passed=False)
        cases.append(row)
        try:
            with tempfile.TemporaryDirectory(prefix="p06-check-") as tmp:
                async with asyncio.timeout(45):
                    await scenario(name,Path(tmp),row)
            row["passed"]=True
        except Exception as exc:
            import traceback
            row["error"]=type(exc).__name__+" at "+str(traceback.extract_tb(exc.__traceback__)[-1].lineno)
        print(name,row["passed"],row.get("error",""))
    return dict(passed=len(cases)==len(names) and all(c["passed"] for c in cases),cases=cases)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--offline",action="store_true",required=True)
    parser.add_argument("--coverage-report",type=Path,required=True)
    args=parser.parse_args()
    if not __debug__:
        parser.error("Assertions required")
    result=asyncio.run(run())
    args.coverage_report.write_text(json.dumps(result,indent=2),encoding="utf-8")
    raise SystemExit(0 if result["passed"] else 1)
