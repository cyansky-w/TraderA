from modules.chart.backend.selection import SelectionStore

def test_other_panel_cannot_clear_selection():
    s = SelectionStore()
    assert s.current("w")["chartId"] is None
    s.select("w", "p1", "m1", 1, "c1", "i1", "NQ", "1m")
    s.select("w", "p2", "m2", 2, "c2", "i2", "MNQ", "5m")
    s.clear("w", "p1", "m1", 3)
    assert s.current("w")["instrumentId"] == "i2"
    assert s.current("other")["instrumentId"] is None
