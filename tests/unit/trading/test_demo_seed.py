import json
from pathlib import Path

def test_named_ticks_and_expected_balance():
    root = Path("tests/fixtures/tradera")
    demo = root / "trading_demo"
    meta = json.loads((demo / "manifest.json").read_text(encoding="utf-8"))
    cases = json.loads((demo / "scenarios.json").read_text(encoding="utf-8"))
    rows = [json.loads(s) for s in (root / "futures_fixture/trades.jsonl").read_text().splitlines()]
    by_id = {r["id"]: r for r in rows}
    keys = cases["single_step_market"]["tradeIds"]
    assert keys == ["mnq-1", "mnq-2", "mnq-3"]
    assert [by_id[k]["price"] for k in keys] == ["21000", "21001", "21002"]
    assert {by_id[k]["contractId"] for k in keys} == {"MNQH2026"}
    assert meta["initialBalance"] == "50000.00"
    assert cases["single_step_market"]["finalBalance"] == "50018.80"

    expected = {"single_step_market", "limit_partial_and_cancel", "multi_order_allocation",
                "degraded_states", "contract_roll", "lifecycle", "write_failure", "duplicate_request"}
    assert expected <= cases.keys()
    for name in expected:
        case = cases[name]
        assert case["startSnapshot"] in cases["named_snapshots"]
        assert case["steps"]
        for step in case["steps"]:
            if "tradeId" in step:
                assert step["tradeId"] in by_id
    assert len(by_id) == len(rows)
    assert cases["contract_roll"]["steps"][-1]["tradeId"] == "MNQ-538"
