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
