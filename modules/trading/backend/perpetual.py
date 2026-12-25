"""USD-M simulation. API quantities are coins, matching and SQLite use integer lots."""
from dataclasses import replace
from decimal import Decimal as D
from uuid import uuid4

from .matching import _cancel, _fill, check
from .models import Order, Terms, ChangeSet


def contract(record):
    base = record.get("base")
    check(base in ("BTC", "ETH") and record.get("venueId") == "binance"
          and record.get("marketType") == "swap" and record.get("contractOrientation") == "linear"
          and record.get("quote") == record.get("settle") == "USDT"
          and record.get("symbol") == f"{base}/USDT:USDT" and record.get("active") is not False,
          "请选择 Binance BTCUSDT.P 或 ETHUSDT.P 永续合约")
    return Terms(base+"USDT", D("0.1" if base=="BTC" else "0.01"), D("0.001"), D(0),
                 record["instrumentId"], base, sourceId="binance_usdm")


def lots(terms, value):
    if not terms.perpetual:
        check(str(value).isdigit() and 0 < int(value) <= 999999, "手数必须为正整数")
        return int(value)
    n = D(value) / terms.multiplier
    check(n.is_finite() and 0 < n <= 100000000 and n == n.to_integral_value(), "数量须为 0.001 的正整数倍")
    return int(n)


def quantities(terms, row):
    return {k: terms.quantity(v) if k in ("qty","netQty","remainingQty","filledQty","cancelledQty") else v
            for k,v in row.items()}


def margin(account):
    used = frozen = maintenance = D(0)
    for book in account.books.values():
        nominal = abs(book.netQty) * book.terms.multiplier * book.mark
        used += nominal / book.leverage
        maintenance += nominal * D("0.005")
        for order in book.orders:
            if order.remainingQty and not order.reduceOnly:
                value = order.remainingQty * book.terms.multiplier * (order.limitPrice or book.mark)
                frozen += value * (1 / D(book.leverage) + D("0.0005"))
    return used, frozen, maintenance


def check_margin(account, book, order):
    if order.reduceOnly:
        return
    price = order.limitPrice or book.mark
    minimum = 50 if book.terms.contractId == "BTCUSDT" else 20
    check(order.remainingQty * book.terms.multiplier * price >= minimum, f"最小委托金额 {minimum} USDT")
    used, frozen, _ = margin(account)
    check(account.equity >= used + frozen, "可用保证金不足，请减少数量或撤销挂单")


def settle(book, now):
    due = int(book.nextFundingTime or 0)
    if not due or due > now or book.fundingRate is None:
        return book
    if book.netQty:
        amount = -book.netQty * book.terms.multiplier * book.mark * book.fundingRate
        line = dict(time=str(due),rate=str(book.fundingRate),mark=str(book.mark),
                    qty=book.terms.quantity(book.netQty),amount=str(amount))
        book = replace(book,balance=book.balance+amount,funding=book.funding+amount,
                       fundingHistory=(*book.fundingHistory,line))
    return replace(book,nextFundingTime="",lastFundingTime=str(due))


def process(engine, account, book, tick, row):
    """Mark events settle the prior rate, and never provide executable volume."""
    if tick.generation != book.generation or tick.sequence <= book.sequence or book.status not in (
            "waiting", "connected", "active"):
        return ChangeSet(book)
    if tick.sequence != book.sequence + 1:
        return engine.apply_status(book,"gap")
    now = int(row["exchangeTime"])
    book = settle(book,now)
    mark = D(row.get("markPrice") or book.mark or tick.price)
    check(mark.is_finite() and mark > 0, "无效标记价格")
    if row.get("fundingRate") is not None and row.get("nextFundingTime"):
        rate = D(row["fundingRate"])
        due = int(row["nextFundingTime"])
        check(rate.is_finite() and abs(rate) <= 1, "无效资金费率")
        if due > max(now,int(book.lastFundingTime or 0)) and due >= int(book.nextFundingTime or 0):
            book = replace(book,fundingRate=rate,nextFundingTime=str(due))
    book = replace(book,mark=mark)
    key = book.terms.contractInstrumentId
    updated = replace(account,books={**account.books,key:book})
    _, _, maintenance = margin(updated)
    if book.netQty and updated.equity <= maintenance:
        # Simplified cross-margin close at mark. No exchange liquidation or insurance fee.
        qty = abs(book.netQty)
        order = Order(uuid4().hex,"sell" if book.netQty>0 else "buy",qty,"market",None,0,
                      True,tick.received,key,qty,"filled")
        book, fill = _fill(book,order,qty,mark,tick.received,"liquidation")
        orders = tuple(_cancel(o) if o.remainingQty else o for o in book.orders)
        return ChangeSet(replace(book,sequence=tick.sequence,orders=(*orders,order)),(fill,))
    if row.get("type") == "mark":
        return ChangeSet(replace(book,sequence=tick.sequence))
    book = replace(book,lastPrice=tick.price)
    # Re-check after a gap, including fees and the slippage loss. Reductions still work.
    def funded(before, after, order):
        if order.reduceOnly or (before.netQty * after.netQty >= 0 and abs(after.netQty) <= abs(before.netQty)):
            return True
        other = updated.equity - updated.books[key].equity
        other_margin = sum(abs(b.netQty)*b.terms.multiplier*b.mark/b.leverage
                           for k,b in updated.books.items() if k != key)
        return other + after.equity >= other_margin + abs(after.netQty)*after.terms.multiplier*mark/after.leverage
    return engine.process_tick(book,tick,mark=mark,funded=funded)
