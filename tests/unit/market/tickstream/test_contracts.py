import asyncio
from datetime import date
from unittest.mock import AsyncMock

from modules.market.backend import calendars
from modules.market.backend.app import Market
from .fakes import symbols


def test_current_calendar_evidence():
    page = calendars.sessions("CME", date(2026, 12, 21), date(2026, 12, 25))
    assert page["evidence"] == "verified"
    days = {row["date"]: row for row in page["sessions"]}
    assert "2026-12-25" not in days
    assert days["2026-12-24"]["short"]
    assert calendars.sessions("CME", date(2026, 4, 3), date(2026, 4, 3))["sessions"][0]["short"]
    assert calendars.sessions("CME", date(2027, 3, 21), date(2027, 3, 22))["evidence"] == "unknown"


def test_terms_and_roll(tmp_path):
    async def run():
        m = Market(None, tmp_path)
        try:
            await m.start(load_catalogs=False)
            src = m.registry.entry("tickstream").source
            src.clock = lambda: 1797948000_000000000
            m.instruments.start_loading = lambda: None
            src.rest = AsyncMock(return_value=symbols())
            await m.panel.call(dict(op="configure", source=src.id, action="save", settings={"apiKey":"test-only"}))
            await m.instruments.load(src.id, "xcme", "contracts")
            result = await m.public.terms({"symbols":["xcme:MNQ","xcme:MNQH2027"]})
            a,b = [r["futures"] for r in result["items"]]
            assert a == b and a["contractId"] == "MNQH2027"
            assert str(a["tickValue"]) == "0.50"
        finally:
            await m.close()
    asyncio.run(run())


def test_missing_since_and_review_after_restart(tmp_path):
    from types import SimpleNamespace
    from modules.market.backend.sources.tickstream_contracts import Contracts, instant
    m = SimpleNamespace(root=tmp_path)
    c = Contracts(m)
    t = instant("2026-12-14T20:00:00Z", "CME")
    c.update(symbols("Z6", None), t)
    assert c.valid("MNQ", t)
    assert c.interval("MNQ", t) == 10**10
    c = Contracts(m)
    assert not c.valid("MNQ", t)
    c.update(symbols("Z6", None), t + 10**9)
    assert c.months["MNQZ2026"]["start"] == t
    c.update(symbols("H7", None), t + 11*10**9)
    old = c.months["MNQZ2026"]
    assert old["end"] == t + 10**9
    assert int(old["reviewFrom"]) < t < int(old["reviewUntil"])
    assert c.current["MNQ"] == "MNQH2027"
    c.update(symbols("H9", None), t + 12*10**9)
    assert not c.valid("MNQ", t + 12*10**9)
