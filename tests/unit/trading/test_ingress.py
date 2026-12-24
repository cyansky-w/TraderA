from modules.trading.backend.ingress import Ingress

def test_backlog_invalidates_only_one_contract():
    a, b = [Ingress(capacity=1, max_age_ns=100) for _ in range(2)]
    for stream in (a, b):
        stream.connect(generation=1, watermark=0)
        assert stream.offer(generation=1, sequence=1, received_ns=10, now_ns=11)
    assert not a.offer(generation=1, sequence=2, received_ns=11, now_ns=12)
    assert a.status == "overflow" and a.depth == 0
    assert b.depth == 1
    a.connect(generation=2, watermark=0)
    assert not a.offer(generation=1, sequence=3, received_ns=12, now_ns=13)
    assert not a.offer(generation=2, sequence=1, received_ns=12, now_ns=113)
    assert a.status == "stale"
