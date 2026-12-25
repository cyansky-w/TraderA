"""Immutable contract books. All prices and P&L stay decimal until presentation."""
from dataclasses import dataclass
from decimal import Decimal as D
from typing import Literal
from pydantic import TypeAdapter


@dataclass(frozen=True)
class Terms:
    contractId: str
    tickSize: D
    multiplier: D
    feePerSide: D
    contractInstrumentId: str = ""
    continuousSymbol: str = ""
    validFrom: str = ""
    validUntil: str = ""
    sourceId: str = ""

    @property
    def perpetual(self):
        return self.sourceId == "binance_usdm"

    def quantity(self, lots):
        return format(lots * self.multiplier, "f") if self.perpetual else lots

    def fee(self, price, lots, maker=False):
        if self.perpetual:
            return price * lots * self.multiplier * (D("0.0002") if maker else D("0.0005"))
        return self.feePerSide * lots


@dataclass(frozen=True)
class Order:
    orderId: str
    side: Literal["buy", "sell"]
    qty: int
    kind: Literal["market", "limit"]
    limitPrice: D | None
    remainingQty: int
    reduceOnly: bool
    received: int
    instrumentId: str
    filledQty: int = 0
    status: str = "pending"
    version: int = 1
    cancelledQty: int = 0
    acceptedGeneration: int | None = None
    acceptedSequence: int | None = None

    def public(self):
        from dataclasses import asdict
        data = asdict(self)
        data.pop("acceptedGeneration")
        data.pop("acceptedSequence")
        data["received"] = str(self.received)
        return data


@dataclass(frozen=True)
class Fill:
    orderId: str
    side: str
    qty: int
    price: D
    fee: D
    realizedPnl: D
    time: int
    contractId: str
    source: str = "simulation"


@dataclass(frozen=True)
class State:
    terms: Terms
    balance: D = D("0")
    sequence: int = 0
    generation: int = 1
    status: str = "waiting"
    orders: tuple[Order, ...] = ()
    netQty: int = 0
    average: D = D(0)
    mark: D = D(0)
    fees: D = D(0)
    realizedPnl: D = D(0)
    received: int = 0
    version: int = 0
    lastTrade: dict | None = None
    review: dict | None = None
    leverage: int = 5
    funding: D = D(0)
    fundingRate: D | None = None
    nextFundingTime: str = ""
    fundingHistory: tuple[dict, ...] = ()
    lastPrice: D = D(0)
    lastFundingTime: str = ""

    @property
    def unrealizedPnl(self):
        return (self.mark - self.average) * self.netQty * self.terms.multiplier

    @property
    def equity(self):
        return self.balance + self.unrealizedPnl

    @classmethod
    def ready(cls, terms, **kwargs):
        return cls(terms, status="active", **kwargs)


@dataclass(frozen=True)
class Tick:
    sequence: int
    price: D
    size: int
    side: str
    received: int
    generation: int
    contractId: str
    tradeId: str = ""

    @classmethod
    def at(cls, state, sequence, price, size, side):
        return cls(sequence, D(price), size, side, sequence, state.generation, state.terms.contractId)


@dataclass(frozen=True)
class ChangeSet:
    state: State
    fills: tuple[Fill, ...] = ()


BOOK = TypeAdapter(State)
