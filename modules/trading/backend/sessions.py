"""Single-writer account commands and time-bounded replay."""
import json
from collections import defaultdict
from dataclasses import replace, asdict, dataclass
from decimal import Decimal as D
from uuid import uuid4

from .ledger import LedgerStore, Account, ACCOUNT, encode, transaction
from .matching import MatchingEngine, check
from .models import State, Tick
from . import perpetual


@dataclass(frozen=True)
class Snapshot:
    snapshotId: str
    clock: str
    eventIndex: int


class Sessions:
    def __init__(self, path, *, crypto=False):
        self.prefix = "crypto_" if crypto else ""
        self.store = LedgerStore(path)
        self.engine = MatchingEngine()
        self.pending = defaultdict(dict)

    def close(self):
        self.store.close()

    def open(self, mode, sessionId=None, clock=None, owner=""):
        check(mode in ("demo","replay","live_sim"), "未知账户")
        if mode == "live_sim":
            sessionId = self.prefix + "live_sim"
        if sessionId and self.store.db.execute("SELECT 1 FROM accounts WHERE sid=?", (sessionId,)).fetchone():
            a = self.store.load(sessionId)
            check(a.mode == mode and a.owner == owner, "会话不匹配")
            return a
        check(not sessionId or mode == "live_sim" and sessionId == self.prefix + "live_sim", "会话不存在")
        return self.store.save(Account(sessionId or self.prefix + uuid4().hex, mode, str(int(clock or 0)), owner))

    def ensure(self, sid, terms):
        a = self.store.load(sid)
        key = terms.contractInstrumentId
        check(all(b.terms.perpetual == terms.perpetual for b in a.books.values()), "账户资产类型不匹配")
        if key in a.books:
            check(a.books[key].terms == terms, "合约条款已变化")
            return a
        return self.store.save(replace(a, books={**a.books,key:State(terms)}))

    def status(self, sid, key, status, gen=None, seq=None, review=None):
        a = self.store.load(sid)
        b = self.engine.apply_status(a.books[key], status, gen, seq).state
        if status == "contract_changed" and review is not None and b.status == "isolated":
            lo, hi = int(review.get("reviewFrom") or 0), int(review.get("reviewUntil") or 2**63)
            ids = [f["fillId"] for f in self.store.fills(sid)
                   if f["contractId"] == b.terms.contractId and lo <= int(f["time"]) < hi]
            b = replace(b, review=dict(start=str(lo), end=str(hi), fills=ids, qty=b.netQty,
                        mark=str(b.mark), realized=str(b.realizedPnl), unrealized=str(b.unrealizedPnl)))
        return self.store.save(replace(a,books={**a.books,key:b}))

    def tick(self, sid, row, day="", cursor=None):
        a = self.store.load(sid)
        key = row["contractInstrumentId"]
        b = a.books[key]
        if day and a.day != day:
            a = replace(a, day=day, dayStart=a.equity if a.day or a.scenario else a.initial)
        if cursor is not None:
            a = replace(a, cursor=cursor)
        at = int(row["exchangeTime"] if a.mode == "replay" else row["receivedAt"])
        tick = Tick(row["sequence"], D(row["price"]),
                    0 if row.get("type") == "mark" else perpetual.lots(b.terms,row["size"]), row["aggressorSide"],
                    at, row["generation"], row["contractId"], row.get("tradeId") or "")
        if a.mode == "replay" and (b.generation < tick.generation or b.status == "waiting"):
            check(b.status!="isolated","旧合约已隔离")
            b = replace(b,generation=tick.generation,sequence=tick.sequence-1,status="connected")
        if b.terms.perpetual:
            change = perpetual.process(self.engine,a,b,tick,row)
        else:
            check(row.get("type") != "mark", "期货账户不接受标记事件")
            change = self.engine.process_tick(b,tick)
        if change.state == b:
            return a
        if change.state.status == "gap":
            return self.status(sid,key,"gap")
        return self.store.apply_tick_atomic(sid,tick,change,account=a)

    def command(self, sid, rid, method, data, at=None, watermark=None):
        payload = dict(method=method,data=data)
        cached = self.store.receipt(sid,rid,payload)
        if cached is not None:
            return cached
        a = self.store.load(sid)
        key = data["contractInstrumentId"]
        b = a.books[key]
        check(data.get("contractId", b.terms.contractId) == b.terms.contractId, "合约不匹配")
        when = int(at if at is not None else a.clock)
        price = D(data["limitPrice"]) if data.get("limitPrice") is not None else None
        if method == "submit":
            if b.terms.perpetual:
                leverage = data.get("leverage",b.leverage)
                check(type(leverage) is int and 1 <= leverage <= 20, "杠杆范围为 1–20 倍")
                check(leverage == b.leverage or not (b.netQty or any(o.remainingQty for o in b.orders)),
                      "请先平仓并撤销挂单再更改杠杆")
                b = replace(b,leverage=leverage)
            else:
                check("leverage" not in data, "CME 模拟不接受杠杆设置")
            if data.get("positionId") and not data.get("reduceOnly"):
                check(data["positionId"] == key and data.get("expectedVersion") == b.version
                      and perpetual.lots(b.terms,data["qty"]) == abs(b.netQty)*2 and
                      (data["side"] == "sell") == (b.netQty > 0), "反手仓位已变化")
            check(not a.paused or data.get("reduceOnly"), "账户暂停")
            if data.get("reduceOnly"):
                check(data.get("positionId") == key and data.get("expectedVersion") == b.version, "仓位已变化")
            change = self.engine.submit_order(b,data["side"],perpetual.lots(b.terms,data["qty"]),data["kind"],price,
                                              data.get("reduceOnly",False),when,data.get("instrumentId",""),
                                              watermark=watermark)
        elif method == "amend":
            change = self.engine.amend_order(b,data["orderId"],perpetual.lots(b.terms,data["remainingQty"]),price,
                                             data["expectedVersion"],when,watermark)
        elif method == "cancel":
            change = self.engine.cancel_order(b,data["orderId"],data["expectedVersion"])
        elif method == "settle":
            check(data["expectedVersion"] == b.version and data["positionId"] == key, "仓位已变化")
            change = self.engine.settle_isolated_position(b,D(data["settlePrice"]),perpetual.lots(b.terms,data["qty"]),when)
        else:
            raise ValueError("未知操作")
        orders = change.state.orders
        o = next((o for o in orders if o.orderId == data.get("orderId")), orders[-1])
        result = json.loads(encode(perpetual.quantities(b.terms,o.public())))
        if method == "settle":
            fill = change.fills[0]
            result["fill"] = json.loads(encode(dict(asdict(fill),time=str(fill.time))))
        updated = replace(a,books={**a.books,key:change.state})
        if b.terms.perpetual:
            increased = method == "submit"
            if method == "amend":
                previous = next(old for old in b.orders if old.orderId == o.orderId)
                increased = o.remainingQty > previous.remainingQty or o.limitPrice != previous.limitPrice
            if increased:
                perpetual.check_margin(updated,change.state,o)
        self.store.apply_command_atomic(sid,rid,payload,(updated,change.fills,result))
        return result

    def retry_submit(self, sid):
        row = self.store.db.execute(
            "SELECT id,payload FROM requests WHERE sid=? AND json_extract(payload,'$.method')='submit' "
            "AND id NOT LIKE 'seed%' ORDER BY rev DESC LIMIT 1", (sid,)).fetchone()
        check(row, "本账户没有可重试的请求")
        return self.command(sid, row[0], "submit", json.loads(row[1])["data"])

    def feed_tick(self, sid, tick):
        a = self.store.load(sid)
        check(a.mode == "replay", "仅回放账户接受历史行情")
        b = a.books[tick["contractInstrumentId"]]
        check(b.terms.contractId == tick["contractId"], "合约不匹配")
        seq = tick["generation"],tick["sequence"]
        token = tick["contractInstrumentId"], *seq
        if token in self.pending[sid] or seq <= (b.generation,b.sequence):
            return "duplicate"
        check(int(tick["exchangeTime"]) >= int(a.clock), "late tick")
        self.pending[sid][token] = tick
        return "queued"

    def advance_to(self, sid, at):
        a = self.store.load(sid)
        check(a.mode == "replay" and int(at) >= int(a.clock), "clock may only move forward")
        queue = self.pending[sid]
        for k,r in sorted(queue.items(), key=lambda p:int(p[1]["exchangeTime"])):
            if int(r["exchangeTime"]) > int(at):
                break
            a = self.tick(sid,r,r.get("day",""))
            check(a.books[k[0]].status != "gap", "gap")
            del queue[k]
        books = {k:perpetual.settle(b,int(at)) if b.terms.perpetual else b for k,b in a.books.items()}
        return self.store.save(replace(a,clock=str(at),books=books))

    def snapshot(self, sid, name, owner=None):
        a = self.store.load(sid)
        check(a.mode != "live_sim", "不能覆盖实时模拟账本")
        if owner is not None:
            check(not a.owner or a.owner==owner, "会话不匹配")
            a = replace(a,owner=owner)
        token = self.prefix + uuid4().hex
        with transaction(self.store.db):
            self.store.db.execute("INSERT INTO snapshots VALUES (?,?,?,?,?)",
                                  (token,sid,a.revision,name,ACCOUNT.dump_json(a)))
        return Snapshot(token,a.clock,a.revision)

    def _duplicate(self, a, at, owner=None):
        check(a.mode != "live_sim", "实时模拟不可复制")
        check(owner is None or not a.owner or a.owner==owner, "会话不匹配")
        new = self.prefix + uuid4().hex
        with transaction(self.store.db):
            for table, fields in (("requests","id,rev,payload,result"),("fills","rev,idx,data"),
                                  ("events","rev,at,data")):
                self.store.db.execute(f"INSERT INTO {table} SELECT ?,{fields} FROM {table} WHERE sid=? AND rev<=?",
                                      (new,a.sessionId,a.revision))
            return self.store._write(replace(a, sessionId=new, clock=str(at), mode="replay",
                                             owner=owner or a.owner, scenario="", cursor=0, paused=False))

    def branch(self, sid, at, owner=None):
        a = self.store.load(sid)
        check(int(at) <= int(a.clock), "future branch")
        row = self.store.db.execute("SELECT data FROM events WHERE sid=? AND at<=? ORDER BY rev DESC LIMIT 1",
                                    (sid,int(at))).fetchone()
        check(row, "无历史快照")
        return self._duplicate(replace(ACCOUNT.validate_json(row[0]),sessionId=sid), at, owner)

    def restore(self, snapshotId, owner=None):
        row = self.store.db.execute("SELECT data FROM snapshots WHERE id=?", (snapshotId,)).fetchone()
        check(row, "快照不存在")
        a = ACCOUNT.validate_json(row[0])
        check(owner is None or a.owner == owner, "快照不属于本会话")
        return self._duplicate(a,a.clock,owner)
