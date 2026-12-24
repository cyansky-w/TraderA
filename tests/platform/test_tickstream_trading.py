from tests.platform.harness import run, running


def test_offline_host(tmp_path):
    from scripts.acceptance import p06_fixture
    async def scenario():
        root = p06_fixture.install(tmp_path)
        async with running(tmp_path, official_root=root, only={"market","trading"}) as host:
            ws = await host.workspace("P06")
            account = await host.call("trading.session.open", {"mode":"live_sim"},workspace=ws)
            assert int(account["clock"]) > 0
            result = await host.call("market.instruments.terms", {"symbols":["xcme:MNQ","xcme:MES"]},workspace=ws)
            assert [r["futures"]["contractId"] for r in result["items"]] == ["MNQH2027","MESH2027"]
    run(scenario())
