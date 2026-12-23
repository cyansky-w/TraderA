import asyncio
import json
from datetime import datetime
import pytest
from modules.market.backend.common import MarketError
from modules.market.backend import calendars, public_inputs
from vocabulary.instruments import MarketSeries
import shutil
from decimal import Decimal
from pathlib import Path
from modules.market.backend.app import Market
from modules.market.backend.models import DataReadOutput
from vocabulary.instruments import MarketInstrument, ohlcv_series

F = Path(__file__).resolve().parents[2] / "fixtures/tradera/futures_fixture"

def test_public_bars_and_roll(tmp_path):
    async def scenario():
        shutil.copytree(F, tmp_path / "futures_fixture")
        market = Market(None, tmp_path)
        try:
            await market.start(load_catalogs=False)
            await market.instruments.load("futures_fixture", "xcme", "contracts")
            rec = await market.public.record("xcme:MNQ")
            iid = rec["instrumentId"]
            for tf, volumes, prices in [("1m", [6, 3], [21001, 21002]), ("5m", [9], [21002])]:
                series = ohlcv_series(MarketInstrument.from_wire(rec), tf).to_dict()
                page = await market.public.series(dict(instrumentId=iid, series=series,
                    start="1766413800000000000", before="1766414100000000000", fill="await"))
                cols = DataReadOutput.model_validate(page).model_dump(mode="json")["columns"]
                assert list(map(Decimal, cols["volume"])) == volumes
                assert list(map(Decimal, cols["close"])) == prices
            for at, code in [("2025-12-14T22:59:59.999999999Z", "MNQZ2025"),
                             ("2025-12-14T23:00:00Z", "MNQH2026")]:
                page = await market.public.terms({"symbols": [iid], "futuresAt": at})
                assert page["items"][0]["futures"]["contractId"] == code
        finally:
            await market.close()
    asyncio.run(scenario())


def test_fixture_history_calendar_terms_and_storage(tmp_path):
    def ns(text):
        return str(int(datetime.fromisoformat(text).timestamp()) * 10**9)

    async def scenario():
        shutil.copytree(F, tmp_path / "futures_fixture")
        manifest = json.loads((F / "manifest.json").read_text())
        market = Market(None, tmp_path)
        try:
            await market.start(load_catalogs=False)
            inst = await market.public.record("xcme:MNQ")
            iid = inst["instrumentId"]
            symbols = set()
            query = dict(venue="xcme", marketType="future", limit=3)
            while True:
                page = await market.public.search(query)
                symbols.update(r["instrument"]["symbol"] for r in page["results"])
                if not page["nextCursor"]:
                    break
                query["cursor"] = page["nextCursor"]
            assert symbols == set(manifest["contracts"]) | set(manifest["products"])
            for root, product in manifest["products"].items():
                found = await market.public.search(dict(query="xcme:" + root))
                assert root in [r["instrument"]["symbol"] for r in found["results"]]
                item = (await market.public.terms(dict(symbols=["xcme:" + root])))["items"][0]
                f = item["futures"]
                assert all(f[key] == v for key, v in product.items())
                assert f["contractInstrumentId"] != item["instrumentId"]
                assert (await market.public.record(f["contractInstrumentId"]))["symbol"] == root+"H2026"
            for value in ("2025-01-31", "2025-01-31T12:00:00"):
                with pytest.raises(ValueError):
                    public_inputs.Terms(symbols=[iid], futuresAt=value)
            old = (await market.public.terms(dict(symbols=["xcme:MNQZ2025"])))["items"][0]
            assert old["futures"]["contractId"] == "MNQZ2025"
            absent = await market.public.terms(dict(symbols=[iid], futuresAt="2026-04-01T00:00Z"))
            assert "futures" in absent["items"][0]["unavailable"]
            for case in manifest["cases"]:
                series = ohlcv_series(MarketInstrument.from_wire(inst), case["timeframe"]).to_dict()
                req = dict(instrumentId=iid, series=series, start=ns(case["start"]), before=ns(case["before"]))
                page = await market.public.series(req)
                cols = DataReadOutput.model_validate(page).model_dump(mode="json")["columns"]
                assert len(cols["time"]) == case["count"], case
                assert list(map(Decimal,cols["volume"])) == case["volume"]
                if case["count"]:
                    assert [cols["time"][0],cols["time"][-1]] == [ns(case["first"]),ns(case["last"])]
                    assert sorted(set(calendars.trading_day_iso("CME",int(t)) for t in cols["time"])) == case["sessionDates"]
                if case["name"] == "weekend-roll":
                    assert list(map(Decimal,cols["close"])) == [20950,21000]
                if case.get("closeAt"):
                    assert cols["closeTime"][-1] == ns(case["closeAt"])
            monthly = ohlcv_series(MarketInstrument.from_wire(inst), "1mo").to_dict()
            with pytest.raises(MarketError, match="roll"):
                await market.public.series(dict(instrumentId=iid, series=monthly, start=ns("2025-11-30T23:00Z"), before=ns("2026-01-01T00:00Z")))
            ticks = MarketSeries(instrumentId=iid,capability="trades",sessionScope="regular").to_dict()
            req = dict(instrumentId=iid,series=ticks,start=ns("2025-12-22T14:06Z"),before=ns("2025-12-22T14:08Z"))
            first = (await market.public.series(req))["columns"]
            assert len(first["time"]) == 3 and first["time"][0] == first["time"][1] < first["time"][2]
            assert len(set(first["id"])) == 3
        finally:
            await market.close()
        reopened = Market(None, tmp_path)
        try:
            await reopened.start(load_catalogs=False)
            assert (await reopened.public.series(dict(req,fill="none")))["columns"] == first
        finally:
            await reopened.close()
    asyncio.run(scenario())


def test_source_is_absent_without_seed(tmp_path):
    async def scenario():
        market = Market(None, tmp_path)
        try:
            assert "futures_fixture" not in market.registry.entries
        finally:
            await market.close()
    asyncio.run(scenario())


def test_history_only_sessions_open_old_local_minutes(tmp_path):
    from tests.fixtures.tradera.seed_p02_normal import add_minutes

    async def scenario():
        market = Market(None, tmp_path, sources=[])
        try:
            await market.start(load_catalogs=False)
            iid, = market.identity.upsert_contracts("okx", [{
                "venueId": "okx", "symbol": "BTC/USDT", "displaySymbol": "BTCUSDT",
                "base": "BTC", "quote": "USDT", "marketType": "spot", "assetClass": "crypto",
            }])
            add_minutes(market)
            rec = market.identity.record(iid)
            for tf, volume in (("1m", 1), ("5m", 5), ("30m", 30)):
                series = ohlcv_series(MarketInstrument.from_wire(rec), tf)
                session = await market.sessions._session({"instrument": rec, "series": series.to_dict()})
                assert session.state == "history_only"
                page = await session.build_replace()
                assert len(page["columns"]["time"]) > 0
                assert Decimal(page["columns"]["volume"][-1]) == volume
        finally:
            await market.close()
    asyncio.run(scenario())
