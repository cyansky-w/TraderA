from datetime import date

import numpy as np

from modules.market.backend import calendars


def test_cme_uses_chicago_time_and_trading_day_start():
    assert calendars.timezone("CME") == "America/Chicago"
    assert calendars.day_start("CME") == "17:00"
    # 2025-12-14 23:00 UTC = 2025-12-14 17:00 CST，属于 2025-12-15 交易日
    sun_open = 1765753200000000000
    assert calendars.trading_day_iso("CME", sun_open) == "2025-12-15"
    assert str(calendars.trading_day("CME", np.array([sun_open], dtype=np.int64))[0]) == "2025-12-15"


def test_cme_session_in_winter_and_summer_uses_dst():
    winter_resp = calendars.sessions("CME", date(2025, 12, 15), date(2025, 12, 15))
    assert winter_resp["dayStart"] == "17:00"
    winter = winter_resp["sessions"][0]
    assert winter["open"] == "1765753200000000000"   # 2025-12-14 23:00 UTC = 17:00 CST
    assert winter["close"] == "1765836000000000000"  # 2025-12-15 22:00 UTC = 16:00 CST
    summer = calendars.sessions("CME", date(2025, 6, 16), date(2025, 6, 16))["sessions"][0]
    assert summer["open"] == "1750024800000000000"   # 2025-06-15 22:00 UTC = 17:00 CDT
    assert summer["close"] == "1750107600000000000"  # 2025-06-16 21:00 UTC = 16:00 CDT


def test_cme_has_no_weekend_or_maintenance_bars_and_1d_starts_at_17_ct():
    start = 1765753200000000000
    end = start + 2 * 24 * 3600 * 10**9
    result = calendars.bar_times("CME", "1m", "regular", start, end, None, 10000)
    opens = [int(value) for value in result["open"]]
    assert opens
    # 2025-12-14 23:00 UTC 开盘，2025-12-15 22:00 UTC 收盘；22:00–23:00 UTC 是维护窗口。
    assert all(not (1765836000000000000 <= value < 1765839600000000000) for value in opens)
    daily = calendars.bar_times("CME", "1d", "regular", start, end, None, 10)
    assert daily["open"][0] == "1765753200000000000"
    assert daily["close"][0] == "1765836000000000000"


def test_cme_short_day_holiday_and_weekend():
    page = calendars.sessions("CME", date(2025, 12, 24), date(2025, 12, 28))
    assert page["evidence"] == "verified"
    assert [s["date"] for s in page["sessions"]] == ["2025-12-24", "2025-12-26"]
    short, normal = page["sessions"]
    assert short["short"] and not normal["short"]
    assert int(short["close"]) - int(short["open"]) < 23 * 3600 * 10**9
    opens, closes = calendars.bar_grid("CME", "30m", int(short["open"]), int(normal["open"]))
    assert len(opens) and closes[-1] == int(short["close"])

def test_cme_date_includes_sunday_evening():
    from modules.market.backend.public_identity import instant
    assert instant("2025-12-15", "CME") == 1765753200000000000
    assert instant("2025-12-15", "CME", inclusive_end=True) == 1765839600000000000
    assert calendars.trading_day_iso("CME", 1765753199999999999) == "2025-12-14"


def test_dst_weekends_and_short_sessions():
    from datetime import datetime
    def ns(t):
        return int(datetime.fromisoformat(t+"Z").timestamp())*10**9
    for close, opening in [("2025-03-07T22:00","2025-03-09T22:00"),("2025-10-31T21:00","2025-11-02T23:00")]:
        o, c = calendars.bar_grid("CME","1m",ns(close)-60*10**9,ns(opening)+1)
        assert list(o)==[ns(close)-60*10**9,ns(opening)]
        assert c[0]==ns(close)
    assert calendars.sessions("CME", date(2025,12,24),date(2025,12,24))["sessions"][0]["close"]==str(ns("2025-12-24T18:15"))
    assert calendars.sessions("CME",date(2023,1,1),date(2023,1,2))["evidence"]=="unknown"
    assert calendars.bar_times("CME","1m","regular",ns("2023-01-03T00:00"),ns("2023-01-03T01:00"),None,10)["evidence"]=="unknown"


def test_cme_daily_weekly_boundaries():
    days = np.array(["2025-12-15","2025-12-16"],dtype="datetime64[D]")
    opens, closes = calendars.daily_times("CME",days)
    assert opens.tolist()==[1765753200000000000,1765839600000000000]
    assert closes[0]==1765836000000000000
    assert calendars.period_starts("CME","1w",opens).tolist()==[int(opens[0])]*2
    assert calendars.period_end("CME","1w",int(opens[0]))==int(closes[0])+4*calendars.DAY_NS
