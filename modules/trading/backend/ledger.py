"""One serial writer, with an immutable after-image per demo/replay event."""
import json
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass, field, replace, asdict
from decimal import Decimal as D
from pydantic import TypeAdapter
from .models import State


@dataclass
class Account:
    sessionId: str
    mode: str
    clock: str = "0"
    owner: str = ""
    revision: int = 0
    books: dict[str, State] = field(default_factory=dict)
    scenario: str = ""
    cursor: int = 0
    paused: bool = False
    day: str = ""
    dayStart: D = D("50000")
    initial: D = D("50000")

    @property
    def balance(self):
        return self.initial + sum(b.balance for b in self.books.values())

    @property
    def equity(self):
        return self.balance + sum(b.unrealizedPnl for b in self.books.values())


ACCOUNT = TypeAdapter(Account)


def encode(value):
    return json.dumps(value, default=str, sort_keys=True, separators=(",", ":"))


@contextmanager
def transaction(db):
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.execute("COMMIT")
    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise


class LedgerStore:
    def __init__(self, path):
        self.db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self.db.executescript("""
        PRAGMA journal_mode=WAL;
        PRAGMA foreign_keys=ON;
        CREATE TABLE IF NOT EXISTS accounts(sid TEXT PRIMARY KEY, rev INTEGER, data BLOB);
        CREATE TABLE IF NOT EXISTS events(sid TEXT, rev INTEGER, at INTEGER, data BLOB, PRIMARY KEY(sid,rev));
        CREATE TABLE IF NOT EXISTS fills(sid TEXT, rev INTEGER, idx INTEGER, data TEXT, PRIMARY KEY(sid,rev,idx));
        CREATE TABLE IF NOT EXISTS requests(sid TEXT, id TEXT, rev INTEGER, payload TEXT, result TEXT, PRIMARY KEY(sid,id));
        CREATE TABLE IF NOT EXISTS snapshots(id TEXT PRIMARY KEY,sid TEXT,rev INTEGER,name TEXT,data BLOB);
        CREATE TABLE IF NOT EXISTS session_checkpoints(sid TEXT, instrument TEXT, code TEXT, gen INTEGER,
          seq INTEGER, PRIMARY KEY(sid,instrument,code));
        CREATE TABLE IF NOT EXISTS positions(sid TEXT, instrument TEXT, qty INTEGER, avg TEXT, PRIMARY KEY(sid,instrument));
        CREATE TABLE IF NOT EXISTS marks(sid TEXT, instrument TEXT, price TEXT, PRIMARY KEY(sid,instrument));
        CREATE TABLE IF NOT EXISTS orders(sid TEXT, id TEXT, data TEXT, PRIMARY KEY(sid,id));
        CREATE TABLE IF NOT EXISTS live_marks(sid TEXT, instrument TEXT, seq INTEGER,
          received INTEGER, price TEXT, revision INTEGER, PRIMARY KEY(sid,instrument));
        """)
        self._live_cache = None
        # WAL NORMAL on the mark-only writer keeps per-print atomicity and process
        # crash recovery. A machine power loss can discard the most recent marks.
        # Orders, fills, status changes and account snapshots retain FULL sync.
        self._marks = self.db
        if str(path) != ":memory:":
            self._marks = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
            self._marks.execute("PRAGMA synchronous=NORMAL")

    def close(self):
        if self._marks is not self.db:
            self._marks.close()
        self.db.close()

    def load(self, sid):
        if self._live_cache is not None and sid == self._live_cache.sessionId:
            return self._live_cache
        row = self.db.execute("SELECT data,rev FROM accounts WHERE sid=?", (sid,)).fetchone()
        if not row:
            raise ValueError("会话不存在")
        a = ACCOUNT.validate_json(row[0])
        if a.mode=="live_sim":
            books = a.books.copy()
            clock = int(a.clock)
            revision = row[1]
            for k,seq,received,price,rev in self.db.execute(
                    "SELECT instrument,seq,received,price,revision FROM live_marks WHERE sid=?", (sid,)):
                books[k] = replace(books[k],sequence=seq,received=received,mark=D(price),status="active")
                clock = max(clock,received)
                revision = max(revision,rev)
            a = replace(a,books=books,clock=str(clock),revision=revision)
        return a

    def fills(self, sid):
        return [dict(json.loads(data), fillId=f"{sid}:{rev}:{i}")
                for rev, i, data in self.db.execute("SELECT rev,idx,data FROM fills WHERE sid=? ORDER BY rev,idx", (sid,))]

    def receipt(self, sid, key, payload):
        row = self.db.execute("SELECT payload,result FROM requests WHERE sid=? AND id=?", (sid,key)).fetchone()
        if row:
            if row[0] != encode(payload):
                raise ValueError("相同请求号对应不同内容")
            return json.loads(row[1])

    def save(self, account, fills=(), receipt=None):
        with transaction(self.db):
            saved = self._write(account, fills, receipt)
        if saved.mode == "live_sim":
            self._live_cache = saved
        return saved

    def _write(self, a, fills=(), receipt=None):
        sid = a.sessionId
        sql = self.db.execute
        previous = sql("SELECT max(rev,coalesce((SELECT max(revision) FROM live_marks WHERE sid=?),0)) "
                       "FROM accounts WHERE sid=?", (sid,sid)).fetchone()
        if previous and previous[0] != a.revision:
            raise ValueError("账本版本已更新")
        rev = a.revision + 1
        a = replace(a, revision=rev)
        previous_books = self._live_cache.books if self._live_cache and a.mode=="live_sim" else {}
        if a.mode=="live_sim":
            self._live_cache = None
            sql("DELETE FROM live_marks WHERE sid=?",(sid,))
        data = ACCOUNT.dump_json(a, exclude={"books":{"__all__":{"lastTrade"}}} if a.mode=="live_sim" else None)
        sql("INSERT OR REPLACE INTO accounts VALUES (?,?,?)", (sid,rev,data))
        if a.mode != "live_sim":
            sql("INSERT INTO events VALUES (?,?,?,?)", (sid,rev,int(a.clock),data))
        for key,b in a.books.items():
            sql("INSERT OR REPLACE INTO session_checkpoints VALUES (?,?,?,?,?)",
                (sid,key,b.terms.contractId,b.generation,b.sequence))
            sql("INSERT OR REPLACE INTO positions VALUES (?,?,?,?)", (sid,key,b.netQty,str(b.average)))
            sql("INSERT OR REPLACE INTO marks VALUES (?,?,?)", (sid,key,str(b.mark)))
            previous_orders = previous_books[key].orders if key in previous_books else ()
            for index,o in enumerate(b.orders):
                if index<len(previous_orders) and previous_orders[index] is o:
                    continue
                sql("INSERT OR REPLACE INTO orders VALUES (?,?,?)", (sid,o.orderId,encode(asdict(o))))
        for i, f in enumerate(fills):
            sql("INSERT INTO fills VALUES (?,?,?,?)", (sid,rev,i,encode(asdict(f))))
        if receipt:
            rid, payload, result = receipt
            sql("INSERT INTO requests VALUES (?,?,?,?,?)", (sid,rid,rev,encode(payload),encode(result)))
        return a

    def apply_tick_atomic(self, session_id, tick, changes, *, account=None):
        if account and account.mode=="live_sim" and not changes.fills:
            key = changes.state.terms.contractInstrumentId
            old = self.load(session_id)
            b, previous = changes.state, old.books[key]
            if (tick.generation,tick.sequence) <= (previous.generation,previous.sequence):
                return old
            if (not b.terms.perpetual and account.day==old.day and b.orders==previous.orders and b.generation==previous.generation
                    and tick.contractId==b.terms.contractId and (b.generation,b.sequence)==(tick.generation,tick.sequence)):
                # Only the mark and checkpoint moved. Persist this delta atomically.
                # The next full account write folds every live delta into its snapshot.
                with transaction(self._marks):
                    sql = self._marks.execute
                    revision = sql("SELECT max(rev,coalesce((SELECT max(revision) FROM live_marks WHERE sid=?),0)) "
                                   "FROM accounts WHERE sid=?", (session_id,session_id)).fetchone()
                    if not revision or revision[0] != account.revision:
                        raise ValueError("账本版本已更新")
                    sql("INSERT OR REPLACE INTO live_marks VALUES (?,?,?,?,?,?)",
                        (session_id,key,b.sequence,b.received,str(b.mark),account.revision+1))
                    sql("UPDATE session_checkpoints SET seq=? WHERE sid=? AND instrument=? AND code=?",
                        (b.sequence,session_id,key,b.terms.contractId))
                    sql("UPDATE marks SET price=? WHERE sid=? AND instrument=?",(str(b.mark),session_id,key))
                self._live_cache = replace(account,revision=account.revision+1,
                      books={**account.books,key:b},clock=str(max(tick.received,int(account.clock))))
                return self._live_cache
        with transaction(self.db):
            old = self.load(session_id)
            b = changes.state
            key = b.terms.contractInstrumentId
            current = old.books[key]
            if (tick.generation, tick.sequence) <= (current.generation, current.sequence):
                return old
            if (b.generation,b.sequence) != (tick.generation,tick.sequence) or tick.contractId != b.terms.contractId:
                raise ValueError("逐笔水位不匹配")
            a = account or old
            updated = self._write(replace(a, books={**a.books,key:b},clock=str(max(tick.received,int(a.clock)))), changes.fills)
        if updated.mode=="live_sim":
            self._live_cache = updated
        return updated

    def apply_command_atomic(self, session_id, request_id, payload, changes):
        account, fills, result = changes
        if session_id != account.sessionId:
            raise ValueError("会话不匹配")
        return self.save(account, fills, (request_id, payload, result))

    def replay_verify(self, sid):
        a = self.load(sid)
        total = a.initial
        fills = self.fills(sid)
        quantities = {}
        for f in fills:
            quantities[f["orderId"]] = quantities.get(f["orderId"],0) + f["qty"]
        orders = dict(self.db.execute("SELECT id,data FROM orders WHERE sid=?", (sid,)))
        for b in a.books.values():
            for o in b.orders:
                saved = json.loads(orders.pop(o.orderId, "{}"))
                saved.setdefault("acceptedGeneration", None)
                saved.setdefault("acceptedSequence", None)
                if (quantities.pop(o.orderId,0) != o.filledQty or
                        o.qty != o.filledQty + o.remainingQty + o.cancelledQty or
                        encode(saved) != encode(asdict(o))):
                    raise ValueError("委托余量或成交不一致")
            maker = {o.orderId for o in b.orders if o.kind=="limit"}
            qty, avg, fees = 0, D(0), D(0)
            for f in fills:
                if f["contractId"] != b.terms.contractId:
                    continue
                q = f["qty"] * (1 if f["side"] == "buy" else -1)
                price = D(f["price"])
                fee = b.terms.fee(price,abs(q),f["orderId"] in maker)
                if D(f["fee"]) != fee:
                    raise ValueError("成交手续费不一致")
                fees += fee
                if qty*q < 0:
                    total += (price-avg)*min(abs(q),abs(qty))*(1 if qty>0 else -1)*b.terms.multiplier
                    if abs(q) >= abs(qty):
                        avg = price if q+qty else D(0)
                else:
                    avg = (avg*abs(qty)+price*abs(q))/abs(qty+q)
                qty += q
            if (qty,avg,fees) != (b.netQty,b.average,b.fees):
                raise ValueError("持仓或费用对账失败")
            funding = D(0)
            for line in b.fundingHistory:
                amount = -D(line["qty"]) * D(line["mark"]) * D(line["rate"])
                if amount != D(line["amount"]):
                    raise ValueError("资金费明细对账失败")
                funding += amount
            if funding != b.funding:
                raise ValueError("资金费对账失败")
            total += funding - fees
        if quantities or orders:
            raise ValueError("存在未关联委托或成交")
        if total != a.balance:
            raise ValueError("账户余额对账失败")
        return total
