import asyncio
import json
import os
import shutil
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from talyx_sdk import ContractError

from modules.chart.backend.marketdata import Market as Chart
from modules.market.backend.sources.futures_fixture import FuturesFixtureSource
from modules.quant.backend.data_freeze import DataFreezeStore, FreezeService
from modules.quant.backend.signal_runs import prepare_signal, _load_freeze_panel
from modules.quant.quant_api import notebook
from tests.unit.test_quant_freeze_repair import LocalMarket
from tests.unit.market.test_futures_fixture import F
from vocabulary.instruments import MarketInstrument, ohlcv_series
from tests.fixtures.tradera.compare_p02 import compare


def test_detects_volume_and_missing_rows():
    first = ["1766413800000000000", "1766413860000000000", "21000", "21001", "21000", "21001", "6"]
    second = ["1766413860000000000", "1766413920000000000", "21002", "21002", "21002", "21002", "3"]
    expected = [first, second]
    compare(expected, expected, "notebook")
    for bad in ([first], [second, first], [first, first], [first, second[:-1] + ["4"]]):
        with pytest.raises(ValueError, match="signal"):
            compare(expected, bad, "signal")


class Transport(LocalMarket):
    async def call(self, name, args, **kwargs):
        return await super().call(name, args)


FIELDS = ["open", "high", "low", "close", "volume"]
START = "2025-12-14T23:00:00Z"
END = "2025-12-23T23:00:00Z"
NS = 1_000_000


def wire_rows(page):
    return [list(row) for row in zip(*(page["columns"][key] for key in ["time", "closeTime", *FIELDS]), strict=True)]


def frozen_rows(data, iid):
    bars = data.bars.loc[data.bars.instrumentId == iid]
    return [[str(int(row.openAt) * NS), str(int(row.closeAt) * NS), *(str(row[k]) for k in FIELDS)]
            for _, row in bars.iterrows()]


def signal_rows(panel, iid):
    assert len(panel.columns) == 4
    meta, = [x for x in panel.info["instruments"] if x["instrumentId"] == iid]
    col = panel.columns.index(meta.get("column", iid))
    rows = []
    for i in range(len(panel.dates)):
        values = [panel.fields["raw_" + key][i, col] for key in FIELDS]
        if all(pd.isna(v) for v in values):
            continue
        rows.append([str(int(panel.bar_opens[i, col]) * NS), str(int(panel.bar_closes[i, col]) * NS),
                     *map(str, values)])
    return rows


def test_reconcile(tmp_path, monkeypatch):
    async def scenario():
        root = tmp_path / "market"
        shutil.copytree(F, root / "futures_fixture")
        ctx = Transport(root)
        ctx.market.registry.add(FuturesFixtureSource(ctx.market))
        store = DataFreezeStore(tmp_path / "freeze")
        services = SimpleNamespace(freeze_store=store, freeze=FreezeService(ctx, store, None))
        loop = asyncio.get_running_loop()

        def dispatch(name, payload, timeout=None):
            assert name == "quant.freeze_research_bars"
            return asyncio.run_coroutine_threadsafe(services.freeze.freeze_bars(**payload), loop).result(60)

        monkeypatch.setattr(notebook, "_channel", lambda: dispatch)
        try:
            await ctx.market.start(load_catalogs=False)
            await ctx.market.instruments.load("futures_fixture", "xcme", "contracts")
            chart = Chart(ctx)
            inst, = await chart.records(["xcme:MNQ"])
            iid = inst["instrumentId"]
            lower, upper = [pd.Timestamp(t).value for t in (START, END)]
            evidence = dict(symbol="xcme:MNQ", instrumentId=iid, timezone="America/Chicago",
                            start=START, before=END, source="futures_fixture", periods={})
            for tf in ("1m", "5m"):
                series = ohlcv_series(MarketInstrument.from_wire(inst), tf).to_dict()
                page = await ctx.call("market.read_series", dict(instrumentId=iid, series=series,
                    start=str(lower), before=str(upper), limit=10000, fill="await"))
                market = wire_rows(page)
                sample = [r for r in market if 1766413800000000000 <= int(r[0]) < 1766414100000000000]
                compare([["1766413800000000000", "1766413860000000000", 21000, 21001, 21000, 21001, 6],
                         ["1766413860000000000", "1766413920000000000", 21002, 21002, 21002, 21002, 3]]
                        if tf == "1m" else [["1766413800000000000", "1766414100000000000",
                                            21000, 21002, 21000, 21002, 9]], sample, "sample")
                assert chart.default_series(inst, tf) == series
                span = await chart.span(inst, series, lower // NS, upper // NS)
                compare(market, wire_rows(span), "chart")
                split = 1766413860000
                parts = [await chart.span(inst, series, a, b) for a, b in
                         [(lower // NS, split), (split, upper // NS)]]
                compare(market, wire_rows(parts[0]) + wire_rows(parts[1]), "segmented")
                data = await asyncio.to_thread(notebook.data, ["xcme:MNQ"], tf,
                                               "2025-12-15", "2025-12-23", adjustment="raw")
                rows = frozen_rows(data, iid)
                compare(market, rows, "notebook")
                precise = await asyncio.to_thread(notebook.data, ["xcme:MNQ"], tf, START, END, adjustment="raw")
                compare(market, frozen_rows(precise, iid), "instant")
                run = {"settings": {"mode": "formula", "formula": "CSRank($close / Ref($close, 5) - 1)",
                       "data": {"symbols": ["xcme:MNQ", "xcme:MES", "xcme:NQ", "xcme:ES"], "timeframe": tf,
                                "start": "2025-12-15", "end": "2025-12-23", "adjustment": "raw"},
                       "run": {"groups": 2, "holding": 1, "delay": 1,
                               "filters": {"newListingDays": 0, "illiquidPercentile": 0, "halted": True}}}}
                fid = await prepare_signal(run, {}, services, None)
                assert fid != data.info["freezeId"]
                panel = _load_freeze_panel(services, fid, adjustment="raw")
                actual = signal_rows(panel, iid)
                compare(market, actual, "signal")
                evidence["periods"][tf] = dict(series=series, revision=page.get("revision"),
                    market=market, chart=wire_rows(span), notebook=rows, signal=actual,
                    chartRevision=span.get("revision"), sample=sample, gaps=page.get("gaps", []),
                    sessionDate=list(map(str, data.bars.sessionDate)), signalFreezeId=fid,
                    notebookFreezeId=data.info["freezeId"], fill=page["fill"], result="PASS")
            for tf, duration in (("30m", 1800), ("1d", 23 * 3600)):
                page = await chart.span(inst, chart.default_series(inst, tf), lower // NS, upper // NS)
                first = wire_rows(page)[0]
                assert int(first[0]) == lower and int(first[1]) == lower + duration * 10**9
            with pytest.raises(ContractError, match="verified calendar"):
                await services.freeze.freeze_bars(symbols=["xcme:MNQ"], start="2027-01-04", end="2027-01-06")
            out = Path(os.getenv("P02_EVIDENCE", tmp_path)) / "reconciliation.json"
            out.write_text(json.dumps(evidence, ensure_ascii=False), encoding="utf-8")
        finally:
            await ctx.market.close()
            store.close()

    asyncio.run(scenario())
