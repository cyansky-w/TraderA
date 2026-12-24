from decimal import Decimal
from modules.trading.backend.models import State, Terms
from modules.trading.backend.ledger import Account
from modules.trading.backend.subscriptions import describe


def test_ns_timestamps_are_safe_for_json_consumers():
    ns = 1766413801000000001
    terms = Terms("MNQH2026", Decimal(".25"), Decimal(2), Decimal(".60"), "mnq")
    book = State(terms, received=ns)
    view = describe(Account("demo", "demo", books={"mnq": book}), [{"time": ns}])
    assert view["books"][0]["received"] == view["fills"][0]["time"] == str(ns)
