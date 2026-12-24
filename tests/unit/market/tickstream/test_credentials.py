import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from modules.market.backend.app import Market
from modules.market.backend.common import MarketError
from modules.market.backend.network import Egress


@pytest.mark.market_egress
def test_transport_does_not_probe_other_sites():
    # Real Egress code, fake ClientSession.
    async def run():
        e = Egress()
        e.probe = AsyncMock(return_value=False)
        session = MagicMock()
        session.request.side_effect = TimeoutError("test-only-value")
        session.ws_connect = AsyncMock(side_effect=TimeoutError("test-only-value"))
        e.session = MagicMock(return_value=session)
        for action in (e.request, e.websocket):
            with pytest.raises(MarketError) as err:
                await action("tickstream", "https://api.tick-stream.xyz/v1/symbols")
            assert e.probe.await_count == 0
            assert "test-only-value" not in repr(err.value.details)
        assert e.probe.await_count == 0
    asyncio.run(run())


def test_redirect_is_blocked_before_following():
    async def run():
        from types import SimpleNamespace
        e = Egress()
        try:
            session = e.session("tickstream")
            assert session is not e.session("other")
            trace, = session.trace_configs
            with pytest.raises(MarketError, match="redirect"):
                await trace.on_request_redirect.send(
                    session, None, SimpleNamespace(response=SimpleNamespace(status=302)))
        finally:
            await e.close()
    asyncio.run(run())


def test_disabled_and_priority(tmp_path):
    async def run():
        market = Market(None, tmp_path)
        await market.secrets_set("source:tickstream:devApiKey", "fake-only")
        try:
            await market.start(load_catalogs=False)
            assert not market.registry.enabled("tickstream")
            source = market.registry.entries["tickstream"].source
            assert source.origin == "env" and source.secret_digest
            await market.secrets_set("source:tickstream:apiKey", "stored-test")
            await source.load_secrets(source.id)
            assert source.origin == "stored"
            assert await source.secret(source.id, "apiKey") == "stored-test"
            assert not market.registry.usable(market.registry.entries["tickstream"])
        finally:
            await market.close()
    asyncio.run(run())


def test_dev_key(tmp_path, monkeypatch):
    from scripts import dev_host
    assert hasattr(dev_host, "take_dev_key")
    from scripts.tickstream_dev import DevStore, take_dev_key
    from host.secrets import Secrets, MemorySecrets
    (tmp_path / ".env").write_text("TICKSTREAM_API_KEY=file-test\n", encoding="utf-8")
    monkeypatch.setenv("TICKSTREAM_API_KEY", "process-test")
    assert take_dev_key(tmp_path, enabled=True) == "process-test"
    assert take_dev_key(tmp_path, enabled=False) is None
    assert take_dev_key(tmp_path, enabled=True) == "file-test"
    store = DevStore(tmp_path, "test-only", MemorySecrets())
    key = "source:tickstream:devApiKey"
    for path, module in [(tmp_path / "other", "market"), (tmp_path, "other")]:
        assert Secrets(path, store).read(module, key) is None
    holder = Secrets(tmp_path, store)
    assert holder.read("market", key) == "test-only"
    with pytest.raises(ValueError):
        holder.write("market", key, "changed")


@pytest.mark.parametrize("status", [301, 302, 401, 403, 429, 503])
def test_failure_redacted(tmp_path, status):
    async def run():
        m = Market(None, tmp_path)
        assert "tickstream" in m.registry.entries
        source = m.registry.entries["tickstream"].source
        m.egress.request = AsyncMock(return_value=(status, b"secret-sentinel", {}))
        with pytest.raises(MarketError) as err:
            await source.rest("symbols", key="secret-sentinel")
        assert "secret-sentinel" not in str(err.value) + repr(err.value.details)
        assert m.egress.request.call_args.kwargs["allow_redirects"] is False
        assert m.egress.request.await_count == 1
        await m.close()
    asyncio.run(run())
