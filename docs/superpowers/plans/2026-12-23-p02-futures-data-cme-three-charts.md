# P02 期货数据、CME 日历与三图 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**验收状态**　[阶段通过](../../acceptance/P02/20261223-230819/report.md)。实际修复、环境限制和早期失败批次见报告。

**Goal:** 建立可离线复现的期货样例数据源、CME 日历、期货合约条款和三图布局，使 Chart、Quant Notebook 与 Signal 读取同一区间并得到一致结果。

**Architecture:** Market 负责 CME 日历、期货合约条款和 `futures_fixture` 本地数据源；Chart 复用现有 `3l` 排列与 `layoutSync`，并增加可由上层指定的三图初始状态；Quant 继续通过 Market 的公开读取接口工作。P02 不引入 Trading、Review 或实时行情依赖。

**Tech Stack:** Python 3.13、exchange_calendars、numpy、pytest；React、TypeScript、Dockview、Lightweight Charts、vitest。

**Spec:** `docs/superpowers/plans/2026-12-23-tradera-workspaces.md`（第 2.3 节、第 7.2 节 F 数据约定、第 8 节 P02）

## Global Constraints

- 前置阶段仅依赖 P01 和当前仓库已交付的能力。不依赖 Trading、Review、Tick-Stream 实时源。
- `futures_fixture` 只读取 `<TALYX_DATA_DIR>/modules/market/futures_fixture/` 中的固定种子，不访问网络。普通目录无样例时不注册该源。
- CME 交易日、维护窗口、节假日和夏令时以 `America/Chicago` 为准；`calendar.sessions`、`bar_times` 和 K 线时间边界使用同一日历。
- 三图使用单个 Chart 面板的 `3l` 排列；品种和十字线联动，周期独立；不另造第二套三图机制。
- 不宣称 P02 已支持 CME 策略成交；P02 只交付数据、日历、合约条款、三图和读取验证。
- 每项先写失败测试，再实现，再运行治理、契约和前端检查；修改公开模型后运行 `scripts/contracts/generate.py` 并提交生成文件。

## Review Focus

- 夏令时切换：同一交易日的 17:00 CT 开盘和 16:00 CT 收盘在 UTC 上随 DST 改变，不能出现一小时偏移或重复/缺失 K 线。
- 每日维护与周末：16:00–17:00 CT 不产生 K 线；周五收盘到周日开盘之间没有周六交易时段。
- 节假日提前收市：提前收市的交易日必须在收市时刻停止生成 K 线，不能按普通 16:00 CT 收盘。
- 逐笔乱序和相同逐笔：乱序输入按时间排序；相同时间、价格、数量和方向的两笔逐笔都要计入成交量，不能按去重丢掉。
- 连续品种与具体合约：搜索返回连续品种，合约目录和条款返回具体合约；乘数、最小跳动、每跳价值、手续费、到期和日历不能串用。
- 三图持久化：切到 MES 时三图品种联动，只改右上周期不影响另外两图；保存重开后保持 `3l`、周期和活动图。

## 文件与任务分工

| 任务 | 主要改动 | 验证 |
| --- | --- | --- |
| 0 | 冻结 W、准备 P01 v6 单图存档 | 两组策略、可重开的独立测试目录 |
| 1 | Market 日历、日期解析、股指例外表 | 日内、隔夜、假日、跨周和 Quant 日期窗口 |
| 2 | F 种子、源注册、目录、历史、合约条款与公开模型 | 真实 Market 冷启动、写库重读、换月及契约检查 |
| 3 | Market 搜索行、合约详情和中文文案 | 详情与开图区分，异步切换不串品种 |
| 4 | 现有看盘预设、Chart 初始化、恢复与同步 | 普通环境、F、失败重试和 P01 存档 |
| 5 | Notebook、Signal 与 Chart 四路读取对账 | 原始时间、OHLCV、交易日和 W 回归 |
| 6 | 独立 Host 与前端验收、报告、截图、契约快照 | 七张必拍图和逐项证据 |

所有路径相对仓库根目录。任务提交命令在对应测试通过后执行，只暂存本任务文件。P02 计划可执行，功能尚未验收。

---

### Task 0: 记录 P02 前的 W 基线

**Files:**
- Create: `docs/acceptance/P02/baseline/before.json`
- Verify: `tests/fixtures/tradera/run_w.py`、`tests/unit/test_quant_b2_strategy_engine.py`

**Interfaces:**
- Consumes: P01 已有的 `tests/fixtures/tradera/manifest.json` 与 `run_w.py`。
- Produces: 当前版本的 `before.json`，字段与 P01 基线一致。

- [x] **Step 1: 记录基线**

在修改 Market/Chart 代码前，运行 `run_w.py`（内部会执行 `pytest tests/unit/test_quant_b2_strategy_engine.py -q -o addopts=` 并复跑 W 股票、加密资产代表性策略），写入 `docs/acceptance/P02/baseline/before.json`：

```powershell
$base = 'docs/acceptance/P02/baseline'
New-Item -ItemType Directory -Path $base -Force | Out-Null
if (Test-Path "$base/before.json") { throw '已有基线，请先核对版本，禁止覆盖' }
$w = & .\.venv\Scripts\python.exe -B tests/fixtures/tradera/run_w.py
if ($LASTEXITCODE -ne 0 -or ($w | ConvertFrom-Json).strategies.Count -ne 2) { throw 'W 基线生成失败' }
$w | Set-Content -Encoding utf8 "$base/before.json"
```

记录基线 commit 和工作树清单。按 [P01 已通过报告](../../acceptance/P01/20261223-180527/report.md) 的启动方法，在独立目录 `output/p02/legacy` 保存名为“P01 · 单图”的看盘工作区，记录图表 ID、周期和分隔位置。关闭该测试实例，保留完整目录给任务 6，不需要安装 P01 Demo。基线已存在时只复用核对通过的同版文件。

- [x] **Step 2: 提交基线**

```bash
git add docs/acceptance/P02/baseline/before.json
git commit -m "docs: record P02 W baseline before changes"
```

---

### Task 1: CME 日历

**Files:**
- Modify: `modules/market/backend/calendars.py`、`modules/market/backend/public_identity.py`
- Create: `modules/market/backend/cme_equity.py`（已核定覆盖范围、特别开收市和依据）
- Test: `tests/unit/market/test_cme_calendar.py`

**Interfaces:**
- Consumes: 本机 `exchange_calendars` 的 `CMES` 基础日程和 [CME Globex 产品节假日表](https://www.cmegroup.com/trading-hours.html)。
- Produces:
  - `calendars.timezone("CME") == "America/Chicago"`
  - `calendars.day_start("CME") == "17:00"`
  - `calendars.trading_day("CME", times)` / `calendars.trading_day_iso("CME", ns)` 按 17:00 CT 切日（周日 17:00–23:59 CT 归属周一交易日）。
  - `calendars.sessions("CME", start, end)` 返回交易日、开盘、收盘时间及 `dayStart: "17:00"`。
  - `calendars.bar_times("CME", timeframe, "regular", start, end, after, limit)` 不包含维护窗口和周末，且日线 `open` 对齐交易日开盘（17:00 CT）。

- [x] **Step 1: 写失败测试**

创建 `tests/unit/market/test_cme_calendar.py`：

```python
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
```

- [x] **Step 2: 运行测试确认失败**

Run: `& .\.venv\Scripts\python.exe -B -m pytest tests/unit/market/test_cme_calendar.py -q -o addopts=`

Expected: FAIL，`CME` 日历尚不存在或仍按 24 小时/未知日历处理。

- [x] **Step 3: 实现 CME 日历**

- 将 `CME` 加入 `EXCHANGES`、`_KNOWN_TIMEZONES`。保留对外 ID，只有 `_exchange` 映射到 `CMES`。普通日使用前一自然日 17:00 至交易日 16:00 CT。以 Chicago 当地时间构造两端后再转 UTC，不用常数偏移。保留日历中实际的停盘区间。
- 在 `cme_equity.py` 记录核定年份、来源链接、发布日期、产品组及逐日例外。按股指期货公告覆盖通用表的休市、特殊开盘、提前收市和临时停盘。不能仅靠 `min(CMES.close, 16:00)` 判定提前收市。至少核定 2024、2025 全年及 2026 年 1 月，覆盖 Quant 分钟研究向前 365 天及 Signal 向后 35 天的窗口。按实际请求扩展核定范围，证据不足的区间在 `sessions` 和 `bar_times` 均返回 `unknown`，不得放宽 Quant 的验证。
- `_bundle` 先应用修正再计算 `regular_length`，普通时长 23 小时，常规收盘偏移为 16 小时。缓存的 `midnights` 保持本地零点语义。把规则版本和例外表摘要加入 `_fingerprint`，测试冷构建、缓存重读和旧缓存失效。
- `day_start("CME")` 返回 `"17:00"`，标量、向量分别调用 `calendar_cache.trading_day_iso_zoneinfo` 和 `trading_day_zoneinfo`，指定 `cutoff_sec=17*3600`。日期边界新增下列函数，`public_identity.instant` 的日期分支用它替换 `local_midnight`，保留日期终点先加一天的逻辑。

```python
def date_starts(calendar_id: str, days: np.ndarray) -> np.ndarray:
    if canonical(calendar_id) == "CME":
        return _rule_day_starts({"timezone": "America/Chicago", "day_start": "17:00"}, days)
    return local_midnight(calendar_id, days)
```

- `sessions` 返回 `mode="exchange"`、`dayStart="17:00"` 和真实覆盖区间。内部返回纳秒字符串，公开 `market.calendar.sessions` 延用 ISO 时刻和分页。日内 `bar_grid` 按有效时段切分并截短尾柱。CME 的 `daily_times`、日线网格取该交易日实际开收盘。周、月及多日的 `period_starts/period_ends` 先按交易日标签分组，再取该组首个实际开盘和末个实际收盘，跨假日不可由首个开盘日期直接加一周推导终点。验证 `bars.aggregate` 和直接生成的网格相等。

- [x] **Step 4: 补齐跨日和节假日断言**

```python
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
```

另测春季 3 月 7 日收盘 22:00Z 到 3 月 9 日开盘 22:00Z、秋季 10 月 31 日收盘 21:00Z 到 11 月 2 日开盘 23:00Z（均为 2025 年），中间无柱，开盘归周一。任务 2 用 F 中独立核定的精确假日时刻再断言一次。任务 1 可独立运行，无需提前创建 F。

- [x] **Step 5: 运行测试确认通过**

Run: `& .\.venv\Scripts\python.exe -B -m pytest tests/unit/market/test_cme_calendar.py -q -o addopts=`

Expected: PASS。

- [x] **Step 6: 提交**

```bash
git add modules/market/backend/calendars.py modules/market/backend/public_identity.py modules/market/backend/cme_equity.py tests/unit/market/test_cme_calendar.py
git commit -m "feat: add CME futures calendar"
```

---

### Task 2: 期货样例数据源与合约条款

**Files:**
- Create: `tests/fixtures/tradera/futures_fixture/manifest.json`
- Create: `tests/fixtures/tradera/futures_fixture/trades.jsonl`
- Create: `modules/market/backend/sources/futures_fixture.py`
- Modify: `modules/market/backend/app.py`、`data.py`、`public_inputs.py`、`public_actions.py`、`entry.py`、`models/actions.py`、`terms.py`（后六项同属 Market backend）。
- Verify: `modules/market/backend/instruments.py`、`routing.py`、`store.py`、`public_results.py`，沿用已有目录、路由和存储。
- Generate: `modules/market/public/contract.json`、`modules/market/public/python/client.py`、`modules/market/public/ts/types.tsx`。
- Test: `tests/unit/market/test_futures_fixture.py`

**接口**　按 `sources/base.py` 实现 `Source`。公开调用 `market.instruments.search`、`market.instruments.get`、`market.instruments.terms`、`market.read_series`，保留原有股票和加密资产请求。内部时间窗均为左闭右开，公开 `read_series` 用排他 `before`，传包含式 `end` 则使用上界减 1 纳秒。展示和计算避免 JS Number 接收纳秒。

- [x] **Step 1: 创建 F 固定样例**

在 `tests/fixtures/tradera/futures_fixture/manifest.json` 写入四品种、合约、条款和预期值。`trades.jsonl` 每条逐笔带唯一 `id`（避免经 `SeriesStore._dedupe_ticks()` 落盘时把同时间戳且 `(price, size, side)` 相同的独立逐笔误去重），至少包含：

```jsonl
{"id":"mnq-1","symbol":"MNQ","contractId":"MNQH2026","time":1766413801000000000,"price":"21000","size":4,"side":1}
{"id":"mnq-2","symbol":"MNQ","contractId":"MNQH2026","time":1766413859000000000,"price":"21001","size":2,"side":1}
{"id":"mnq-3","symbol":"MNQ","contractId":"MNQH2026","time":1766413860000000000,"price":"21002","size":3,"side":-1}
```

三笔均为 2025-12-22 UTC。首个 5m 只含这三笔，14:35:00Z 放入下一个区间的边界对照。在 12 月 15–23 日的各交易日给四个品种提供同步且价格走势不同的成交（每个正常交易日至少 60 根有成交的 5m 柱），让 1m、5m、15m、30m 均有多根已收盘柱，另放多日及夜盘样本。F 使用固定数据，不依赖系统今日。清单按以下结构保存预期，手算或独立核定，禁止用待测聚合器回填。

```json
{
  "version": 1,
  "referenceAt": "2025-12-22T14:30:00Z",
  "timezone": "America/Chicago",
  "rollAt": "2025-12-14T23:00:00Z",
  "cases": [
    {"name":"mnq-first","symbol":"MNQ","sessionDate":"2025-12-22","start":"2025-12-22T14:30:00Z","before":"2025-12-22T14:35:00Z","timeframe":"1m","count":2,"first":"14:30:00Z","last":"14:31:00Z","gaps":["14:32:00Z","14:33:00Z","14:34:00Z"],"volume":[6,3],"close":[21001,21002]}
  ]
}
```

- 在同一清单增加 `products`、`contracts`、`mappings`。按 MNQ、MES、NQ、ES 顺序保存美元点值 2、5、20、50，跳动 0.25，每跳 0.50、1.25、5、12.50，每手每边 0.60、0.60、2.50、2.50。金额为十进制字符串。具体合约写明代码、到期时刻和标的，映射包含 `validFrom`、`validUntil`、`contractId`。
- F 的 Z2025 → H2026 在周日 17:00 CT 切换。覆盖边界前 1ns、边界、边界后，提供同一时刻新旧两个月都有成交的对照。连续序列只取当时生效的具体合约，保留换月价差。具体合约查询不受连续映射切换影响。F 的换月仅为合成规则，不用于真实供应商。
- 另建乱序、相同逐笔、跨日、春秋 DST、维护、周末、提前收市、休市和时段内缺口的 cases。空区间记 `count=0` 且首尾为 null，区分休市和开市缺口。记录提前收市日公告时刻以及最后一根柱的开始和结束时间。非法越界成交单独放负例，不污染正常文件。

- [x] **Step 2: 写 Market 集成测试并确认失败**

```python
import asyncio
import shutil
from decimal import Decimal
from pathlib import Path
from modules.market.backend.app import Market
from modules.market.backend.models import DataReadOutput
from vocabulary.instruments import MarketInstrument, ohlcv_series

F = Path(__file__).resolve().parents[2] / "fixtures/tradera/futures_fixture"

def test_public_bars_and_roll(tmp_path):
    async def scenario():
        shutil.copytree(F, tmp_path / "futures_fixture")
        market = Market(None, tmp_path)
        try:
            await market.start(load_catalogs=False)
            await market.instruments.load("futures_fixture", "xcme", "contracts")
            rec = await market.public.record("xcme:MNQ")
            iid = rec["instrumentId"]
            for tf, volumes, prices in [("1m", [6, 3], [21001, 21002]), ("5m", [9], [21002])]:
                series = ohlcv_series(MarketInstrument.from_wire(rec), tf).to_dict()
                page = await market.public.series(dict(instrumentId=iid, series=series,
                    start="1766413800000000000", before="1766414100000000000", fill="await"))
                cols = DataReadOutput.model_validate(page).model_dump(mode="json")["columns"]
                assert list(map(Decimal, cols["volume"])) == volumes
                assert list(map(Decimal, cols["close"])) == prices
            for at, code in [("2025-12-14T22:59:59.999999999Z", "MNQZ2025"),
                             ("2025-12-14T23:00:00Z", "MNQH2026")]:
                page = await market.public.terms({"symbols": [iid], "futuresAt": at})
                assert page["items"][0]["futures"]["contractId"] == code
        finally:
            await market.close()
    asyncio.run(scenario())
```

在测试中封住外部网络，未注册 F、启用后冷启动、损坏文件分别建目录。运行 `& .\.venv\Scripts\python.exe -B -m pytest tests/unit/market/test_futures_fixture.py -q -o addopts=`，初次预期缺少源或条款。不得注入伪造的 `market.public` 返回。

- [x] **Step 3: 注册、搜索和历史**

在 `_official` 将原返回列表命名为 `sources`，仅存在 `market.root / "futures_fixture" / "manifest.json"` 时追加 `FuturesFixtureSource(market)`，最后返回列表。加载失败明确报告源不可用和原因，不回退到网络。普通环境既无注册项也无样例品种。源实现沿用以下声明。

```python
from .base import Source, coverage, row

class FuturesFixtureSource(Source):
    id = "futures_fixture"
    descriptor = dict(name="Futures Fixture", sourceIds=[id], kinds=["bars", "trades"],
                      assetClasses=["index"], credentials="none", paid=False,
                      supports=["search", "catalog", "history"])

    async def describe(self, source_id):
        scope = {"venues": ["xcme"], "marketTypes": ["future"], "assetClasses": ["index"]}
        return coverage([
            row(scope, "bars", [("1m", "2025-01-01", 10000), ("1d", "2025-01-01", 10000)]),
            row(scope, "trades", [("1m", "2025-01-01", 100000)]),
        ], concurrency=2, rpm=None)
```

- `async catalog(self, source_id, scope, environment, cursor)` 返回 `([{"type":"contract","instrument":record}], None)` 形式的整页，含 4 个连续和 8 个具体合约。目录由 `Instruments.directories → load → ingest → upsert_contracts` 落库。用 `identityVersion=1`、`venueId="xcme"`、`marketType="future"`、`assetClass="index"`、`calendarId="CME"`、`contractOrientation="linear"`、`quote=settle=currency="USD"`、`adjustmentEligible=False`、`contractSize` 和 `underlyingSymbol`。连续代码不带到期，具体代码如 MNQH2026，`expiry` 在品种记录中是 UTC 纳秒字符串。交给现有身份生成器计算不同 ID。
- `async search(self, source_id, query, scope, limit)` 返回同形候选列表，遵守范围与上限。验证公开搜索精确连续代码、带月份代码、按 venue 分页，并用 `instruments.get` 回查。显示 XCME，内部匹配小写。通用品种搜索照常工作。
- `async history(self, source_id, target, kind, timeframe, price_basis, start, end, archive=None)` 返回 `History(columns)`。按合约和映射筛选，按时间稳定排序。拒绝缺失或冲突的 ID，重复读同一 ID 不能增量累加。逐笔列为 `time/price/size/side/id`。通过 `SeriesStore` 写库、关闭、重开、重叠补读，断言同纳秒同价量同方向的两个不同 ID 都在，成交量恰计两次。
- 以 `calendars.bar_grid("CME", timeframe, start, end, "regular")` 定位开盘，用完整柱区间筛逐笔，输出 `time/close_time/open/high/low/close/volume` 数组。先剔除非交易时段再聚合，空柱不造价。源提供原生 1m 和 1d，Market 用 `bars.aggregate` 生成其余周期。测试直接查 5m 与五分钟内 1m 汇总相等，日线含夜盘。对于跨越换月点的多日或月线，在 `data.py` 的计划或渲染路径对该连续序列显式拒绝混合周期并给出具体合约选择提示，不能伪造单合约柱；恰好在边界开盘的周线正常生成。以公开读取回归此限制。

- [x] **Step 4: 打通公开条款**

```python
class FuturesExecutionMaterial(Model):
    model_config = ConfigDict(extra="forbid")
    continuousSymbol: str
    contractId: str
    contractInstrumentId: str
    multiplier: Decimal
    tickSize: Decimal
    tickValue: Decimal
    feePerSide: Decimal
    currency: str
    expiry: str
    calendarId: str
    sourceId: str
    validFrom: str
    validUntil: str
```

1. 在 `models/actions.py` 使用该文件的十进制字符串类型 `Decimal`，为 `Item` 追加 `futures: FuturesExecutionMaterial | None = None`。`public_results.InstrumentTerms` 已继承 Item。上例的到期和映射两端均用带时区 ISO，`contractId` 为合约代码，`contractInstrumentId` 为可向 Market 回查的 ID。
2. `public_inputs.Terms` 增加 `futuresAt: Moment | None = None`，验证器拒绝纯日期及无时区值。更新 `entry.py` 的动作说明和示例。`public_actions.terms` 将非空值经 `instant` 解析为纳秒，作为 `value["futuresAt"]` 传给每项，保留分页。不触发股票的 start/end/series 校验。
3. `Terms.read` 调用 `_terms(record, futures_at=value.get("futuresAt"))`。在现有 v1 源选择后，只有提供期货时点查询的源调用 `registry.call(source_id, "futures_terms", target, futures_at)`。源定义 `async futures_terms(self, source_id, target, futures_at: int | None)`，用 `async terms(self, source_id, target)` 代理默认时刻查询以兼容现有 rank 筛选。其他源仍走 `registry.call(source_id, "terms", target)`。拷贝 FIELDS、unavailable 及可选 futures，不修改加密货币方法签名。
4. 缺省用 referenceAt，越界令 `futures=None` 并提供 `unavailable.futures`。直接查具体合约始终返回自身，映射区间说明其曾作为连续标的的范围。标准字段 `quantityUnit="contracts"`、`minQuantity=quantityIncrement="1"`、`priceIncrement=tickSize`、`contractMultiplier=multiplier`。每手每边固定费写入 futures，通用 maker/taker 费率为 null 并解释原因。测试混合股票、加密、F 请求、无效时刻、前后月和越界。

- [x] **Step 5: 生成并检查契约，复跑测试**

```powershell
& .\.venv\Scripts\python.exe -B scripts/contracts/generate.py
& .\.venv\Scripts\python.exe -B scripts/contracts/generate.py --check
& .\.venv\Scripts\python.exe -B -m pytest tests/unit/market/test_futures_fixture.py tests/unit/market/test_cme_calendar.py tests/unit/test_market_terms.py tests/unit/test_market_planner.py -q -o addopts=
```

检查生成差异只包含预期的可选扩展，所有命令退出码为 0。按清单逐场景比较 count、首尾、缺口、交易日和精确数值。

- [x] **Step 6: 提交**

```bash
git add tests/fixtures/tradera/futures_fixture modules/market/backend/sources/futures_fixture.py modules/market/backend/app.py modules/market/backend/data.py modules/market/backend/public_inputs.py modules/market/backend/public_actions.py modules/market/backend/entry.py modules/market/backend/models/actions.py modules/market/backend/terms.py modules/market/public tests/unit/market/test_futures_fixture.py
git commit -m "feat: add offline futures history and dated terms"
```

---

### Task 3: Market 合约详情视图

**Files:**
- Create: `modules/market/frontend/panel/ContractDetails.tsx`
- Create: `modules/market/frontend/panel/ContractDetails.test.tsx`
- Modify: `modules/market/frontend/board/Board.tsx`、`modules/market/locales/zh-CN.json`
- Test: `modules/market/frontend/board/Board.contracts.test.tsx`、`modules/market/frontend/board/Detail.test.ts`

**接口**　从 `Board.tsx` 的 `LiveFound` 传入实际选中品种，使用 Market 生成客户端读取条款和日历。详情入口留在 Market 内，其他模块嵌入的 `SearchBox.tsx` 接口不变。

- [x] **Step 1: 写失败测试并运行**

在 `ContractDetails.test.tsx` 先验证展示逻辑，再用组件测试覆盖点击、Enter、关闭、请求失败重试和切换品种时响应逆序。

```tsx
import { expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { ContractDetails } from "./ContractDetails";

it("shows the contract, provenance and dollar amounts", () => {
  const html = renderToStaticMarkup(<ContractDetails futures={{
    continuousSymbol: "MNQ", contractId: "MNQH2026", contractInstrumentId: "vi1_" + "1".repeat(64),
    multiplier: "2", tickSize: "0.25", tickValue: "0.50", feePerSide: "0.60",
    expiry: "2026-03-20T13:30:00Z", calendarId: "CME", sourceId: "futures_fixture",
    validFrom: "2025-12-14T23:00:00Z", validUntil: "2026-03-15T22:00:00Z", currency: "USD"
  }} />);
  for (const value of ["MNQH2026", "0.25", "0.50", "0.60", "USD", "CME", "futures_fixture"])
    expect(html).toContain(value);
});
```

运行 `npm.cmd --prefix web test -- ../modules/market/frontend/panel/ContractDetails.test.tsx ../modules/market/frontend/board`，先确认组件或入口缺失。中文标题在 zh-CN 模式核对。

- [x] **Step 2: 接入搜索结果和详情**

```tsx
const detailsButton = inst.marketType === "future" && <TxButton size="sm" variant="quiet"
  onClick={event => { event.stopPropagation(); onDetails(inst); }}>
  {t("Contract details")}
</TxButton>;
```

- 在 `LiveFound` 增加 `onDetails: (instrument: Instrument) => void`。按钮可用键盘触达，在每行渲染 `{detailsButton}` 并阻止冒泡。名称点击仍执行 `openChart(inst)`，只传 `instrument:<instrumentId>`。详情不触发开图、不改变活动图、不要求先加自选。
- Board 保存详情选择，显示可关闭的目录和详情区，保留原检索词。通过 `createClient(ctx)["instruments.search"]({venue:"xcme",marketType:"future"})` 翻页筛选连续品种，同屏列出四个根代码。以 `createClient(ctx)["instruments.terms"]({symbols:[inst.instrumentId]})` 获取 `items[0]`，按 `instrumentId` 和请求序号防止旧请求覆盖。展示 `ContractDetails`，其 `futures` 属性取自生成的 `ContractTypes["instruments.terms"]["output"]["items"][number]["futures"]`。非 F 来源不显示样例标识。
- 显示映射区间、连续与具体代码、到期、乘数、最小跳动、每跳价值、每手每边费用和币种。展示 CME 时区、常规时段及维护时段，使用 `calendar.sessions` 核对选定交易日的提前收市、休市或未核定状态。F 默认日为 2025-12-22。缺字段显示“未提供”及原因，失败可重试。样例标签带 `data-source="futures_fixture"`。补齐中文翻译。股票、加密资产现有详情不受影响。

- [x] **Step 3: 复跑与提交**

```powershell
npm.cmd --prefix web test -- ../modules/market/frontend/panel/ContractDetails.test.tsx ../modules/market/frontend/board
npm.cmd --prefix web run build
git add modules/market/frontend/panel/ContractDetails.tsx modules/market/frontend/panel/ContractDetails.test.tsx modules/market/frontend/board/Board.tsx modules/market/frontend/board/Board.contracts.test.tsx modules/market/locales/zh-CN.json
git commit -m "feat: open futures details without switching charts"
```

---

### Task 4: 三图布局与 Chart 初始状态

**Files:**
- Create: `modules/chart/frontend/chart/presetLayout.ts`
- Create: `modules/chart/frontend/chart/presetLayout.test.ts`
- Modify: `modules/chart/frontend/module.tsx`
- Modify: `modules/chart/talyx.module.json`、`modules/chart/locales/zh-CN.json`
- Test: `modules/chart/frontend/targets.test.ts`、`web/src/shell/workspacePresets.test.ts`
- Verify: `modules/chart/backend/marketdata.py`、`modules/chart/backend/feeds.py`、`modules/chart/frontend/chart/layoutSync.ts`

**Interfaces:**
- Consumes: `layouts.ts` 的 `3l`、`layoutSync.ts`、`createChart`、`withLayoutDefaults`。
- Produces:
  - `ThreeChartPreset`：`{ version: 1; preset: "three-chart"; symbol: string; timeframes: [string, string, string] }`。
  - `threeChartLayout(chartIds: [string, string, string]): Layout`：`arrangement: "3l"`，`active` 为第一张图，`sync.symbol` 和 `sync.crosshair` 为真，其余同步项（`interval`、`time`、`dateRange`、`drawings`、`replay`、`timeZone`）为假。
  - Chart `initialLayout` 识别 `ThreeChartPreset` 时，解析品种并创建三张图，返回三图布局；无 F 时使用可用分钟品种。无合适品种时，在 `ChartStart` 重试或手选，成功后仍建三图。

- [x] **Step 1: 写失败测试**

创建 `presetLayout.test.ts`：

```ts
import { describe, expect, it } from "vitest";
import { isThreeChartPreset, threeChartLayout } from "./presetLayout";

describe("three chart layout", () => {
  it("uses 3l with linked symbol and crosshair and independent intervals", () => {
    const layout = threeChartLayout(["a", "b", "c"]);
    expect(layout.arrangement).toBe("3l");
    expect(layout.charts).toEqual(["a", "b", "c"]);
    expect(layout.active).toBe("a");
    expect(layout.sync.symbol).toBe(true);
    expect(layout.sync.crosshair).toBe(true);
    expect(layout.sync.interval).toBe(false);
    expect(layout.sync.time).toBe(false);
    expect(layout.sync.dateRange).toBe(false);
  });

  it("distinguishes ThreeChartPreset from saved PanelState", () => {
    expect(isThreeChartPreset({ version: 1, preset: "three-chart", symbol: "okx:BTC/USDT", timeframes: ["1m", "30m", "5m"] })).toBe(true);
    expect(isThreeChartPreset({ version: 1, layout: { arrangement: "1", charts: ["a"], active: "a" }, revisions: {} })).toBe(false);
  });
});
```

- [x] **Step 2: 运行测试确认失败**

Run: `npm.cmd --prefix web test -- ../modules/chart/frontend/chart/presetLayout.test.ts`

Expected: FAIL，模块不存在。

- [x] **Step 3: 实现三图初始布局与预设入口**

只修改 `watch.panels` 中的 chart 项，保留 `chart.watch`、Market 面板、70/30 比例以及 P01 的 manifest v5 和存档 v6。看盘描述写明“左侧 1 分钟，右上 30 分钟，右下 5 分钟”。不另建期货预设或 Demo 模块。

```json
{"id":"chart","type":"chart.main","state":{"version":1,"preset":"three-chart","symbol":"okx:BTC/USDT","timeframes":["1m","30m","5m"]}}
```

```ts
import { DEFAULT_FAVORITES, withLayoutDefaults, type Layout } from "../store";

export interface ThreeChartPreset {
  version: 1;
  preset: "three-chart";
  symbol: string;
  timeframes: [string, string, string];
}
export function isThreeChartPreset(value: unknown): value is ThreeChartPreset {
  if (!value || typeof value !== "object" || Array.isArray(value)) return false;
  const v = value as Partial<ThreeChartPreset>;
  return v.version === 1 && v.preset === "three-chart" && typeof v.symbol === "string"
    && !!v.symbol.trim() && Array.isArray(v.timeframes) && v.timeframes.length === 3
    && v.timeframes.every(tf => typeof tf === "string" && /^[1-9]\d*m$/.test(tf));
}
export function threeChartLayout(charts: [string, string, string]): Layout {
  return withLayoutDefaults({ arrangement: "3l", charts, active: charts[0],
    sync: { symbol: true, interval: false, crosshair: true, time: false, dateRange: false,
      drawings: false, replay: false, timeZone: false }, favorites: DEFAULT_FAVORITES });
}
```

1. `module.tsx` 的 `isPanelState` 同时校验 version、layout、非空图表 ID 数组、活动图和 revisions 字典。存档优先沿用 adopt/openChart，后台面板 onSaved 只处理完整存档。初始预设仅在新建时生效。保留手动添加 Chart、单图存档和其它 objectId 跳转行为。
2. 通过生成客户端 `market.read_source({view:"list"})` 遍历 nextCursor，判断 `source.sourceId === "futures_fixture"` 和 enabled。F 目录使用 `instruments.get({symbols:["xcme:MNQ"]})` 精确解析，确认 terms 来源。解析失败明确提示样例不可用，不悄悄切到其它品种。普通目录先沿用 Chart 的 `okx:BTC/USDT`，再依次探测本地有分钟数据的候选。结合 `read_coverage` 和实际短窗读取确认 1m 及可聚合 5m、30m，只有日线不能算成功。无可用候选、网络错误均可重试和重新选品种。
3. 初建、重试、`ChartStart.onPick` 共用建图函数，检查 `workspaceChartCount() + 3 <= MAX_WORKSPACE_CHARTS`。按左、右上、右下顺序 `await createChart(ctx, {instrumentId, timeframe})`，收齐三个不同 ID 再发布 Layout。中途异常或面板已卸载时 closeChart 已建 ID，清理订阅，禁止把残留写入 revisions 或重复重试。失败可见，避免半成功。
4. F 数据时间固定，通过现有历史窗口和 `focusChart(id, {at: Date.parse("2025-12-22T14:30:00Z"), instrumentId})` 定位三图。验证冷启动、切 MES、切周期和重开都能由历史读取加载，避免仅移动十字线而图表没数据。复用 `feeds.py` 的历史 span 路径和 `market.read_series`，不依赖实时订阅。普通环境只有本地历史时按最后可读分钟定位，禁止依赖当前日期才能看到数据。只在实际缺少历史加载能力时补充 Chart 历史请求和对应测试。
5. 覆盖 `acceptChartTarget` 在 symbol 开启时切换所有未锁定图，interval 关闭时保持原周期。分别验证十字线、点击时间、可见范围同步的开和关，保留原 `3l` 网格。用真实 manifest 对 `buildPresetWorkspace` 的 state 透传做测试。另测缺 F、无分钟源、手选恢复、创建第二张失败重试、容量不足、保存时仍未挂载、重新打开及复制隔离。

- [x] **Step 4: 运行测试确认通过**

Run: `npm.cmd --prefix web test -- ../modules/chart/frontend/chart/presetLayout.test.ts ../modules/chart/frontend/targets.test.ts ../modules/chart/frontend/engine/sync.test.ts src/shell/workspacePresets.test.ts`

Expected: PASS。

- [x] **Step 5: 提交**

```bash
git add modules/chart/frontend/chart/presetLayout.ts modules/chart/frontend/chart/presetLayout.test.ts modules/chart/frontend/module.tsx modules/chart/talyx.module.json modules/chart/locales/zh-CN.json modules/chart/frontend/targets.test.ts web/src/shell/workspacePresets.test.ts
git commit -m "feat: support three-chart initial layout"
```

---

### Task 5: Chart、Notebook、Signal 和 Market 对账

**文件**　新增 `tests/unit/quant/test_futures_read.py` 和 `tests/fixtures/tradera/compare_p02.py`。核对 `modules/chart/backend/marketdata.py`、`modules/quant/quant_api/notebook.py`、`modules/quant/backend/{public_objects,data_freeze,market_inputs,research_calendar,signal_runs}.py` 及 `modules/quant/native/signal_engine/panel.py`。跨模块接线只放在测试中，模块间继续使用公开契约。

- [x] **Step 1: 建立独立预期和负例**

对账文件每行固定为 `[openNs, closeNs, open, high, low, close, volume]`。时间以 UTC 纳秒十进制字符串存储。价格和数量用 Decimal 比较。输入附上来源、品种、instrumentId、周期、时间窗、seriesId、revision 和适用的 runId、freezeId。比较器按原始顺序比较并检查重复和漏行，输出首个差异的来源、时间和字段。不能排序后掩盖乱序问题。

```python
import pytest
from tests.fixtures.tradera.compare_p02 import compare

def test_detects_volume_and_missing_rows():
    first = ["1766413800000000000", "1766413860000000000", "21000", "21001", "21000", "21001", "6"]
    second = ["1766413860000000000", "1766413920000000000", "21002", "21002", "21002", "21002", "3"]
    expected = [first, second]
    compare(expected, expected, "notebook")
    for bad in ([first], [second, first], [first, first], [first, second[:-1] + ["4"]]):
        with pytest.raises(ValueError, match="signal"):
            compare(expected, bad, "signal")
```

运行 `& .\.venv\Scripts\python.exe -B -m pytest tests/unit/quant/test_futures_read.py -q -o addopts=`，先确认比较器缺失导致失败。比较器核心如下。

```python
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
```

- [x] **Step 2: 分别取得四路真实输出**

以 2025-12-15 到 2025-12-23（含交易日）为完整窗口，另截取 12 月 22 日 `[14:30,14:35) UTC` 作精确对照。对 1m 和 5m 分别执行，另核对 30m 网格及夜盘日线。所有路径读取同一版本的 F，保留原始输出和归一化行。

| 路径 | 必须执行 | 核对点 |
| --- | --- | --- |
| Market | `market.instruments.get` 精确解析 `xcme:MNQ`，构造 `ohlcv_series`，经 `market.read_series` 读取 | 记录原始 time、closeTime、OHLCV、source、revision 和缺口，检查首个 5m 的 O/H/L/C/V 为 21000/21002/21000/21002/9 |
| Chart | 用 Chart 后端 `Market.default_series` 和 `Market.span` 发实际请求，另在真实三图抽查 | span 传毫秒的左闭右开窗口，返回列纳秒。验证实际品种和周期，不用 Market 的响应副本替代 |
| Notebook | 运行下列单元，经过 `quant.freeze_research_bars → FreezeService.freeze_bars → market_inputs.read_window` | 对 `ResearchData.bars` 的 openAt、closeAt 毫秒乘 10⁶，保留 sessionDate；与交易日查询和精确时刻查询对比 |
| Signal | 全新 Signal 运行，调用 `prepare_signal → freeze_bars → _load_freeze_panel`，不传 Notebook 的 freezeId | 按 instrumentId 定位 MNQ 列，读取 bar_opens、bar_closes 和 raw_open/high/low/close/volume。对齐多品种面板时只剔除该品种全空的占位行，实际缺柱仍与 Market 比较 |

```python
import pandas as pd
import talyx_quant as tq

def show_mnq(data, tf):
    key = next(x["instrumentId"] for x in data.info["instruments"] if x["symbol"] == "MNQ")
    rows = data.bars.loc[data.bars.instrumentId == key].copy()
    rows["UTC"] = pd.to_datetime(rows.openAt, unit="ms", utc=True)
    mask = (rows.UTC >= pd.Timestamp("2025-12-22T14:30Z")) & (rows.UTC < pd.Timestamp("2025-12-22T14:35Z"))
    print("xcme:MNQ", tf, rows.loc[mask, ["UTC", "sessionDate", "close", "volume"]].to_string(index=False))
    return rows

for tf in ("1m", "5m"):
    show_mnq(tq.data(["xcme:MNQ"], tf, "2025-12-15", "2025-12-23", adjustment="raw"), tf)
```

Signal 使用公式 `CSRank($close / Ref($close, 5) - 1)`，四个连续品种同时输入，groups=2、holding=1、delay=1、newListingDays=0、illiquidPercentile=0、adjustment=raw。保持引擎 MIN_NAMES=3。测试从真实冻结材料构造面板，验证 OHLCV 输入，不用排名或收益推断原始值。前端保留 Signal 运行结果与运行 ID。若结果页只显示排名，在同一画面并列显示运行材料，使用以下单元读取该次 Signal 自身的数据。

```python
signal = tq.run(input("Signal run ID: ").strip())
print(signal.run_id, signal.freeze_id)
show_mnq(signal.data, signal.data.info["timeframe"])
```

- [x] **Step 3: 对账、归档与回归**

在集成测试中使用临时 Market 与真实 Quant 冻结服务，测试桥只转发模块动作和进行契约序列化。对每一周期先查固定预期，再对其它三路执行 `compare(market_rows, rows, source)`。将逐行值、时区、窗口、交易日和比较结果写入环境变量 `P02_EVIDENCE` 指向目录的 `reconciliation.json`，未设置时只写 pytest 临时目录。任一路为空、漏柱、时间错位或数据不同均失败。另测分段读取、Sunday 夜盘、维护缺口、跨月映射、日期与纳秒窗口一致，以及覆盖不足时 Quant 拒绝未核定日历。不要绕开 `require_clocks` 或引入 CME 撮合。

```powershell
& .\.venv\Scripts\python.exe -B -m pytest tests/unit/quant/test_futures_read.py tests/unit/test_quant_research_calendars.py tests/unit/test_quant_b2_notebook.py tests/unit/test_quant_b2_signal.py tests/unit/test_quant_b2_strategy_engine.py -q -o addopts=
git add tests/unit/quant/test_futures_read.py tests/fixtures/tradera/compare_p02.py
git commit -m "test: reconcile futures bars across Market Chart Notebook and Signal"
```

若暴露读取差异，在对应生产路径先补失败测试再修复，提交包含实际修改文件。W 股票和加密资产策略在任务 6 对最终候选版比较。

---

### Task 6: 在真实应用验收并归档

**文件**　新增 `tests/fixtures/tradera/seed_p02_normal.py`、`docs/acceptance/P02/<批次>/`。复用 [验收规范与完整性检查](../../acceptance/README.md) 和 [报告模板](../../acceptance/report-template.md)。本阶段验收无需安装 P01 Demo，也无需 Trading、Review、实时行情或密钥。

- [x] **Step 1: 创建普通环境所需的合成分钟数据脚本**

新增脚本 `tests/fixtures/tradera/seed_p02_normal.py`，只接受尚不存在的测试目录为参数，调用 `scripts.acceptance.harness._seed_offline_fixtures`。它原本只写日线，脚本需追加合成分钟行情。按下列方式写入，Market 由脚本以 `Market(None, data_dir / "modules/market")` 创建并在 finally 关闭。仅供验收，禁止自动写入日常目录。

```python
import asyncio
import sys
from pathlib import Path
import numpy as np
from modules.market.backend.app import Market
from modules.market.backend.store import SeriesKey
from scripts.acceptance.harness import _seed_offline_fixtures

def add_minutes(market):
    iid = market.identity.find_code("okx", "BTC/USDT")
    assert iid
    step = 60 * 10**9
    start = 1766361600000000000
    times = start + np.arange(1440, dtype=np.int64) * step
    px = 90000.0 + np.arange(len(times)) % 100
    cols = dict(time=times, close_time=times + step, open=px, high=px + 1,
                low=px - 1, close=px + 0.5, volume=np.ones(len(px)))
    market.store.write(SeriesKey(iid, "ohlcv", "last", "continuous", "1m"), cols,
                       fetched=[(start, start + len(times) * step)])

async def seed(data_dir, *, empty=False):
    if data_dir.exists():
        raise FileExistsError(data_dir)
    await _seed_offline_fixtures(data_dir)
    market = Market(None, data_dir / "modules/market")
    try:
        market.registry.set_enabled("okx", False)
        if not empty:
            add_minutes(market)
    finally:
        await market.close()

if __name__ == "__main__":
    asyncio.run(seed(Path(sys.argv[1]).resolve(), empty="--empty" in sys.argv))
```

脚本以 `git add tests/fixtures/tradera/seed_p02_normal.py` 和 `git commit -m "test: seed local minute bars for normal watch acceptance"` 单独提交。

- [x] **Step 2: 建立本批次，运行自动检查**

从仓库根目录在 PowerShell 7.3 或更高版本中执行。任何一项失败都保留对应日志和批次，修复后使用新批次。测试日志、契约快照、W 前后文件和对账结果均与截图同批存放。

```powershell
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$env:PYTHONUTF8 = "1"
$env:PYTHONPATH = "$PWD;$PWD/sdk"
$stage = 'P02'
$batch = Get-Date -Format 'yyyyMMdd-HHmmss'
$dir = Join-Path "docs/acceptance/$stage" $batch
New-Item -ItemType Directory -Path $dir | Out-Null
Copy-Item docs/acceptance/report-template.md "$dir/report.md"
$env:P02_EVIDENCE = (Resolve-Path $dir).Path
git rev-parse HEAD | Set-Content "$dir/commit.txt"
git status --short | Set-Content "$dir/worktree.txt"
$py = '.\.venv\Scripts\python.exe'
& $py -B -m pytest tests/governance/test_manifests.py tests/governance/test_boundaries.py tests/unit/platform/test_workspace_persistence.py tests/unit/chart/test_workspace_lifecycle.py tests/unit/market/test_cme_calendar.py tests/unit/market/test_futures_fixture.py tests/unit/test_market_terms.py tests/unit/test_market_planner.py tests/unit/quant/test_futures_read.py tests/unit/test_quant_research_calendars.py tests/unit/test_quant_b2_notebook.py tests/unit/test_quant_b2_signal.py tests/unit/test_quant_b2_strategy_engine.py -q -o addopts= --basetemp="output/p02/pytest-$batch" --tb=short 2>&1 | Tee-Object "$dir/pytest.txt"
if (!(Test-Path "$dir/reconciliation.json")) { throw '缺少四路对账文件' }
& $py -B scripts/contracts/generate.py --check 2>&1 | Tee-Object "$dir/contracts.txt"
Copy-Item modules/market/public/contract.json "$dir/market-contract.json"
Copy-Item modules/chart/talyx.module.json "$dir/chart-manifest.json"
npm.cmd --prefix web test -- src/shell/workspacePresets.test.ts src/shell/workspacePersistence.test.ts src/shell/PresetChooser.test.tsx src/shell/workspaceWindowController.test.ts src/shell/dockLayout.test.ts ../modules/market/frontend/panel/ContractDetails.test.tsx ../modules/market/frontend/board ../modules/chart/frontend/chart/presetLayout.test.ts ../modules/chart/frontend/chart/watch.test.ts ../modules/chart/frontend/targets.test.ts ../modules/chart/frontend/engine/sync.test.ts ../modules/chart/frontend/store.test.ts 2>&1 | Tee-Object "$dir/frontend.txt"
npm.cmd --prefix web run build 2>&1 | Tee-Object "$dir/build.txt"
Copy-Item docs/acceptance/P02/baseline/before.json "$dir/before.json"
& $py -B tests/fixtures/tradera/run_w.py | Set-Content -Encoding utf8 "$dir/after.json"
& $py -B -c "import json,sys,pathlib; p=pathlib.Path(sys.argv[1]); a,b=[json.loads((p/f).read_text(encoding='utf-8-sig')) for f in ('before.json','after.json')]; assert a['version']==b['version'] and len(a['strategies'])==2 and a['strategies']==b['strategies'], 'W mismatch'; print('W PASS', b['strategies'])" $dir | Tee-Object "$dir/w-comparison.txt"
```

W 比较两组完整 strategies，包括参数、数据摘要、订单数和净盈亏。commit、测试耗时只留档。记录全部命令结果、数据版本与跳过原因。

- [x] **Step 3: 准备独立 F 和普通目录**

普通目录仅用合成分钟数据，断开外部行情并定位到 2025-12-22。检查历史缓存的 5m、30m 由 1m 聚合。另用无数据目录断网测试失败提示、重试、手选恢复，不把空图算作成功。

```powershell
$env:PYTHONPATH = "$PWD;$PWD\sdk"
$trial = Join-Path $PWD "output/p02/$batch"
$f = Join-Path $trial 'fixture'
$normal = Join-Path $trial 'normal'
if (Test-Path $trial) { throw '使用全新批次，保留已有现场' }
New-Item -ItemType Directory -Path "$f/modules/market" -Force | Out-Null
Copy-Item -Recurse tests/fixtures/tradera/futures_fixture "$f/modules/market/futures_fixture"
& $py -B tests/fixtures/tradera/seed_p02_normal.py $normal
if (Test-Path "$normal/modules/market/futures_fixture") { throw '普通环境混入 F' }
Write-Output $trial
```

- [x] **Step 4: 分次启动真实应用**

沿用 P01 的开发启动方式。先用 `$f`，再换 `$normal`，最后检查任务 0 的 `output/p02/legacy`。每次切换在对应终端停止本批启动的 Host 和 Vite，确认端口已释放。日常实例保持原状。若端口被占用，选空闲端口并同时调整两个终端的地址，报告记录实际值。

```powershell
# 终端 A，接上一步
$env:TALYX_DATA_DIR = $f
$env:TALYX_DEV_BACKEND = 'http://127.0.0.1:18032'
Write-Output $env:TALYX_DATA_DIR
& .\.venv\Scripts\python.exe -B -m scripts.dev_host --data-dir $env:TALYX_DATA_DIR --port 18032 --ui-url http://127.0.0.1:15175/
```

```powershell
# 终端 B，从仓库根目录执行，输入终端 A 打印的绝对目录
$env:TALYX_DATA_DIR = Read-Host '本次测试数据目录'
$env:TALYX_DEV_BACKEND = 'http://127.0.0.1:18032'
Set-Location web
node node_modules/vite/bin/vite.js --port 15175 --strictPort
```

用独立浏览器配置打开 [本批前端](http://127.0.0.1:15175/)。从首页“新建工作区 → 看盘”进入。F 在 Market 列表与详情标明样例，截图保留工作区名称和数据模式。普通环境核对没有 F 数据源、样例标签、专用预设。不能通过重复运行默认 `-m host` 切换目录。

- [x] **Step 5: 逐项核对并截图**

| 文件 | 操作与通过标准 |
| --- | --- |
| `01-contracts.png` | F 中搜索 MNQ，点“详情”。四个连续品种和 MNQH2026 的条款、来源、时段同屏。逐项检查 MES、NQ、ES，另附细节图。点名称仍能开图 |
| `02-three-charts.png` | 新建看盘，左 1m、右上 30m、右下 5m 均为 MNQ。显示 12 月 22 日 14:30 UTC 的时间和量，依次核对 6、3、9，必要时补十字线截图 |
| `03-linked.png` | Market 点 MES，三图一起切换。只把右上改成 15m，保留左 1m、右下 5m。开关十字线、点击时间、可见范围各测一次。最终十字线和时间开启，范围关闭，右上为活动图，命名保存 |
| `05-restored.png` | 关闭后从管理页重开 03 的同一工作区，核对 MES、3l、1m/15m/5m、右上活动图及同步菜单。记录状态摘要，副本改动不能影响原布局 |
| `04-research.png` | 新建量化研究，在 Notebook 运行任务 5 的代码。拍到 MNQ、1m/5m、UTC 时间、收盘价 21001/21002 及成交量 6/3/9 |
| `07-signal.png` | 独立运行四品种 Signal，记录两周期运行 ID 和冻结 ID。拍到 Signal 运行结果与该次运行材料中 MNQ 的周期、时间、收盘价和成交量，附另一周期补图。仅输入预检或重复 Notebook 自有数据无效 |
| `06-normal.png` | 普通隔离目录新建看盘，显示非 F 品种的三张有数据的图和周期。另附普通环境无可用数据时的重选与恢复图 |

对任务 0 的 P01 存档复核单图不变，另测预设选择、复制隔离及独立窗口。附单图重开、复制前后、独立窗口等补图和状态记录。用 `extra-01-说明.png` 格式依序编号。保存脱敏的真实应用日志、对账文件和 Signal 运行材料摘要，检查无未处理异常。

- [x] **Step 6: 核验证据和阶段状态**

按模板填写批次报告，逐项写明预期、实际、证据相对路径和结论。用独立 Markdown 图片行内嵌七张必拍图和补图。执行[归档完整性检查](../../acceptance/README.md)时保留本批 `$stage`、`$batch`，从 `$dir = Join-Path` 开始，必须检出七张可读 PNG，再人工逐张比对。缺图、对账不符、测试未通过或任一必测项未完成时写“未通过”，新批次复验。全部通过才更新设计文档 P02 状态和开发总览报告链接，解锁 P03。

```powershell
git add -- $dir docs/superpowers/plans/2026-12-23-tradera-workspaces.md docs/superpowers/plans/2026-12-23-tradera-development-plan.md
git diff --cached --check
git commit -m "docs: record P02 futures data acceptance"
```

## 交付边界

P02 交付离线行情、CME 日期边界、合约条款、三图看盘与研究读取。交易撮合、实时逐笔订阅、回放训练、CME 策略成交和 Pine Script 均不作为本阶段完成条件。七张截图证明可见交互，后台规则由测试日志、契约快照和逐行对账证明。

