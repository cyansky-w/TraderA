from datetime import datetime, timezone
from decimal import Decimal
from .matching import check
from .models import Terms


def nanos(s):
    base, _, fraction = s.removesuffix("Z").partition(".")
    dt = datetime.fromisoformat(base + "+00:00") if s.endswith("Z") else datetime.fromisoformat(s)
    return int(dt.timestamp()) * 1_000_000_000 + int((fraction+"000000000")[:9])


def iso(ns):
    sec, frac = divmod(int(ns), 10**9)
    return datetime.fromtimestamp(sec, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S") + f".{frac:09d}Z"


async def get_terms(ctx, iid, at, workspace=None):
    page = await ctx.call("market.instruments.terms", {"symbols":[iid],"futuresAt":iso(at)},workspace=workspace)
    item = page["items"][0].get("futures")
    check(item, "请选择 CME 期货合约")
    check(nanos(item["validFrom"]) <= int(at) < nanos(item["validUntil"]), "当前合约不在交易区间")
    return Terms(item["contractId"],Decimal(item["tickSize"]),Decimal(item["multiplier"]),
                 Decimal(item["feePerSide"]),item["contractInstrumentId"],item["continuousSymbol"],
                 item["validFrom"],item["validUntil"],item["sourceId"])
