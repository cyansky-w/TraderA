import asyncio
from unittest.mock import AsyncMock

from vocabulary.instruments import MarketInstrument, ohlcv_series

from modules.market.backend.app import Market
from modules.market.backend.sources.base import Target
from modules.market.backend.store import SeriesStore, Spans

from .fakes import symbols
from .test_history import T, M, trade


def test_restart_retry(tmp_path):
    async def run():
        m = Market(None, tmp_path)
        try:
            await m.start(load_catalogs=False)
            src = m.registry.entry("tickstream").source
            src.clock = lambda: T+10*M
            m.instruments.start_loading = lambda: None
            src.rest = AsyncMock(return_value=symbols())
            await src.panel_configure("save", {"apiKey":"test-only"})
            await m.instruments.load(src.id, "xcme", "contracts")
            rec = await m.public.record("xcme:MNQ")
            series = ohlcv_series(MarketInstrument.from_wire(rec),"1m")
            plan = m.data.plan(rec, series, T)
            assert plan.source_id == "tickstream"
            src.rest = AsyncMock(return_value=dict(ticks=[trade(T),trade(T+2*M)],truncated=False))
            page = await src.history(src.id,Target(rec,[]),"bars","1m","last",T,T+3*M)
            gap = (T+M,T+2*M)
            retry = T+12*M
            page.unavailable = [(*gap,retry,{"reason":"recording_gap"})]
            await m.data.commit(plan,page,T,T+3*M)
            pointer = SeriesStore(tmp_path).pointer(plan.key)
            assert Spans.missing(pointer["spans"], T,T+3*M) == [gap]
            assert not m.data.missing(plan,T,T+3*M,now=retry-1)
            assert m.data.missing(plan,T,T+3*M,now=retry) == [gap]
            src.rest = AsyncMock(return_value=dict(ticks=[trade(T+M)],truncated=False))
            fixed = await src.history(src.id,Target(rec,[]),"bars","1m","last",*gap)
            for _ in range(2):
                await m.data.commit(plan,fixed,*gap)
            assert m.store.read(plan.key,T,T+3*M)["volume"].tolist() == [1,1,1]
            assert not SeriesStore(tmp_path).pointer(plan.key)["unavailable"]
        finally:
            await m.close()
    asyncio.run(run())


def test_boundary(tmp_path):
    import numpy as np
    import pytest
    from modules.market.backend.common import MarketError
    from modules.market.backend.sources.tickstream_contracts import Contracts
    from types import SimpleNamespace
    c = Contracts(SimpleNamespace(root=tmp_path))
    c.update(symbols(), T)
    record = c.records["MNQ"]
    cut = c.months["MNQH2027"]["since"]
    for size in (1,5,30):
        for offset in (-size*M,0,-1):
            starts = np.array([cut+offset])
            if offset == -1:
                with pytest.raises(MarketError):
                    c.check_periods(record, starts, starts+size*M)
            else:
                c.check_periods(record, starts, starts+size*M)
