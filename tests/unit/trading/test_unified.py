import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

from modules.trading.backend.subscriptions import Service


def test_single_trading_entry_even_for_crypto_layout():
    manifest = json.loads(Path("modules/trading/talyx.module.json").read_text(encoding="utf-8"))
    assert [k for k,v in manifest["panels"].items() if v.get("launcher")] == ["main"]
    for preset in manifest["presets"]:
        assert [p["type"] for p in preset["panels"] if p["type"].startswith("trading.")] == [
            "trading.main", "trading.account"]


def test_market_routing_releases_previous_target_without_retrying_wrong_market(tmp_path):
    async def scenario():
        record = dict(venueId="binance",marketType="swap",base="BTC",quote="USDT",settle="USDT",
                      contractOrientation="linear",symbol="BTC/USDT:USDT",instrumentId="btc")
        async def call(name, *args, **kwargs):
            assert name == "market.instruments.get"
            return {"items":[{"instrument":record}]}
        s = Service(SimpleNamespace(call=call),tmp_path)
        s.current = s.live = s.sessions.open("live_sim")
        s.binding["w"] = "live_sim"
        s.charts["w"] = asyncio.create_task(asyncio.sleep(50))
        params = SimpleNamespace(sessionId="live_sim",panelId="a",mountId="1",mode="active")
        stream = s.events("w","token",params)
        try:
            await anext(stream)
            s.selected["w"] = {"instrumentId":"btc","revision":2}
            await s.resolve("w",s.selected["w"])
            assert (await anext(stream))["selectionMarket"] == "usdm"
            assert not s.targets and not s.streams and not s.retrying
            record["marketType"] = "spot"
            s.selected["w"] = {"instrumentId":"spot","revision":3}
            await s.resolve("w",s.selected["w"])
            assert (await anext(stream))["selectionMarket"] == "unsupported"
            assert not s.retrying
        finally:
            await stream.aclose()
            s.sessions.close()
            s.worker.shutdown()
    asyncio.run(scenario())
