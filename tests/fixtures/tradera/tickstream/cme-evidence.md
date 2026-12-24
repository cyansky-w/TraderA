# CME 股指期货时段核对

2026-12-24 在 Windows Python 3.13 读取 [pandas_market_calendars 5.7.2](https://pypi.org/project/pandas-market-calendars/5.7.2/) 的 CME Globex Equity，日期范围 2026-01-01 至 2027-03-19。以 America/Chicago 表示交易日，前日 17 点开市，正常 16 点收盘。

- 2026 年元旦、圣诞节及 2027 年元旦休市。2026 年 4 月 3 日 08:15 收盘，11 月 27 日与 12 月 24 日 12:15 收盘。
- 2026 年 1 月 19、2 月 16、5 月 25、6 月 19、7 月 3、9 月 7、11 月 26 和 2027 年 1 月 18、2 月 15 日中午收盘。
- 参考 [交易时段](https://www.cmegroup.com/trading-hours.html) 与 [股指合约到期日历](https://www.cmegroup.com/tools-information/calendars/expiration-calendar.html)。官网拒绝自动读取，交易所一手复核待完成。使用有限季度日期表，按现金市场开市时刻 08:30 CT 和节假日检查，2026 年 6 月 19 日现金休市，按前一交易日。最近 Z2026、H2027 分别取 12 月 18 日、3 月 19 日。不得将表外月份外推为已验证。
- 最后交易日前 10 个交易日仅作为提高轮询频率的本地风险窗口。实际换月依赖供应商 contractSince 或首次可证实的当前快照。
