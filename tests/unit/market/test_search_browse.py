import asyncio
import shutil
from pathlib import Path

import pytest

from modules.market.backend import public_inputs, public_results
from modules.market.backend.app import Market
from modules.market.backend.common import MarketError


def test_empty_search_browses_futures_with_filters_and_stable_pages(tmp_path):
    async def scenario():
        fixture = Path(__file__).parents[2] / "fixtures/tradera/futures_fixture"
        shutil.copytree(fixture, tmp_path / "futures_fixture")
        market = Market(None, tmp_path)
        try:
            await market.start(load_catalogs=False)
            await market.instruments.load("futures_fixture", "xcme", "contracts")
            market.identity.upsert_listings("US", [{"code": "AAA"}], source="test")
            page = await market.public.search({"limit": 4})
            public_results.Search.model_validate(page)
            assert {r["instrument"]["symbol"] for r in page["results"]} == {"MNQ", "MES", "ES", "NQ"}
            mnq = await market.public.record("xcme:MNQ")
            query = public_inputs.Search(marketType="future", limit=3, recentIds=[mnq["instrumentId"]])
            request = query.model_dump(exclude_unset=True)
            symbols = []
            while True:
                page = await market.public.search(request)
                for row in page["results"]:
                    instrument = row["instrument"]
                    assert instrument["displaySymbol"] == instrument["symbol"]
                    assert instrument["venueName"] == "XCME"
                symbols.extend(r["instrument"]["symbol"] for r in page["results"])
                if not page["nextCursor"]:
                    break
                assert len(symbols) < 12
                request["cursor"] = page["nextCursor"]
            assert symbols[0] == "MNQ"
            assert len(symbols) == len(set(symbols)) == 12
            stocks = await market.public.search({"assetClass": "equity", "recentIds": [mnq["instrumentId"]]})
            assert [r["symbol"] for r in stocks["results"]] == ["AAA"]
            assert not (await market.public.search({"marketType": "future", "assetClass": "crypto"}))["results"]
            assert not (await market.public.search({"market": "US", "marketType": "future"}))["results"]
            with pytest.raises(MarketError):
                await market.public.search({"environment": "demo"})
            with pytest.raises(MarketError):
                await market.public.search({"constraint": {"venueId": "okx"}})
        finally:
            await market.close()
    asyncio.run(scenario())


def test_recent_and_local_precede_other_available_symbols(tmp_path):
    async def scenario():
        market = Market(None, tmp_path)
        try:
            from tests.fixtures.tradera.seed_p02_normal import add_minutes
            from modules.market.backend.entry import SPOT
            market.identity.upsert_contracts("okx", [SPOT])
            add_minutes(market)
            recent, _ = market.identity.upsert_listings("US", [{"code": "ZZZ"}, {"code": "AAA"}], source="test")
            page = await market.public.search({"recentIds": [recent, recent, "missing"], "limit": 3})
            assert [r["instrument"]["symbol"] for r in page["results"]] == ["ZZZ", "BTC/USDT", "AAA"]
            assert page["results"][1]["local"]
            assert page["results"][1]["instrument"]["displaySymbol"] == "BTCUSDT"
            assert not (await market.public.search({"marketType": "future"}))["results"]
        finally:
            await market.close()
    asyncio.run(scenario())
