from modules.chart.backend.selection import SelectionStore

def test_other_panel_cannot_clear_selection():
    s = SelectionStore()
    assert s.current("w")["chartId"] is None
    s.select("w", "p1", "m1", 1, "c1", "i1", "NQ", "1m")
    s.select("w", "p2", "m2", 2, "c2", "i2", "MNQ", "5m")
    s.clear("w", "p1", "m1", 3)
    assert s.current("w")["instrumentId"] == "i2"
    assert s.current("other")["instrumentId"] is None

def test_initial_and_fallback_and_stale_mount():
    import asyncio
    async def scenario():
        s=SelectionStore()
        feed=s.follow("A")
        assert await anext(feed)==s.current("A")
        s.select("A","p","first",1,"a","MNQ","MNQ","1m")
        s.select("A","q","second",2,"b","NQ","NQ","5m")
        assert (await anext(feed))["instrumentId"]=="NQ"
        s.clear("A","q","second",3)
        assert (await anext(feed))["instrumentId"]=="MNQ"
        s.select("A","p","third",4,"c","NQ","NQ","30m")
        s.select("A","p","first",5,"a","MNQ","MNQ","1m")
        assert (await anext(feed))["chartId"]=="c"
        s.close("A")
        await feed.aclose()
        assert not s.current("A")["chartId"]
    asyncio.run(scenario())
