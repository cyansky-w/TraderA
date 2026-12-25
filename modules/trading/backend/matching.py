"""Pure FIFO matcher for one contract. Changes have no effect before ledger commit."""
from dataclasses import replace
from decimal import Decimal as D
from uuid import uuid4

from .models import ChangeSet, Fill, Order


def check(value, error):
    if not value:
        raise ValueError(error)


def _quantity(qty):
    check(type(qty) is int and 0 < qty <= 1_000_000, "手数必须为正整数")


def _price(s, price):
    check(isinstance(price, D) and price.is_finite() and price > 0 and not price % s.terms.tickSize,
          "价格须为最小跳动的正整数倍")


def _opposite(s, side):
    return s.netQty > 0 if side == "sell" else s.netQty < 0


def follows_order(tick, order):
    gen = order.acceptedGeneration
    return tick.received > order.received and (gen is None or tick.generation > gen or (
        tick.generation == gen and tick.sequence > (order.acceptedSequence or 0)))


def _fill(s, order, qty, price, at, source):
    delta = qty if order.side == "buy" else -qty
    new_qty = s.netQty + delta
    closed = min(abs(s.netQty), qty) if s.netQty * delta < 0 else 0
    pnl = (price - s.average) * closed * (1 if s.netQty > 0 else -1) * s.terms.multiplier
    fee = s.terms.fee(price, qty, order.kind == "limit")
    if not new_qty:
        avg = D(0)
    elif not closed:
        avg = (s.average * abs(s.netQty) + price * qty) / abs(new_qty)
    else:
        avg = s.average if abs(s.netQty) > closed else price
    updated = replace(s, average=avg, netQty=new_qty, fees=s.fees + fee, version=s.version + 1,
                      balance=s.balance + pnl - fee, realizedPnl=s.realizedPnl + pnl)
    return updated, Fill(order.orderId, order.side, qty, price, fee, pnl, at, s.terms.contractId, source)


def _cancel(o):
    return replace(o, status="cancelled", version=o.version + 1, remainingQty=0,
                   cancelledQty=o.cancelledQty + o.remainingQty)


class MatchingEngine:
    def submit_order(self, s, side, qty, kind, limitPrice=None, reduceOnly=False, received=None,
                     instrumentId="", orderId=None, watermark=None):
        _quantity(qty)
        check(side in ("buy", "sell") and kind in ("market", "limit"), "委托类型错误")
        if kind == "limit":
            _price(s, limitPrice)
        else:
            check(limitPrice is None, "市价单无需价格")
        if reduceOnly:
            check(_opposite(s, side) and qty <= abs(s.netQty) and kind == "market", "无可平持仓")
            check(s.status != "isolated", "隔离合约需人工结算")
        else:
            check(s.status == "active", "等待有效行情，暂停开仓")
        order = Order(orderId or uuid4().hex, side, qty, kind, limitPrice, qty, reduceOnly,
                      s.received if received is None else received, instrumentId,
                      acceptedGeneration=watermark[0] if watermark else None,
                      acceptedSequence=watermark[1] if watermark else None)
        return ChangeSet(replace(s, orders=(*s.orders, order)))

    def _find(self, s, orderId, expectedVersion):
        order = next((o for o in s.orders if o.orderId == orderId), None)
        check(order and order.remainingQty, "委托已结束或不存在")
        check(expectedVersion is None or order.version == expectedVersion, "委托已更新，请刷新")
        return order

    def cancel_order(self, s, orderId, expectedVersion=None):
        o = self._find(s, orderId, expectedVersion)
        return ChangeSet(replace(s, orders=tuple(_cancel(x) if x == o else x for x in s.orders)))

    def amend_order(self, s, orderId, remainingQty, limitPrice=None, expectedVersion=None, received=None, watermark=None):
        o = self._find(s, orderId, expectedVersion)
        _quantity(remainingQty)
        check(o.kind == "limit", "只能修改限价委托")
        price = o.limitPrice if limitPrice is None else limitPrice
        _price(s, price)
        requeue = remainingQty > o.remainingQty or price != o.limitPrice
        check(not requeue or s.status == "active", "当前仅可减量或撤单")
        new = replace(o, remainingQty=remainingQty, qty=o.filledQty + remainingQty, limitPrice=price,
                      acceptedGeneration=watermark[0] if requeue and watermark else o.acceptedGeneration,
                      acceptedSequence=watermark[1] if requeue and watermark else o.acceptedSequence,
                      received=(s.received if received is None else received) if requeue else o.received,
                      version=o.version + 1)
        orders = (tuple(x for x in s.orders if x != o) + (new,) if requeue else
                  tuple(new if x == o else x for x in s.orders))
        return ChangeSet(replace(s, orders=orders))

    def apply_status(self, s, status, generation=None, sequence=None):
        if s.status == "isolated" or (generation is not None and generation < s.generation):
            return ChangeSet(s)
        return ChangeSet(replace(s, status="isolated" if status == "contract_changed" else status,
                                 generation=generation if generation is not None else s.generation,
                                 sequence=sequence if sequence is not None else s.sequence))

    def process_tick(self, s, tick, *, mark=None, funded=None):
        check(s.terms.contractId == tick.contractId, "合约不匹配")
        if s.status not in ("waiting", "active", "connected") or tick.generation != s.generation or tick.sequence <= s.sequence:
            return ChangeSet(s)
        if tick.sequence != s.sequence + 1:
            return self.apply_status(s, "gap")
        if s.terms.perpetual:
            check(tick.size > 0, "无效成交数量")
        else:
            _quantity(tick.size)
        _price(s, tick.price)
        s = replace(s, status="active", sequence=tick.sequence, received=tick.received, mark=mark if mark is not None else tick.price,
                    lastTrade=dict(tradeId=tick.tradeId, size=str(s.terms.quantity(tick.size)), side=tick.side))
        if not hasattr(self,"_finished"):
            self._finished = {}
        if self._finished.get(tick.contractId) is s.orders:
            return ChangeSet(s)
        if not any(o.remainingQty for o in s.orders):
            self._finished[tick.contractId] = s.orders
            return ChangeSet(s)
        left, orders, fills = tick.size, [], []
        for o in s.orders:
            if not o.remainingQty or not follows_order(tick, o):
                orders.append(o)
                continue
            if o.reduceOnly and not _opposite(s, o.side):
                orders.append(_cancel(o))
                continue
            buy = o.side == "buy"
            through = (o.kind == "market" or
                       (buy and tick.side == "sell" and tick.price < o.limitPrice) or
                       (not buy and tick.side == "buy" and tick.price > o.limitPrice))
            if not left or not through:
                orders.append(o)
                continue
            price = o.limitPrice if o.kind == "limit" else tick.price + (1 if buy else -1) * s.terms.tickSize
            qty = min(left, o.remainingQty, abs(s.netQty) if o.reduceOnly else left)
            candidate, fill = _fill(s, o, qty, price, tick.received, "simulation")
            if funded is not None and not funded(s, candidate, o):
                orders.append(_cancel(o))
                continue
            s = candidate
            fills.append(fill)
            left -= qty
            remain = o.remainingQty - qty
            o = replace(o, remainingQty=remain, filledQty=o.filledQty + qty, version=o.version + 1,
                        status="partial" if remain else "filled")
            orders.append(_cancel(o) if remain and o.reduceOnly and not s.netQty else o)
        return ChangeSet(replace(s, orders=tuple(orders)), tuple(fills))

    def settle_isolated_position(self, s, price, qty, at):
        _price(s, price)
        check(s.status == "isolated" and qty == abs(s.netQty) and qty > 0, "请核对隔离仓位")
        o = Order(uuid4().hex, "sell" if s.netQty > 0 else "buy", qty, "market", None,
                  0, True, at, s.terms.contractInstrumentId, qty, "filled")
        s, fill = _fill(s, o, qty, price, at, "settlement")
        orders = tuple(_cancel(x) if x.remainingQty else x for x in s.orders) + (o,)
        return ChangeSet(replace(s, orders=orders), (fill,))
