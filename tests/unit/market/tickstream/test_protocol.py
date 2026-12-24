import pytest

from modules.market.backend.sources.tickstream_protocol import tick_ns


def test_wire_units():
    assert tick_ns({"ts": 1700000000, "tsu": 1700000000123456}) == 1700000000123456000
    assert tick_ns({"ts": 1700000000}) == 1700000000000000000
    assert tick_ns({"ts": 1700000000123456}, history=True) == 1700000000123456000


@pytest.mark.parametrize("row", [
    {"ts": -1}, {"ts": 0}, {"ts": True}, {"ts": 5.0}, {"ts": 2**63},
    {"ts": 3, "tsu": 2000001}, {"ts": 2, "tsu": None}, {"ts": True, "tsu": 1000001}, {},
])
def test_bad_timestamp(row):
    with pytest.raises(ValueError):
        tick_ns(row)
