"""Public, workspace-scoped manual simulation contracts."""
from collections.abc import AsyncIterator
from dataclasses import asdict
from pathlib import Path
from decimal import Decimal
from typing import Literal, Any
from pydantic import Field
from talyx_sdk import ContractError
from talyx_sdk.declare import Module, Model
from talyx_sdk.process import Context, Call

from .subscriptions import Service, describe, summary
from .market_time import get_terms
from .matching import check
from .routes import router

module = Module("trading")
service: Service
crypto_service: Service
Answer = dict[str, Any]


class Open(Model):
    market: Literal["cme","usdm"] = "cme"
    mode: Literal["demo","live_sim","replay"]
    sessionId: str | None = None
    clock: str | None = None


class Account(Model):
    sessionId: str


class At(Account):
    at: str


class Named(Account):
    name: str


class Restore(Model):
    snapshotId: str


class ReplayTick(Model):
    contractInstrumentId: str
    contractId: str
    exchangeTime: str = Field(pattern=r"^[0-9]{1,19}$")
    generation: int = Field(ge=1)
    sequence: int = Field(ge=1)
    price: str = Field(pattern=r"^[0-9]+(?:\.[0-9]+)?$")
    size: str = Field(pattern=r"^[0-9]{1,6}(?:\.[0-9]{1,8})?$")
    aggressorSide: Literal["buy","sell","unknown"]
    tradeId: str | None = None
    receivedAt: str | None = None
    instrument: str | None = None
    sourceKind: str | None = None
    type: Literal["trade","mark"] = "trade"
    markPrice: str | None = Field(default=None,pattern=r"^[0-9]{1,12}(?:\.[0-9]{1,18})?$")
    fundingRate: str | None = Field(default=None,pattern=r"^-?[0-9](?:\.[0-9]{1,18})?$")
    nextFundingTime: str | None = Field(default=None,pattern=r"^[0-9]{1,19}$")


class Feed(Account):
    tick: ReplayTick


class Command(Account):
    requestId: str = Field(min_length=1,max_length=128)
    contractInstrumentId: str
    contractId: str


class Submit(Command):
    leverage: int | None = Field(default=None,ge=1,le=20,strict=True)
    side: Literal["buy","sell"]
    kind: Literal["market","limit"]
    qty: str = Field(pattern=r"^[0-9]{1,6}(?:\.[0-9]{1,8})?$")
    limitPrice: str | None = None
    reduceOnly: bool = False
    expectedVersion: int | None = None
    positionId: str | None = None
    instrumentId: str = ""
    chartId: str | None = None
    panelId: str | None = None
    mountId: str | None = None
    selectionRevision: int | None = None


class Cancel(Command):
    orderId: str
    expectedVersion: int


class Amend(Cancel):
    remainingQty: str = Field(pattern=r"^[0-9]{1,6}(?:\.[0-9]{1,8})?$")
    limitPrice: str | None = None


class Settle(Command):
    positionId: str
    expectedVersion: int
    settlePrice: str
    qty: str = Field(pattern=r"^[1-9][0-9]{0,5}$")


class EventParams(Account):
    panelId: str
    mountId: str
    mode: Literal["active","readonly"] = "active"


@module.on_start
async def start(ctx: Context):
    global service, crypto_service
    root = Path((await ctx.platform.storage())["dataDir"])
    service = Service(ctx,root)
    crypto_service = Service(ctx,root/"usdm",crypto=True)
    await service.start()
    await crypto_service.start()


def account_service(token):
    return crypto_service if token and token.startswith("crypto_") else service


@module.private_routes
def routes(ctx: Context):
    return router(service)


@module.stream("events")
async def events(params: EventParams, call: Call) -> AsyncIterator[Answer]:
    """Committed account snapshots with this workspace's selected contract."""
    if call.caller.origin != "user":
        raise ContractError("permission_denied","Account panels only")
    async for view in account_service(params.sessionId).events(call.workspace_id,call.call_id,params):
        yield view


async def perform(name, body, call):
    ws = call.workspace_id
    check(ws,"需要工作区")
    if isinstance(body, Open):
        service = crypto_service if body.market=="usdm" else account_service(body.sessionId)
    else:
        service = account_service(body.snapshotId if isinstance(body,Restore) else body.sessionId)
    s = service.sessions
    db = service.db
    if isinstance(body,Command):
        return await service.command(ws,name.split(".")[1].replace("settle_isolated","settle"),body.model_dump(exclude_none=True))
    async with service.lock:
        if name=="session.open":
            check(body.clock is None or body.mode=="replay","禁止更改账户时钟")
            if body.mode=="replay":
                a = await db(s.open,body.mode,body.sessionId,body.clock,ws)
            else:
                a = await db(s.store.load,service.live.sessionId) if body.mode=="live_sim" else service.current
                check(a.mode==body.mode and body.sessionId in (None,a.sessionId),"演示账户不可用")
                if a.sessionId==service.current.sessionId:
                    service.binding[ws]=a.sessionId
            return summary(a)
        if name=="session.restore":
            return summary(await db(s.restore,body.snapshotId,ws))
        sid = body.sessionId
        a = await db(s.store.load,sid)
        check(a.owner==ws or sid in (service.live.sessionId,service.current.sessionId),"账户不属于此工作区")
        if name=="session.snapshot":
            return asdict(await db(s.snapshot,sid,body.name,ws))
        if name=="session.branch":
            return summary(await db(s.branch,sid,body.at,ws))
        if name=="session.feed_tick":
            check(a.mode=="replay","禁止向活动账户注入历史")
            tick = body.tick.model_dump(exclude_none=True)
            terms = await get_terms(service.ctx,tick["contractInstrumentId"],tick["exchangeTime"],ws,
                                    crypto=service.crypto)
            from .perpetual import lots
            if tick.get("markPrice") is not None:
                check(service.crypto and Decimal(tick["markPrice"])>0, "标记价格必须为正")
            if "fundingRate" in tick or "nextFundingTime" in tick:
                check(service.crypto and "fundingRate" in tick and "nextFundingTime" in tick and
                      abs(Decimal(tick["fundingRate"])) <= 1, "请提供有效资金费率与结算时刻")
            if tick["type"] == "mark":
                check(service.crypto and tick.get("markPrice") and Decimal(tick["size"]) == 0, "标记事件无成交量")
            else:
                lots(terms,tick["size"])
                check(Decimal(tick["price"])>0 and not Decimal(tick["price"]) % terms.tickSize,"价格步长错误")
            check(terms.contractId == tick["contractId"] and terms.contractInstrumentId==tick["contractInstrumentId"],
                  "合约不匹配")
            check(int(tick["exchangeTime"])>=int(a.clock),"late tick")
            tick["day"] = await service.day_for(tick["exchangeTime"])
            await db(s.ensure,sid,terms)
            return dict(status=await db(s.feed_tick,sid,tick))
        if name=="session.advance_to":
            before = len(s.pending[sid])
            return dict(summary(await db(s.advance_to,sid,body.at)),processed=before-len(s.pending[sid]))
        view = describe(a,await db(s.store.fills,sid))
        if name=="orders.list":
            return dict(orders=[dict(o,contractId=b["terms"]["contractId"]) for b in view["books"] for o in b["orders"]])
        if name=="account.positions":
            return dict(positions=[b for b in view["books"] if Decimal(b["netQty"])])
        if name=="account.funding":
            return dict(payments=view["payments"])
        if name=="account.fills":
            return dict(fills=view["fills"])
        return summary(a)


async def execute(name,body,call):
    try:
        return await perform(name,body,call)
    except (ValueError, KeyError, ArithmeticError, OverflowError, OSError) as err:
        raise ContractError("invalid_input",str(err)) from err


@module.action("session.open",effects=["write"],callers=["user","module"])
async def session_open(input: Open, call: Call) -> Answer:
    """session open for an isolated simulation."""
    return await execute("session.open",input,call)


@module.action("session.snapshot",effects=["write"],callers=["user","module"])
async def session_snapshot(input: Named, call: Call) -> Answer:
    """session snapshot for an isolated simulation."""
    return await execute("session.snapshot",input,call)


@module.action("session.feed_tick",effects=["write"],callers=["user","module"])
async def session_feed_tick(input: Feed, call: Call) -> Answer:
    """session feed tick for an isolated simulation."""
    return await execute("session.feed_tick",input,call)


@module.action("session.advance_to",effects=["write"],callers=["user","module"])
async def session_advance_to(input: At, call: Call) -> Answer:
    """session advance to for an isolated simulation."""
    return await execute("session.advance_to",input,call)


@module.action("session.branch",effects=["write"],callers=["user","module"])
async def session_branch(input: At, call: Call) -> Answer:
    """session branch for an isolated simulation."""
    return await execute("session.branch",input,call)


@module.action("session.restore",effects=["write"],callers=["user","module"])
async def session_restore(input: Restore, call: Call) -> Answer:
    """session restore for an isolated simulation."""
    return await execute("session.restore",input,call)


@module.action("orders.submit",effects=["write"],callers=["user","module"])
async def orders_submit(input: Submit, call: Call) -> Answer:
    """orders submit for an isolated simulation."""
    return await execute("orders.submit",input,call)


@module.action("orders.cancel",effects=["write"],callers=["user","module"])
async def orders_cancel(input: Cancel, call: Call) -> Answer:
    """orders cancel for an isolated simulation."""
    return await execute("orders.cancel",input,call)


@module.action("orders.amend",effects=["write"],callers=["user","module"])
async def orders_amend(input: Amend, call: Call) -> Answer:
    """orders amend for an isolated simulation."""
    return await execute("orders.amend",input,call)


@module.action("orders.list",effects=["read"],callers=["user","module"])
async def orders_list(input: Account, call: Call) -> Answer:
    """orders list for an isolated simulation."""
    return await execute("orders.list",input,call)


@module.action("account.summary",effects=["read"],callers=["user","module"])
async def account_summary(input: Account, call: Call) -> Answer:
    """account summary for an isolated simulation."""
    return await execute("account.summary",input,call)


@module.action("account.positions",effects=["read"],callers=["user","module"])
async def account_positions(input: Account, call: Call) -> Answer:
    """account positions for an isolated simulation."""
    return await execute("account.positions",input,call)


@module.action("account.funding",effects=["read"],callers=["user","module"])
async def account_funding(input: Account, call: Call) -> Answer:
    """Chronological simulated funding cash flows including closed positions, up to the session clock."""
    return await execute("account.funding",input,call)


@module.action("account.fills",effects=["read"],callers=["user","module"])
async def account_fills(input: Account, call: Call) -> Answer:
    """account fills for an isolated simulation."""
    return await execute("account.fills",input,call)


@module.action("account.settle_isolated",effects=["write"],callers=["user"])
async def account_settle_isolated(input: Settle, call: Call) -> Answer:
    """account settle isolated for an isolated simulation."""
    return await execute("account.settle_isolated",input,call)
