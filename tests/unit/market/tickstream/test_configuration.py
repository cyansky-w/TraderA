import asyncio
from unittest.mock import AsyncMock

import pytest

from modules.market.backend.app import Market
from modules.market.backend.common import MarketError
from .fakes import symbols


def test_private_candidate_lifecycle(tmp_path):
    async def run():
        market = Market(None, tmp_path)
        try:
            await market.start(load_catalogs=False)
            source = market.registry.entry("tickstream").source
            source.rest = AsyncMock(return_value=symbols())
            market.instruments.start_loading = lambda: None
            async def submit(action, key=""):
                return await market.panel.call(dict(op="configure", source="tickstream",
                                                    action=action, settings={"apiKey": key}))
            outcome = await submit("verify", "candidate-only")
            assert not outcome["changed"] and "MNQ" in outcome["symbols"]
            assert not market._secrets and not market.registry.enabled("tickstream")
            await submit("save", "stored-test")
            assert market.registry.enabled("tickstream")
            source.rest.side_effect = MarketError("source_unavailable", "unauthorized")
            with pytest.raises(MarketError):
                await submit("save", "wrong-value")
            assert await source.secret(source.id, "apiKey") == "stored-test"
            status = await market.panel.call(dict(op="sources"))
            assert "stored-test" not in repr(status)
            row = next(r for r in status["sources"] if r["source"]["sourceId"] == source.id)
            assert row["tickstream"]["credentialOrigin"] == "stored"
            with pytest.raises(MarketError):
                await source.configure(source.id, {"apiKey": "public"})
            with pytest.raises(MarketError):
                await market.admin.configure(source.id, {"nested": {"apiKey": "public"}}, allow_secrets=False)
            await submit("clear")
            assert not market.registry.enabled("tickstream")
            assert not market._secrets
        finally:
            await market.close()
    asyncio.run(run())
