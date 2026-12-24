from tests.platform.harness import REPO, run, running

def test_two_workspaces_share_one_live_account(tmp_path):
    async def scenario():
        async with running(tmp_path, official_root=REPO / "modules",
                           only={"market", "chart", "trading"}) as host:
            a = await host.workspace("A")
            b = await host.workspace("B")
            first = await host.call("trading.session.open", {"mode": "live_sim"}, workspace=a)
            second = await host.call("trading.session.open", {"mode": "live_sim"}, workspace=b)
            assert first["sessionId"] == second["sessionId"]
    run(scenario())

import shutil
import pytest
from talyx_sdk import ContractError


@pytest.mark.parametrize("missing", [False, True])
def test_no_chart_and_no_injection(tmp_path, missing):
    async def scenario():
        root = REPO / "modules"
        if missing:
            for name in ("market","trading"):
                shutil.copytree(root/name, tmp_path/"installed"/name, ignore=shutil.ignore_patterns("__pycache__"))
            root = tmp_path/"installed"
        if not missing:
            shutil.copytree(REPO/"tests/fixtures/tradera/trading_demo",tmp_path/"data/modules/trading/trading_demo")
        async with running(tmp_path, official_root=root, only={"market","trading"}) as host:
            a = await host.workspace("A")
            b = await host.workspace("B")
            async def call(name, value, ws=a):
                return await host.call("trading."+name,value,workspace=ws)
            live = {"sessionId":"live_sim"}
            await call("session.open",dict(mode="live_sim"))
            before = await call("account.summary", live)
            with pytest.raises(ContractError):
                await call("session.open",dict(mode="demo"))
            with pytest.raises(ContractError):
                await call("session.feed_tick",dict(live,tick=dict(contractInstrumentId="MNQ",contractId="MNQ",
                    exchangeTime="100",generation=1,sequence=1,price="21000",size="1",aggressorSide="buy")))
            for origin in ("ai","code"):
                caller={"origin":origin,"workspaceId":a,"module":None}
                with pytest.raises(ContractError):
                    await host.call("trading.session.open",dict(mode="replay"),caller=caller)
            with pytest.raises(ContractError):
                await call("orders.submit",dict(live,requestId="1",side="buy",qty="1",kind="market",
                             contractId="MNQH2026", contractInstrumentId="m"))
            replay = await call("session.open",dict(mode="replay",clock="100"))
            with pytest.raises(ContractError):
                await call("account.summary",dict(sessionId=replay["sessionId"]),b)
            assert before == await call("account.summary",live)
    run(scenario())
