def tick_ns(row, *, history=False):
    """REST ts is microseconds. A stream ts is seconds, tsu is microseconds."""
    micro = history or "tsu" in row
    raw = row.get("ts" if history or not micro else "tsu")
    if type(raw) is not int or raw <= 0:
        raise ValueError("invalid tick timestamp")
    if not history and micro and "ts" in row:
        if type(row["ts"]) is not int or raw // 10**6 != row["ts"]:
            raise ValueError("inconsistent tick timestamp")
    value = raw * (1000 if micro else 10**9)
    if value >= 2**63:
        raise ValueError("tick timestamp outside range")
    return value
