"""Globex US equity index futures only (MNQ/MES/NQ/ES), Chicago trade dates.

Reference: pandas_market_calendars 5.7.2, CME Globex Equity (2026-12-14),
https://pypi.org/project/pandas-market-calendars/5.7.2/ . CMES alone misses
Juneteenth, rounds Friday/Christmas Eve closes to noon and treats the
2025 national day of mourning as a full holiday. No runtime network calls.
Holiday calendar: https://www.cmegroup.com/trading-hours.html
"""
from datetime import date

FIRST = date(2024, 1, 1)
LAST = date(2027, 3, 19)
ZONE = "America/Chicago"
# Minutes since local midnight. Other dates inherit the CMES holiday schedule.
SPECIAL = {
    "2024-06-19": 720, "2024-11-29": 735, "2024-12-24": 735,
    "2025-01-09": 510, "2025-06-19": 720, "2025-11-28": 735, "2025-12-24": 735,
    "2026-01-19": 720, "2026-02-16": 720, "2026-04-03": 495, "2026-05-25": 720,
    "2026-06-19": 720, "2026-07-03": 720, "2026-09-07": 720, "2026-11-26": 720,
    "2026-11-27": 735, "2026-12-24": 735, "2027-01-18": 720, "2027-02-15": 720,
}
FINGERPRINT = ("globex-equity-v2", str(FIRST), str(LAST), *(f"{k}={v}" for k, v in SPECIAL.items()))


def schedule(base):
    import pandas as pd

    # Reindex keeps timezone-aware dtypes for empty break columns.
    frame = base.reindex(base.index.union(pd.to_datetime(list(SPECIAL))))
    days = frame.index
    frame["open"] = (days - pd.Timedelta(hours=7)).tz_localize(ZONE).tz_convert("UTC")
    frame["close"] = (days + pd.Timedelta(hours=16)).tz_localize(ZONE).tz_convert("UTC")
    # Keep CMES short sessions, then apply the product-specific exceptions.
    early = base["close"] < frame.loc[base.index, "close"]
    frame.loc[base.index[early], "close"] = base.loc[early, "close"]
    for day, minutes in SPECIAL.items():
        frame.loc[pd.Timestamp(day), "close"] = (pd.Timestamp(day, tz=ZONE) + pd.Timedelta(minutes=minutes)).tz_convert("UTC")
    return frame
