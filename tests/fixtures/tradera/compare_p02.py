from decimal import Decimal

def compare(expected, actual, source):
    if not expected or len(expected) != len(actual):
        raise ValueError(f"{source} rows {len(actual)} expected {len(expected)}")
    fields = ("openNs", "closeNs", "open", "high", "low", "close", "volume")
    previous = -1
    for left, right in zip(expected, actual, strict=True):
        if len(left) != 7 or len(right) != 7 or int(right[0]) <= previous:
            raise ValueError(f"{source} invalid row {right}")
        previous = int(right[0])
        for field, a, b in zip(fields, left, right, strict=True):
            if Decimal(str(a)) != Decimal(str(b)):
                raise ValueError(f"{source} {left[0]} {field} {b} expected {a}")
