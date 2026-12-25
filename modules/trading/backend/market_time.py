from datetime import datetime, timezone
from decimal import Decimal
import asyncio
from talyx_sdk import ContractError
from .matching import check
from .models import Terms


def nanos(s):
    base, _, fraction = s.removesuffix("Z").partition(".")
    dt = datetime.fromisoformat(base + "+00:00") if s.endswith("Z") else datetime.fromisoformat(s)
    return int(dt.timestamp()) * 1_000_000_000 + int((fraction+"000000000")[:9])


def iso(ns):
    sec, frac = divmod(int(ns), 10**9)
    return datetime.fromtimestamp(sec, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S") + f".{frac:09d}Z"


def selection_market(record):
    """Classify the selected instrument by its canonical Market identity, never the ticker label."""
    if record.get("venueId") == "xcme" and record.get("marketType") == "future":
        return "cme"
    from .perpetual import contract
    try:
        contract(record)
    except (ValueError, KeyError):
        return "unsupported"
    return "usdm"


async def get_terms(ctx, iid, at, workspace=None, *, crypto=False):
    if crypto:
        from .perpetual import contract
        result = await ctx.call("market.instruments.get",{"symbols":[iid]},workspace=workspace)
        return contract(result["items"][0].get("instrument") or {})
    page = await ctx.call("market.instruments.terms", {"symbols":[iid],"futuresAt":iso(at)},workspace=workspace)
    item = page["items"][0].get("futures")
    check(item, "请选择 CME 期货合约")
    check(nanos(item["validFrom"]) <= int(at) < nanos(item["validUntil"]), "当前合约不在交易区间")
    return Terms(item["contractId"],Decimal(item["tickSize"]),Decimal(item["multiplier"]),
                 Decimal(item["feePerSide"]),item["contractInstrumentId"],item["continuousSymbol"],
                 item["validFrom"],item["validUntil"],item["sourceId"])


async def closed_reason(ctx, at):
    try:
        request = dict(calendarId="CME", startDate=iso(at)[:10],
                       endDate=iso(int(at)+7*86400*10**9)[:10])
        async with asyncio.timeout(2):
            page = await ctx.call("market.calendar.sessions", request)
        if page["evidence"] == "verified":
            for session in page["sessions"]:
                if nanos(session["open"]) > int(at):
                    return "CME 休市 · 下次开市 " + session["open"][:16].replace("T", " ") + " UTC"
    except (ContractError, TimeoutError, ValueError, KeyError):
        pass
    return "CME 休市 · 下次开市待核实"
