import asyncio
from modules.trading.backend.subscriptions import Service
from types import SimpleNamespace


def test_replaced_stream_and_activity(tmp_path):
    async def run():
        titles = []
        def activity(ws,title,**kwargs):
            titles.append(title)
            return SimpleNamespace(finish=lambda:titles.remove(title))
        service = Service(SimpleNamespace(activity=activity),tmp_path)
        service.update_activity({"a"},1,2)
        service.update_activity({"a"},2,2)
        assert len(titles)==1 and "2 笔" in titles[0]
        service.update_activity({"a","b"},2,2)
        assert not titles
        service.sessions.close()
        service.worker.shutdown()
    asyncio.run(run())


def test_consumer_overload_during_blocked_write(tmp_path):
    from modules.trading.backend.ingress import Ingress
    from modules.trading.backend.models import Terms
    from decimal import Decimal as D
    from threading import Event

    async def run():
        s = Service(SimpleNamespace(), tmp_path)
        sid = s.sessions.open("demo",clock="10").sessionId
        s.current = s.sessions.ensure(sid,Terms("MNQ",D(".25"),D(2),D(".6"),"m"))
        ingress=Ingress(capacity=1)
        ingress.connect(1,0)
        wake=asyncio.Event()
        locked,release=Event(),Event()
        def slow_writer():
            locked.set()
            release.wait(5)
        task=asyncio.create_task(s.db(slow_writer))
        await asyncio.to_thread(locked.wait,3)
        assert locked.is_set()
        reader=asyncio.create_task(s.consume("m",ingress,wake))
        assert ingress.offer(1,1,11,11,{"discard":True})
        assert not ingress.offer(1,2,12,12,{"discard":True})
        wake.set()
        release.set()
        await task
        for _ in range(100):
            if s.current.books["m"].status=="overflow":
                break
            await asyncio.sleep(.01)
        assert s.current.books["m"].status=="overflow"
        assert not s.store.fills(sid) and ingress.depth==0
        ingress.connect(2,0)
        s.current=await s.db(s.sessions.status,sid,"m","connected",2,0)
        async def calendar(at):
            return "day"
        s.day_for=calendar
        row=dict(contractInstrumentId="m",contractId="MNQ",receivedAt="13",exchangeTime="13",price="100",
                 size="2",aggressorSide="buy",generation=2,sequence=1)
        assert ingress.offer(2,1,13,13,row)
        assert not ingress.offer(2,1,13,13,row)
        wake.set()
        for _ in range(100):
            if s.current.books["m"].status=="active":
                break
            await asyncio.sleep(.01)
        assert s.current.books["m"].mark==100
        reader.cancel()
        await asyncio.gather(reader,return_exceptions=True)
        s.sessions.close()
        s.worker.shutdown()
    asyncio.run(run())


def test_late_cleanup_does_not_remove_replacement(tmp_path):
    async def run():
        s=Service(SimpleNamespace(),tmp_path)
        s.current=s.live=s.sessions.open("live_sim")
        s.binding["w"]="live_sim"
        s.charts["w"]=asyncio.create_task(asyncio.sleep(100))
        p=SimpleNamespace(sessionId="live_sim",panelId="a",mountId="1",mode="active")
        old=s.events("w","old",p)
        new=s.events("w","new",p)
        assert (await anext(old))["panels"]==1
        assert (await anext(new))["panels"]==1
        await old.aclose()
        assert len(s.refs)==1 and not s.current.paused
        await new.aclose()
        assert not s.refs and s.current.paused
        s.sessions.close()
        s.worker.shutdown()
    asyncio.run(run())


def test_stale_selection_rejected_before_stream_catches_up(tmp_path):
    import pytest
    from modules.trading.backend.models import Terms
    from decimal import Decimal as D
    async def run():
        async def call(name, *args, **kwargs):
            assert name=="chart.selection_current"
            return {"revision": 2,"instrumentId":"NQ"}
        s=Service(SimpleNamespace(call=call),tmp_path)
        sid=s.sessions.open("demo",clock="10").sessionId
        s.current=s.sessions.ensure(sid,Terms("MNQ",D(".25"),D(2),D(".6"),"m"))
        s.selected["A"]={"revision":1,"instrumentId":"MNQ"}
        s.targets["A"]="m"
        s.binding["A"]=sid
        s.refs[("A","panel","mount")]=("token",asyncio.Queue(1),True)
        s.streams["m"]=(None,None,SimpleNamespace(status="active"),None)
        before=s.store.load(sid)
        with pytest.raises(ValueError,match="图表选择"):
            await s.command("A","submit",dict(sessionId=sid,requestId="1",instrumentId="MNQ",
                selectionRevision=1,contractInstrumentId="m",side="buy",qty="1",kind="market"))
        assert before==s.store.load(sid)
        s.sessions.close()
        s.worker.shutdown()
    asyncio.run(run())
