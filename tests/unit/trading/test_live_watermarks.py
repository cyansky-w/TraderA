import json
from decimal import Decimal as D

from modules.trading.backend.models import Terms
from modules.trading.backend.sessions import Sessions


def test_requeue_and_old_ledger(tmp_path):
    s = Sessions(tmp_path/"db")
    sid = s.open("live_sim").sessionId
    s.ensure(sid,Terms("MNQH2027",D(".25"),D(2),D(".6"),"m","MNQ",sourceId="tickstream"))
    s.status(sid,"m","active",4,7)
    body = dict(contractInstrumentId="m",side="buy",qty="3",kind="limit",limitPrice="100")
    old = s.command(sid,"a","submit",body,at=101)
    db = s.store.db
    doc = json.loads(db.execute("SELECT data FROM accounts").fetchone()[0])
    order = doc["books"]["m"]["orders"][0]
    for k in ("acceptedGeneration","acceptedSequence"):
        order.pop(k)
    db.execute("UPDATE accounts SET data=?",(json.dumps(doc),))
    db.execute("UPDATE orders SET data=?",(json.dumps(order),))
    s.close()
    s = Sessions(tmp_path/"db")
    assert s.store.replay_verify(sid) == 50000
    for i,(qty,price,expected) in enumerate([(4,"100",8),(3,"100",8),(3,"101",10)]):
        cmd = dict(contractInstrumentId="m",orderId=old["orderId"],expectedVersion=i+1,
                   remainingQty=qty,limitPrice=price)
        s.command(sid,str(i),"amend",cmd,at=102+i,watermark=(4,8+i))
        assert s.store.load(sid).books["m"].orders[0].acceptedSequence == expected
    s.close()


def test_mark_delta_rollback_restart_and_fold(tmp_path):
    import sqlite3
    import pytest
    s = Sessions(tmp_path/"db")
    sid = s.open("live_sim").sessionId
    s.ensure(sid,Terms("MNQH2027",D(".25"),D(2),D(".6"),"m","MNQ",sourceId="tickstream"))
    s.status(sid,"m","connected",4,0)
    def tick(seq):
        return s.tick(sid,dict(contractInstrumentId="m",contractId="MNQH2027",generation=4,
                     sequence=seq,receivedAt=str(101+seq),price="100",size="1",aggressorSide="buy"))
    before = tick(1)
    s.store.db.execute("CREATE TRIGGER fail_mark BEFORE UPDATE ON marks BEGIN SELECT RAISE(FAIL,'disk'); END")
    with pytest.raises(sqlite3.Error):
        tick(2)
    assert s.store.load(sid)==before
    s.close()
    s = Sessions(tmp_path/"db")
    assert s.store.load(sid).revision==before.revision
    assert tick(1).books["m"].sequence==1
    s.store.db.execute("DROP TRIGGER fail_mark")
    assert tick(2).revision==before.revision+1
    s.status(sid,"m","disconnected")
    assert not s.store.db.execute("SELECT * FROM live_marks").fetchall()
    s.close()
    s = Sessions(tmp_path/"db")
    b = s.store.load(sid).books["m"]
    assert (b.sequence,b.status,b.received,b.mark)==(2,"disconnected",103,D(100))
    s.close()


def test_late_month_audit_survives_restart(tmp_path):
    from scripts.acceptance.p06_tickstream import setup_account, T
    s = setup_account(tmp_path/"db")
    b = s.status("live_sim","m","contract_changed",4,8,
                 dict(reviewFrom=str(T),reviewUntil=str(T+20))).books["m"]
    assert b.status=="isolated" and len(b.review["fills"])==1
    s.close()
    s = Sessions(tmp_path/"db")
    old = s.store.load("live_sim").books["m"]
    assert old.review==b.review and old.netQty==1
    row = dict(contractInstrumentId="m",contractId="MNQH2027",generation=4,
               sequence=9,receivedAt=str(T+30),price="90",size="1",aggressorSide="sell")
    assert s.tick("live_sim",row).books["m"]==old
    assert s.store.replay_verify("live_sim")==D("49999.40")
    s.close()
