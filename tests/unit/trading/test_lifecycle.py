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
