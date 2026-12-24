import sqlite3
import pytest
from modules.trading.backend.ledger import transaction

def test_second_insert_rolls_back_first(tmp_path):
    db = sqlite3.connect(tmp_path / "ledger.db", isolation_level=None)
    db.execute("CREATE TABLE fills(id INTEGER PRIMARY KEY)")
    with pytest.raises(sqlite3.IntegrityError):
        with transaction(db):
            db.execute("INSERT INTO fills VALUES (1)")
            db.execute("INSERT INTO fills VALUES (1)")
    assert db.execute("SELECT COUNT(*) FROM fills").fetchone()[0] == 0
    db.close()

def test_failure_between_fills_and_restart(tmp_path):
    from modules.trading.backend.ledger import LedgerStore, Account
    from modules.trading.backend.matching import MatchingEngine
    from modules.trading.backend.models import State, Terms, Tick
    from decimal import Decimal as D
    store = LedgerStore(tmp_path/"db")
    a = Account("a", "demo")
    engine = MatchingEngine()
    book = State.ready(Terms("MNQ",D(".25"),D(2),D(".6"),"m"))
    for _ in range(2):
        book = engine.submit_order(book, "buy", 2, "limit", D(21000)).state
    a.books["m"] = book
    a = store.save(a)
    tick = Tick.at(book, 1, "20999.75", 3, "sell")
    change = engine.process_tick(book, tick)
    store.db.execute("CREATE TRIGGER fail BEFORE INSERT ON fills WHEN NEW.idx=1 BEGIN SELECT RAISE(ABORT,'disk'); END")
    with pytest.raises(sqlite3.IntegrityError):
        store.apply_tick_atomic("a", tick, change)
    assert store.load("a") == a and store.fills("a") == []
    store.db.execute("DROP TRIGGER fail")
    store.close()
    store = LedgerStore(tmp_path/"db")
    for _ in range(2):
        store.apply_tick_atomic("a", tick, change)
    assert [r["qty"] for r in store.fills("a")] == [2,1]
    assert store.replay_verify("a") == D("49998.2")
    store.close()


def test_deferred_commit_failure_rolls_back(tmp_path):
    db = sqlite3.connect(tmp_path/"db",isolation_level=None)
    db.executescript("""
      PRAGMA foreign_keys=ON;
      CREATE TABLE orders(id INTEGER PRIMARY KEY);
      CREATE TABLE fills(id INTEGER REFERENCES orders(id) DEFERRABLE INITIALLY DEFERRED);
    """)
    with pytest.raises(sqlite3.IntegrityError):
        with transaction(db):
            db.execute("INSERT INTO fills VALUES (1)")
            assert db.execute("SELECT COUNT(*) FROM fills").fetchone()[0]==1
    assert not db.in_transaction and db.execute("SELECT COUNT(*) FROM fills").fetchone()[0]==0
    db.close()
