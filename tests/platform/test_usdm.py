from tests.platform.harness import REPO, run, running


def test_simulation_accounts_are_separate(tmp_path):
    async def scenario():
        async with running(tmp_path,only={"market","trading"},
                           official_root=REPO/"modules") as host:
            ws = await host.workspace("Crypto")
            cme = await host.call("trading.session.open",{"mode":"live_sim"},workspace=ws)
            live = await host.call("trading.session.open",{"mode":"live_sim","market":"usdm"},workspace=ws)
            replay = await host.call("trading.session.open",{"mode":"replay","market":"usdm"},workspace=ws)
            assert live["currency"]==replay["currency"]=="USDT"
            assert len({live["sessionId"],cme["sessionId"],replay["sessionId"]})==3
            info = await host.call("trading.account.summary",{"sessionId":live["sessionId"]},workspace=ws)
            assert info["available"]=="50000"
            charges = await host.call("trading.account.funding",{"sessionId":live["sessionId"]},workspace=ws)
            assert charges == {"payments":[]}
    run(scenario())
