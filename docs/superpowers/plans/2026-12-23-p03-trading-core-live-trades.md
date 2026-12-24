# P03 交易核心、逐笔行情契约与手动模拟 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** 交付 Trading 模块的手动模拟下单、逐笔撮合、账本持久化、会话隔离与工作区生命周期，同时交付 Market 公开逐笔流 `market.live_trades` 和 Chart 活动选中流 `chart.selection`，使离线样例和后续实时数据源共用同一交易接口。

**Architecture:** Market 将图表品种归一到实际合约后共享逐笔流，Chart 发布带版本的活动选中快照。Trading 在每个会话内串行处理指令和行情，纯撮合生成变更集，SQLite 按整笔提交后发布状态。演示、实时模拟与历史回放分别控制输入，复用同一撮合与账务规则。

**Tech Stack:** Python 3.13、Pydantic、Decimal、SQLite WAL、pytest、asyncio、React、TypeScript、Dockview、@talyx/sdk、Vitest。

**Spec:** [总体设计](2026-12-23-tradera-workspaces.md) 第 2.3、2.8–2.10、3–7、8 节 P03 与第 9 节，[验收归档规则](../../acceptance/README.md)。

## Global Constraints

- 验收状态为[通过，查看 52 张截图和测试记录](../../acceptance/P03/20261224-161423/report.md)。仅依赖 P01、P02。P03 只做手动模拟、离线逐笔和可供复盘调用的底层接口。Review 界面、保护单、图形下单、风险预算、真实数据适配、AI 扩权均保持原排期。
- Market、Chart 不依赖 Trading。Trading 强依赖 Market，可选依赖 Chart。跨模块仅通过已声明的公开契约和生成客户端，禁止读取其他模块私有存储或导入其后端实现。一个 workspace 可以有多个面板，一套账本可以供多个 workspace 使用。
- 来源和权限在后端校验。`demo` 仅消费隔离 F/T，`live_sim` 只消费实时流，未接入时显示不可用。`replay` 只接收所属回放会话的输入。写操作声明 `callers=["user","module"]`，校验调用上下文、会话归属和操作类型。拒绝 AI、脚本、跨账户和只读视图写入，失败不得改变账本。
- 新增逐笔与会话时间使用 UTC 纳秒十进制字符串，整数比较，向 `market.instruments.terms` 传带时区 ISO `futuresAt`。交易日使用 `market.calendar.sessions` 的 CME 日历。沿用 P02 公开接口的带时区 ISO 开闭市、休市及条款生效区间，转纳秒时禁止经浮点或 JS Date 丢精度。金额、价格、数量用十进制字符串传输，内部用 Decimal，手数为正整数，委托价须为 tickSize 整数倍。
- 任务 0–7 先写真实断言，运行指定命令确认因目标行为缺失而失败，再实现并重跑。语法错误、缺 fixture、未执行异步测试、错误路径均不能视作有效失败。异步测试用同步 `def test_*` 包裹 `asyncio.run`，平台测试用 `tests.platform.harness.run`。任务通过后只暂存本任务文件、检查 `git diff --cached --check` 并按各任务提交。任务 8 单独归档。
- 在仓库根目录用 PowerShell 7 执行。每个新终端初始化以下变量。修改公开声明时生成对应模块的 `public/contract.json`、`public/python/client.py`、`public/ts/types.tsx` 并运行治理检查，修改 UI 后运行生产构建。

```powershell
$py = '.\.venv\Scripts\python.exe'
$env:PYTHONPATH = "$PWD;$PWD\sdk"
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
function Test-TraderAContracts {
    & $py -B scripts/contracts/generate.py --check
    & $py -B -m pytest tests/governance -q -o addopts=
}
```

治理按仓库现有规则执行。公开动作声明输入、输出、effects 和 docstring，通过 callers 限定来源，禁止在业务代码针对 AI 身份分支。允许 AI 的动作必须附合法 examples，本期新增交易操作默认不向 AI 开放。按 `tests/governance/test_private_parity.py` 登记私有路由与允许 user 但不允许 ai 的公开动作。每项填写可用的 actions 映射或具体 userOnly 原因，禁止放宽权限来通过测试。只允许 module 的内部控制不添加多余条目。契约重新生成后再运行治理。

## 交付顺序与文件职责

| 任务 | 主要改动 | 独立出口 |
| --- | --- | --- |
| 0 | tests/fixtures/tradera/trading_demo | T 数据可解析，输入和预期可核对 |
| 1 | modules/market/backend/live_trades.py | 新成交、连续与具体合约复用、代次与状态 |
| 2 | modules/chart/backend/selection.py 及 Chart 前端 | 工作区选中快照、查询和本窗口切换保护 |
| 3 | modules/trading/backend/matching.py | 撮合、持仓、手续费和盈亏 |
| 4 | modules/trading/backend/ledger.py | 整笔事务、回滚、重启对账 |
| 5 | modules/trading/backend/sessions.py | 幂等、时钟、分支与恢复 |
| 6 | Trading 清单、入口、订阅与面板生命周期 | 真实 Host 下的契约和跨工作区隔离 |
| 7 | modules/trading/frontend | 单启动入口、下单、账户、独立成交与演示控制 |
| 8 | docs/acceptance/P03 | 自动化、W 回归、真实应用截图及报告 |

---

### Task 0: 固定 T 场景与可重复输入

**文件**　新建 `tests/fixtures/tradera/trading_demo/manifest.json`、`scenarios.json` 和 `tests/unit/trading/test_demo_seed.py`。只读 P02 的 `tests/fixtures/tradera/futures_fixture/`。

- [x] 运行 `Test-TraderAContracts` 和 `& $py -B -m pytest tests/unit/market/test_futures_fixture.py -q -o addopts=`，记录原有失败。
- [x] 写以下种子校验。执行 `& $py -B -m pytest tests/unit/trading/test_demo_seed.py -q -o addopts=`，首次应缺 T 文件。

```python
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
```

- [x] 写入 T 清单。四品种条款在运行时引用 F 的公开 terms，测试对照 F 的 products，避免维护第二套费率。时效阈值只用于 T，可覆盖 58 秒的样例间距。

```json
{"version":1,"accountType":"demo","initialBalance":"50000.00","currency":"USD","marketSlippageTicks":1,"staleAfterSeconds":90,"startAt":"2025-12-22T14:30:00Z"}
```

- [x] `scenarios.json` 以场景名为键，值含 `startSnapshot`、有序 `steps`。每一步只做一次推送、时钟前进、状态变更或等待手动操作。F 逐笔按 ID 定位，禁止读取全文件按时间排序后的前三笔。自定义逐笔由 T 单独生成，F 历史解析仍只接受 ±1。

| 场景键 | 初态、步骤和预期 |
| --- | --- |
| single_step_market | empty，tradeIds 为上述三项，finalBalance 为 50018.80 字符串。推 1、2，等待市价买 1，推 3，等待平仓，再于 14:31:01 UTC 推 21012.50、1 手、主动买 |
| limit_partial_and_cancel | empty，先推 21001 激活，挂买 3 手限价 21000。依次推 21000 卖、20999.75 unknown、20999.75 买、20999.75 卖各 2 手，再撤余量 |
| multi_order_allocation | empty，激活后先后挂两张各 2 手的同价买单，推 20999.75 主动卖 3 手，分别成交 2 和 1 |
| degraded_states | exposed 快照含多仓 2 手和待买 1 手。分别独立触发 disconnected、时钟前进 91 秒产生 stale、跳号 gap、队列满 overflow。逐个恢复，核对限制 |
| contract_roll | old-month 快照含 MNQZ2025 多仓和挂单。跨 2025-12-14T23:00:00Z 后发 contract_changed，再推 F 的 MNQ-538，核对隔离和人工结算 |
| duplicate_request / write_failure | 分别重送原请求、在第二条成交写入时抛错。故障仅在测试进程注入，UI 无故障开关 |
| lifecycle | 从 exposed 恢复，先推 21001 激活，持有多仓 2 手且挂买 1 手于 21000。暂停期间不推进脚本，重开后手动推一笔 21001，验证恢复且未补撮。平台测试另在无订阅时发布本可穿价的成交，重开后不可见该成交 |
| named_snapshots | empty、exposed、old-month 均记录初始时刻和可复现的建仓/挂单指令，使用同一引擎生成含条款、费用、持仓、委托、处理进度的快照 |

- [x] T 自定义事件从场景起点每步加 1 秒，指定时刻或 F 原始时间优先。重复重置得到相同事件和数值，生成新的 demo 会话编号，保留原账本。补断言验证全部场景键、时间单调、ID 唯一及快照来源。重跑种子测试通过后提交 `test: pin P03 demo inputs and expected balances`。

### Task 1: Market 公开增量逐笔流

**文件**　新增 `modules/market/backend/live_trades.py`、`tests/unit/market/test_live_trades.py`。修改同模块 `backend/models/actions.py`、`backend/app.py`、`backend/entry.py`、`backend/sources/futures_fixture.py`，生成 Market 契约。

**接口**　`@module.stream("live_trades")` 接收 `LiveTradesParams`，instrumentId、symbol 二选一，contractId 可选。用 `market.public.record` 解析图表 instrumentId，再按场景时刻查询条款。不得把图表 ID 当作实际撮合 ID。`LiveTradesStreamItem` 按 type 区分，Pydantic 禁止多余字段。

| 消息 | 字段 |
| --- | --- |
| trade | instrument（实际合约 ID，与 contractInstrumentId 相同）、contractInstrumentId、contractId、sourceKind（fixture/live）、generation、sequence、exchangeTime、receivedAt、price、size、aggressorSide（buy/sell/unknown）、可空 tradeId |
| status | instrument、contractInstrumentId、contractId、generation、sequence（当前水位）、at、state（connected/disconnected/stale/gap/overflow/contract_changed）、可空 previousContractId 和 reason |

- [x] 在 `test_live_trades.py` 写以下测试，运行 `& $py -B -m pytest tests/unit/market/test_live_trades.py -q -o addopts=`，预期 Market 缺少 live_trades。

```python
import asyncio
import shutil
from modules.market.backend.app import Market

def test_open_only_sends_new_ticks(tmp_path):
    async def scenario():
        shutil.copytree("tests/fixtures/tradera/futures_fixture", tmp_path / "futures_fixture")
        (tmp_path / "futures_fixture/p03-demo.enabled").touch()
        m = Market(None, tmp_path)
        try:
            await m.start(load_catalogs=False)
            await m.instruments.load("futures_fixture", "xcme", "contracts")
            hub = m.live_trades
            a = hub.open({"symbol": "xcme:MNQ"})
            assert (await anext(a))["state"] == "connected"
            await hub.fixture_step("mnq-1")
            assert (await anext(a))["sequence"] == 1
            b = hub.open({"symbol": "xcme:MNQH2026"})
            status = await anext(b)
            terms = await m.public.terms({"symbols": ["xcme:MNQ"], "futuresAt": "2025-12-22T14:30:00Z"})
            actual = terms["items"][0]["futures"]["contractInstrumentId"]
            assert status["sequence"] == 1 and status["contractInstrumentId"] == actual
            await hub.fixture_step("mnq-2")
            left, right = await asyncio.wait_for(asyncio.gather(anext(a), anext(b)), 2)
            assert left["tradeId"] == right["tradeId"] == "mnq-2"
            assert left["generation"] == right["generation"]
            assert left["sequence"] == right["sequence"] == 2
            assert left["instrument"] == right["instrument"] == actual
            await a.aclose()
            await b.aclose()
        finally:
            await m.close()
    asyncio.run(scenario())
```

- [x] 解析 `items[].futures` 中的 contractInstrumentId、contractId、validFrom、validUntil 和 sourceId。连续品种按半开区间映射，具体月份保留自身 ID。显式 contractId 须与解析结果一致，条款缺失、过期或区间不符时禁开仓。F 对已过期的具体月份仍可能返回条款，不能仅检查字段存在。切月时先送带旧、新合约信息的 contract_changed，再按新 ID 建流，旧仓仍绑定旧 ID。
- [x] 在 Market 启停时创建和关闭 `LiveTradesHub`。`open(params)` 返回异步字典流，注册队列和获取当前状态水位在同一临界区。订阅期间按 `(contractInstrumentId, contractId)` 共享来源，最后退订才释放。订阅快照只给当前状态，不强制报告 connected，不重推旧成交。无相应来源返回 unavailable。
- [x] 每条流独立编号，generation 为持久化单调递增的连接代次，建新连接前落盘，sequence 从 1 起严格递增，状态不占成交序号。旧代次丢弃，同代重复忽略，跳号或溢出立即阻断并可靠发状态，清空失效队列。上游重连用新代次和初始水位，同一上游的消费者重新订阅只接收当前水位，connected 之后仍须第一笔有效成交才解除该流暂停。按 receivedAt 与时钟检测 stale，恢复前不补撮。
- [x] 实现 `fixture_step(trade_id)`、`publish_trade(message)` 和 `publish_status(message)`。fixture_step 从 F 读取指定成交，保留纳秒和 tradeId。在 F 目录含 `p03-demo.enabled` 时才允许模块专用 `market.fixture_trades_control`（`callers=["module"]`，校验受信控制调用方及当前演示绑定），参数为场景步骤 ID、命令、目标流、受控时间和经校验的 F 成交 ID 或 T 合成消息，命令为 step、status、clock、reset。按演示代次和步骤 ID 幂等返回代次和水位，普通目录、仅 F、非 fixture 流都拒绝。Market 不读取交易脚本或处理订单。新步骤须匹配当前演示代次，reset 分配新代次，禁止重置其他会话的活动流。
- [x] 补测两订阅者退订顺序、MNQ 与 MNQH2026 共用一次上游打开和最后一次释放、NQ 与 MNQ 相同序号、旧连接残留、换月、四种异常、慢消费者、无 F 拒绝和重启代次。重跑上述测试和 `tests/unit/market/test_futures_fixture.py`，执行 `& $py -B scripts/contracts/generate.py market`、`Test-TraderAContracts`。提交 `feat(market): share scoped incremental trade streams`。

### Task 2: Chart 活动选中与版本

**文件**　新增 `modules/chart/backend/selection.py`、`tests/unit/chart/test_selection_stream.py`、`modules/chart/frontend/selection.ts`、`selection.test.ts`。修改 `modules/chart/` 下的 `backend/models.py`、`backend/app.py`、`backend/wire.py`、`backend/entry.py`、`frontend/wire.ts`、`frontend/module.tsx`、`talyx.module.json`、`parity.json`，生成 Chart 契约。复用 `backend/routes.py` 的自动注册逻辑。

**接口**　`chart.selection({})` 按调用方工作区立即给出 `{workspaceId, revision, panelId, mountId, chartId, instrumentId, symbol, timeframe}`，无图保留工作区和版本，其他项为 null。私有 POST `/selection` 使用 Host 的 workspace 上下文，携带 mountId 及本工作区顺序号。Chart 不含交易语义。

- [x] 写下面的乱序清理测试，运行 `& $py -B -m pytest tests/unit/chart/test_selection_stream.py -q -o addopts=`，预期缺 SelectionStore。

```python
from modules.chart.backend.selection import SelectionStore

def test_other_panel_cannot_clear_selection():
    s = SelectionStore()
    assert s.current("w")["chartId"] is None
    s.select("w", "p1", "m1", 1, "c1", "i1", "NQ", "1m")
    s.select("w", "p2", "m2", 2, "c2", "i2", "MNQ", "5m")
    s.clear("w", "p1", "m1", 3)
    assert s.current("w")["instrumentId"] == "i2"
    assert s.current("other")["instrumentId"] is None
```

- [x] 同步 `backend/wire.py:ROUTES`、`backend/app.py:handlers()` 和 `frontend/wire.ts:Routes`，复用 `frontend/api.ts:post`。POST 返回已确认快照和操作序号，工作区由 Host 请求头取得。公共流 `chart.selection` 和只读动作 `chart.selection_current({})` 读取同一 SelectionStore。后者仅供模块查询，声明 `effects=["read"]`、`callers=["module"]`。在 Chart 的 parity.json 合并以下条目。

```json
{"POST /selection":{"userOnly":"Reports the current window's focused chart and mount lifecycle."}}
```

- [x] `SelectionStore` 提供上例的 current、select、clear 和 `follow(workspace_id)` 异步快照流。在同一工作区串行发布，仅接受当前挂载实例、更新的操作序号，revision 由后端生成。首次挂载绑定实例，重连先完成快照同步，禁止继续复用其他工作区或旧实例的选中结果。旧连接的迟到消息作废。关闭当前图回退到最近仍存在的选中图，最后一张关闭后清空，关闭工作区清理队列。
- [x] 前端从 `store.layouts[panelId].active` 与 `store.charts[chartId].chart.document` 读取图表。初次显示无选中时建立选中，用户激活、切品种或周期时上报，后台刷新不得抢焦点，点击其他模块保留最后活动图。在 activate 的模块上下文按工作区串行上报和清理，卸载只清理自身 mountId。面板 dispose 时作用域已失效，禁止用面板 ctx 发最后一次请求。工作区关闭和重连后按存活面板重建，旧挂载不能清空新状态。
- [x] 在 Chart 清单的 `panels.main.actions` 声明 `selection_state`（输入为空对象），通过 `ctx.actions.handle("selection_state", handler)` 返回工作区共享的本地状态 `{pending, snapshot}`。选图事件在本地同步置 pending，先于网络上报。只有最新序号的回执与本地选择一致才解除，失败、超时或重新挂载时保持不可用直到重同步。所有 Chart 面板读同一工作区状态，即使查询的是上一个活动面板也能看到切换中。此动作只在前端执行，不能替代后端查询。
- [x] 后端补测初始快照、查询与流版本一致、关闭回退、旧版本与工作区隔离。模拟暂扣 POST 回执、切换另一面板、新回执先到和上报失败，验证本地查询立即返回 pending，旧回执不能解锁。前端用 `vitest` 的 `expect` 核对后台图更新不覆盖活动图、旧挂载卸载无效和 1m→5m 只上报一次。重跑后端测试及以下命令，提交 `feat(chart): publish versioned workspace selections`。

```powershell
& $py -B scripts/contracts/generate.py chart
Test-TraderAContracts
npm.cmd --prefix web test -- ../modules/chart/frontend/selection.test.ts ../modules/chart/frontend/chart/presetLayout.test.ts
npm.cmd --prefix web run build
```

### Task 3: 纯撮合与账户计算

**文件**　新增 `modules/trading/backend/models.py`、`matching.py`、`tests/unit/trading/test_execution.py`。本任务不连接 Host 或 SQLite。

**接口**　定义不可变的 `State`、`Terms`、`Order`、`Fill`、`Tick`、`ChangeSet`。`MatchingEngine` 的 `submit_order`、`amend_order`、`cancel_order`、`apply_status`、`process_tick`、`settle_isolated_position` 均以旧状态与对应输入生成变更集，包含新状态、变更订单、全部成交、账户差额和处理进度。调用方提交前不修改原状态。

- [x] 写双边交易测试，执行 `& $py -B -m pytest tests/unit/trading/test_execution.py -q -o addopts=`，预期缺撮合实现。测试工厂 `State.ready` 只用于构造已收到有效行情的状态，`Tick.at` 继承该流的标识与代次，时间按序号递增。

```python
from decimal import Decimal as D
from modules.trading.backend.models import State, Terms, Tick
from modules.trading.backend.matching import MatchingEngine

def test_mnq_round_trip():
    engine = MatchingEngine()
    terms = Terms("MNQH2026", D("0.25"), D("2"), D("0.60"))
    initial = State.ready(terms, balance=D("50000"), sequence=2)
    buy = engine.submit_order(initial, side="buy", qty=1, kind="market").state
    opened = engine.process_tick(buy, Tick.at(buy, 3, "21002", 3, "sell"))
    assert opened.fills[0].price == D("21002.25")
    assert opened.state.unrealizedPnl == D("-0.50")
    assert opened.state.equity == D("49998.90")
    sell = engine.submit_order(opened.state, side="sell", qty=1, kind="market", reduceOnly=True).state
    closed = engine.process_tick(sell, Tick.at(sell, 4, "21012.50", 1, "buy"))
    assert closed.fills[0].price == D("21012.25")
    assert closed.state.balance == closed.state.equity == D("50018.80")
    assert closed.state.fees == D("1.20") and closed.state.netQty == 0
    assert initial.balance == D("50000") and initial.netQty == 0
```

- [x] 将下表各行写成独立参数化断言，先跑失败再实现。每个订单保留图表 instrumentId 供展示，按 contractInstrumentId 归并持仓和分配同笔可用量，保存确定的合约条款、排队序号、订单版本和接收边界。无效价格、非整数手数、过期版本和跨合约请求拒绝且不扣费。

| 操作 | 规则与预期 |
| --- | --- |
| 市价 / 限价 | 买市价加一跳，卖市价减一跳。买限价仅主动卖且成交价低于限价，卖限价仅主动买且高于限价，按委托价成交。触价、同向、unknown 均不能触发限价 |
| 共享成交量 | 所有合格市价与限价按排队序号 FIFO 共用 size，每次取剩余量和可成交量的较小值。2+2 遇 3 只成交 2+1。成交不足的市价余量等下一笔 |
| 撤改 | 减少剩余量保留顺位，改价或增加剩余量重新排队并刷新接收边界。部分成交 2 手后撤剩余 1 手，状态 cancelled，filledQty=2、remainingQty=0，保留原始委托量和撤销量 |
| 加仓与平仓 | 同向按数量加权均价，部分平仓剩余均价不变。已实现毛利 = (成交价 − 原均价) × 原方向符号 × 平仓量 × multiplier。平仓归零清均价；多空镜像测试 |
| 反手 | 普通反向单先平旧仓，超额按同一成交价建反向仓，按实际成交总手数收一次费。例如多 2 卖 3 后空 1。平仓按钮始终 reduceOnly，成交时按可平量再裁剪，无仓即撤余，重复紧急指令不能反开 |
| 账户 | 每成交一手每边扣 feePerSide。balance = 初始资金 + 累计已实现毛利 − 累计费用，equity = balance + 全部浮盈亏。浮盈亏按各合约最后有效价，内部保留精度，汇总展示到分 |
| 日切 | dailyPnl = 当前权益 − 当日初始权益。按 CME 返回的交易日切换，跨日第一笔更新标记前以昨日最后有效权益建基准，首次用初始余额，重启不重置。测夏令时、周末、维护和提前收市 |
| 失联 | disconnected、stale、gap、overflow 时禁止开仓、加仓、增量及改入场价。撤单、减量可用，紧急平仓保持 pending，恢复后才按有效新逐笔撮合。一个品种恢复不解除另一个品种限制 |
| 换月 | contract_changed 冻结旧合约标记，旧单旧仓 isolated，新月不触发旧单。允许撤旧单，人工结算需明确旧合约、合法价格、数量和确认，原子撤旧余单并按输入价结算旧仓、记录费用和来源，不加市价滑点，重复请求不重复入账 |

- [x] 重跑测试，逐项核对手续费、空头盈亏、标记不跨品种、部分反手和紧急平仓。提交 `feat(trading): implement deterministic fills and accounting`。

### Task 4: SQLite 整笔事务与故障恢复

**文件**　新建 `modules/trading/backend/ledger.py`、`tests/unit/trading/test_ledger.py`。输入为任务 3 的 ChangeSet 和会话标识。一个会话串行写入，连接启用 WAL、外键，使用显式事务。

- [x] 先写下面的事务故障测试。执行 `& $py -B -m pytest tests/unit/trading/test_ledger.py -q -o addopts=`，预期缺事务辅助函数。

```python
import sqlite3
import pytest
from modules.trading.backend.ledger import transaction

def test_second_insert_rolls_back_first(tmp_path):
    db = sqlite3.connect(tmp_path / "ledger.db", isolation_level=None)
    db.execute("CREATE TABLE fills(id INTEGER PRIMARY KEY)")
    with pytest.raises(sqlite3.IntegrityError):
        with transaction(db):
            db.execute("INSERT INTO fills VALUES (1)")
            db.execute("INSERT INTO fills VALUES (1)")
    assert db.execute("SELECT COUNT(*) FROM fills").fetchone()[0] == 0
    db.close()
```

- [x] `transaction(db)` 用 BEGIN IMMEDIATE、COMMIT，异常含提交失败时如仍在事务内则 ROLLBACK 后重抛。`LedgerStore` 建表 accounts、orders、fills、positions、marks、session_checkpoints、requests、events、snapshots。所有记录按 sessionId 分区，金额存十进制文本，订单和成交编号会话内唯一。
- [x] `apply_tick_atomic(session_id, tick, changes)` 在该事务内校验当前版本与水位，写入**全部**订单和 fills、持仓、标记、余额、费用、日初权益、事件及对应流的 checkpoint。无成交也推进。去重键为 `(sessionId, contractInstrumentId, contractId, generation, sequence)`，同一笔的多个 fill 追加 fillIndex 区分。不得把单独 fill 当做进度提交单位。实时流只保存必要的成交、标记和进度，不持久化原始行情。
- [x] `apply_command_atomic(session_id, request_id, payload, changes)` 同事务保存请求规范化参数、结果、委托和事件，唯一键 `(sessionId, requestId)`。撤改、人工结算、暂停和快照也使用事务。`load(session_id)` 还原已提交状态，`replay_verify(session_id)` 从有序成交重算余额、持仓和手续费，从命令事件核对挂单及撤余量。
- [x] 在真实 LedgerStore 上跑 multi_order_allocation。用 SQLite 测试触发器让第二条成交写入失败，另测提交失败。断言两笔都未落库、所有表和水位未变、上层没有成交广播。移除测试故障后同文件重开并重试，只成交 2+1。再测零成交进度、部分撤单、重启后重复请求、不同参数冲突和跨日基准。重跑测试并提交 `feat(trading): persist whole ticks and command receipts atomically`。

### Task 5: 会话、时钟、分支与恢复

**文件**　新建 `modules/trading/backend/sessions.py`、`tests/unit/trading/test_sessions.py`、`modules/trading/backend/ingress.py`、`tests/unit/trading/test_ingress.py`。`Sessions(path)` 管理账本和每个会话的串行队列。方法输入采用下表，内部 Python 方法返回 Pydantic 模型，外部以同名字段序列化。

| 接口 | 输入与约束 | 结果 |
| --- | --- | --- |
| open | mode 为 demo、live_sim、replay，可指定已有 sessionId。实时模拟只允许一个，回放由调用方绑定所有者 | sessionId、mode、clock、revision、state |
| feed_tick | sessionId、tick，仅所属 replay。以流键去重，拒绝越过已处理时钟的迟到输入 | queued 或 duplicate，未推进时不可成交 |
| advance_to | sessionId、at，回放时钟只向前。按 exchangeTime、入队序号稳定处理所有时间 ≤ at 的逐笔，成功后推进时钟 | clock、revision、processed |
| snapshot | sessionId、name，保存版本、时钟、已处理事件号、订单及顺位、持仓、账户、费用、条款、日初值、标记、每流进度及请求结果 | snapshotId、clock、eventIndex |
| branch | sessionId、at，仅 demo/replay，从最近不晚于 at 的快照重放到目标时刻，拒绝超出历史范围 | 独立新 sessionId，原账本、报告不变 |
| restore | snapshotId，校验所有者、模式和版本，只恢复到隔离会话。实时模拟重启仅从原库加载 | 新 sessionId、clock、revision |

- [x] 将下面的前向时钟测试写入测试文件，运行 `& $py -B -m pytest tests/unit/trading/test_sessions.py -q -o addopts=`，预期缺 Sessions。

```python
import pytest
from modules.trading.backend.sessions import Sessions

def test_replay_time_and_branch_are_independent(tmp_path):
    sessions = Sessions(tmp_path / "book.db")
    source = sessions.open(mode="replay", clock="100")
    sessions.snapshot(source.sessionId, name="start")
    sessions.advance_to(source.sessionId, at="300")
    with pytest.raises(ValueError, match="clock"):
        sessions.advance_to(source.sessionId, at="200")
    branch = sessions.branch(source.sessionId, at="200")
    assert branch.sessionId != source.sessionId and branch.clock == "200"
    assert sessions.snapshot(source.sessionId, name="end").clock == "300"
    sessions.close()
```

- [x] 实现 `open(mode, sessionId=None, clock=None)` 及表中方法，外部传入 clock 仅限 replay 初始化。回放记录初始快照与每条已提交事件的逻辑时间、顺序号、成交及状态差异，包括提交、改撤、费用、标记、日切、隔离。快照或分支不带未来行情队列、未来请求和未来订单。续练时由调用方按已处理水位继续 feed_tick，相同时刻只补未消费的序号。
- [x] 在线订单接收与逐笔处理在同一会话串行化。提交时记录 Market 接收时钟边界与流进度，撮合同时要求新水位且 receivedAt 严格晚于订单受理时间，排除下单前已入队的旧逐笔。T 使用同一个受控时钟，回放按事件时间和同一时刻的确定性先后顺序。重开、重连均拒绝失效的上游代次和旧订阅实例。重复请求先查原回执，参数冲突拒绝，再校验新请求。
- [x] 先为 Trading 消费端写以下确定性测试。执行 `& $py -B -m pytest tests/unit/trading/test_ingress.py -q -o addopts=`，首次应缺 Ingress。每个实例只处理一个实际合约流，测试用整型纳秒，生产从消息解析。

```python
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
```

- [x] 复用 SDK 的订阅接口，Trading 每条流独立读取、非阻塞入有界队列，撮合与 SQLite 写入由会话串行执行，数据库操作放到专属工作线程，禁止阻塞读取循环。T 使用受控时钟，容量和时效可注入，回放不按系统时间判陈旧。记录深度、峰值、接收延迟、最早排队时长、最后处理时间及丢弃数。SDK 自身队列没有容量上限，入队和出队都须检查行情年龄。
- [x] 满队列立即标记 overflow，超时标记 stale，缺号标记 gap。异常状态独立通知，不排在积压逐笔之后。冻结该流，作废未开始处理的旧消息并关闭旧订阅，新订阅设置本地代次和初始水位。上游已共享时 generation 可不变，禁止旧订阅残留进入新队列。已进入事务的整笔须明确提交或回滚。connected 不解锁，等新水位后的有效逐笔。模拟写入受阻再放行，验证旧积压零成交、另一品种未误禁、重订不补撮和首笔只处理一次。重跑 ingress 和 sessions 两个测试文件。
- [x] 事务成功后才替换内存并发布事件。写入失败维持原状态和待处理订单，单独发错误状态，暂停该流后续处理，先恢复失败项或明确进入 gap，禁止越过错误继续撮合。测试并发同 requestId、相同键不同内容、写入失败零成交广播、旧队列和同序号跨品种。
- [x] 用纽约时间 09:30 开仓、09:35 加仓、09:40 挂单、09:45 撤单、09:50 平仓测试。09:42 分支仍有仓和挂单，不可见后续撤单及平仓，原会话已平。验证同刻多事件、向前暂停续练、覆盖 live_sim 被拒及恢复后相同输入产生相同结果。重跑任务 3–5 测试并提交 `feat(trading): isolate sessions and replay as-of state`。

### Task 6: 模块清单、公开契约和工作区生命周期

**文件**　新增 `modules/trading/talyx.module.json`、`modules/trading/parity.json`、`backend/entry.py`、`backend/routes.py`、`backend/subscriptions.py`、`backend/demo.py`、`tests/unit/trading/test_lifecycle.py`、`tests/platform/test_trading.py`。扩展 Trading 的 `backend/models.py` 和 `sessions.py`，生成 Trading 契约。将 `trading: day-trading` 加入 `tests/governance/test_manifests.py` 的官方预设预期，扩展 `web/src/shell/workspacePresets.test.ts`。

- [x] 先写真实模块测试。用 `tests.platform.harness.running` 指向仓库真实模块，默认 `real_modules` 会替换 Market。执行 `& $py -B -m pytest tests/platform/test_trading.py -q -o addopts=`，预期尚无 Trading 契约。

```python
from tests.platform.harness import REPO, run, running

def test_two_workspaces_share_one_live_account(tmp_path):
    async def scenario():
        async with running(tmp_path, official_root=REPO / "modules",
                           only={"market", "chart", "trading"}) as host:
            a = await host.workspace("A")
            b = await host.workspace("B")
            first = await host.call("trading.session.open", {"mode": "live_sim"}, workspace=a)
            second = await host.call("trading.session.open", {"mode": "live_sim"}, workspace=b)
            assert first["sessionId"] == second["sessionId"]
    run(scenario())
```

- [x] 以下为最终清单。任务 6 先只写 backend 入口，保留面板与预设声明供治理和目录测试，任务 7 创建前端文件时再写入 frontend 入口并重新生成契约。只将 main 设为 launcher。验证 Chart 缺失、禁用、未就绪时预设不出现在可选列表，`presetCatalog.issues` 保留原因，Trading 仍可读取账户。

```json
{
  "manifestVersion":5,"id":"trading","name":"Trading","version":"0.1.0",
  "entries":{"backend":"backend.entry","frontend":"frontend/module.tsx"},
  "requires":{"market":{},"chart":{"optional":true}},
  "panels":{"main":{"title":"模拟下单","launcher":true},"account":{"title":"账户与持仓"},"fills":{"title":"市场与个人成交"}},
  "presets":[{
    "id":"day-trading","title":"日内交易",
    "panels":[
      {"id":"chart","type":"chart.main","state":{"version":1,"preset":"three-chart","symbol":"xcme:MNQ","timeframes":["1m","30m","5m"]}},
      {"id":"order","type":"trading.main"},{"id":"account","type":"trading.account"}
    ],
    "layout":{"orientation":"vertical","children":[
      {"orientation":"horizontal","weight":0.72,"children":[{"panel":"chart","weight":0.74},{"panel":"order","weight":0.26}]},
      {"panel":"account","weight":0.28}
    ]}
  }]
}
```

- [x] 在 entry 注册任务 5 的六个 `trading.session.*` 动作和下表接口。已有会话的订单和结算写请求带 sessionId、requestId，工作区从调用上下文取得。新建会话和只读查询按任务 5 参数执行。人工结算仅允许 user。后端按工作区订阅 `chart.selection`，按活动版本拉取 `market.instruments.get` 及 `market.instruments.terms`，核对时刻、合约有效区间和交易日。选中变化时先发布条款加载中状态并作废旧版本，在会话队列内提交开仓前，按调用工作区查询 `chart.selection_current({})`，核对 panelId、mountId、chartId、revision、instrumentId，再按会话时钟确认 contractInstrumentId、contractId 和有效期。校验成功作为该次请求的选中依据，失败或超时拒绝，不自动转给另一品种。Trading 后端是下单上下文的唯一发布方。前端的本地查询只用于阻止过期提交。对旧响应、无行情、无条款、无选图和版本冲突给出明确原因。

| 公开接口 | 输入与输出 |
| --- | --- |
| trading.orders.submit | 新开仓传 panelId、mountId、chartId（均来自选中图）、selectionRevision、instrumentId、contractInstrumentId、contractId、side、qty、kind、可选 limitPrice，校验后返回订单与版本。持仓行平仓传 positionId、contractId、reduceOnly=true，按原持仓校验，不受其他图切换影响 |
| trading.orders.cancel / amend / list | 撤改带 orderId 与 expectedVersion，改价和剩余量单独校验。list 按 sessionId、状态返回当前订单和成交/剩余量。取消全部经确认后逐个撤销，逐项返回失败原因 |
| trading.account.summary / positions / fills | 按 sessionId 读取余额、权益、毛利、费用、浮盈亏、dailyPnl、持仓、订单关联的个人成交。只读切换不改变下单账户 |
| trading.account.settle_isolated | 仅用户确认，传 contractId、positionId、expectedVersion、settlePrice、qty。校验隔离状态、剩余量和价格，返回结算成交 |
| trading.events | 参数 sessionId、panelId、mountId（本交易面板）、mode（active/readonly），工作区取自调用上下文。首帧给已提交快照，分开维护账户 revision 与工作区 selectionRevision，只向本工作区推送自己的选中与条款、行情状态、市场打印、个人成交、订单、持仓、账户及暂停原因。断线重订以快照对齐，不重复记成交 |

- [x] `subscriptions.py` 以 `trading.events` 的存活订阅管理引用。每次一条面板流存活期间只登记一次，收到通知或刷新状态不得重复计数。仅已绑定账户的 active 面板登记，readonly 不开行情、不延续撮合，不能仅凭请求里的 mode 提升权限。按 (sessionId, workspaceId, panelId, mountId) 记当前订阅实例，重连以新实例替代旧实例，旧流的 finally 只允许释放自己。模块间公共读取不得创建虚假交易面板。
- [x] 通过公开 SDK 注册流，采用以下清理结构。定义 `subscriptions.bind` 分配含唯一实例号的引用并校验所属工作区，`watch` 先返回快照再返回增量，`release_if_current` 按实例比较后移除。接入 `platform.workspace.changes` 清理已关闭工作区残留。切窗、拖动、重新停靠和同面板短暂重挂载合并重绑，失去最后引用时先阻止新撮合，确认关闭后停订并持久化。意外断连须按暂停恢复规则处理，不得用超时窗口继续后台撮合。

```python
@module.stream("events")
async def events(params: EventParams, call: Call) -> AsyncIterator[TradingEvent]:
    """Committed account updates and this workspace's current selection."""
    ref = await subscriptions.bind(call.workspace_id, call.call_id, params)
    try:
        async for message in subscriptions.watch(ref):
            yield message
    finally:
        await subscriptions.release_if_current(ref)
```

- [x] 在 backend/models.py 定义上表的 EventParams 和 TradingEvent 联合类型，在 entry.py 导入 AsyncIterator、SDK Call 及两个模型。每会话一套撮合，按实际合约对所有选中品种、持仓、挂单取并集。不同窗口选中 NQ 与 MNQ 时互不覆盖。Market 上游按实际合约复用，接入任务 5 的 Ingress，订阅失效立即更新健康状态。
- [x] 创建 Trading 的 parity.json，登记实际声明的全部用户可调且 AI 不可调动作（含会话、订单、账户）和私有 `POST /demo/control`。例如 `"trading.orders.submit":{"userOnly":"User-confirmed simulated orders change the local account."}`。不为纯模块动作或公开流添加虚构条目。生成 Trading 契约后跑完整治理和平台测试。
- [x] 最后一个交易工作区有持仓或挂单时，提前登记 `ctx.activity(workspace_id, title)`，关闭弹窗读取标题，`progress()` 不会改标题。用独立提示记录，数量变化时先登记新标题再 `finish()` 旧记录，退出最后工作区条件或无挂单且无持仓时释放。不将撮合工作线程挂到提示记录上。最后一个面板由任务 7 的 `prepareLeave("close")` 事前确认。取消不改变状态。确认且引用归零后停止上游、保存委托和仓位、进入 `paused_waiting_new_trade`。进程异常重启同样等待，connected 本身不恢复，按流收到有效新逐笔后才变 active。
- [x] `demo.py` 仅在本模块数据目录有 trading_demo 且 Market 的 F 控制可用时启用。私有 `/demo/control` 只接受已绑定 demo、场景键、stepId 和 reset/next/retry/status，读取固定脚本，禁止任意文件路径、SQL 或向其他账户注入。T 按 ID 委托 Market 推 F 或 T 自定义事件，每步等待 Trading 对应水位提交或对应状态确认，再返回时间、游标、水位与账户版本。超时停留原步骤，按同一 stepId 查询/重试，不重复发单。持久化游标，重启先恢复原场景，禁止自动重置。切换或重置先确认并创建独立会话。同一隔离目录每次只驱动一个 demo 会话，所有已附加的演示面板同步切换并重订新会话，实时模拟和只读窗口不切换。未收到新行情时拒绝普通开仓，快照恢复后在异常注入前先推一笔不穿价的有效逐笔激活。
- [x] 写平台和单元测试覆盖下表。先生成契约，再跑治理、平台和预设测试，提交 `feat(trading): expose account APIs and manage panel subscriptions`。

| 场景 | 必须断言 |
| --- | --- |
| A 和 B 各开两个交易面板，复制、拖动、切窗 | 同账户一套撮合、同品种一份上游，副本不复制账本。关 A 或只关 B 下单面板不暂停 |
| A 选 MNQ，B 选 MNQH2026 | 两个图表 ID 和原品种 ID 分开，实际合约相同。只开一次上游，一笔行情满足两张订单仍只分配一次 size，合并为一个净持仓。关闭一个窗口不丢另一窗口行情 |
| 切 NQ 后 MNQ 尚有挂单和持仓 | 仍收到 MNQ，NQ/MNQ 同序号各一次，MNQ 断流不阻断 NQ |
| 最后面板、最后工作区、取消、异常退出 | 旧流迟到取消、窗口断连和同 mountId 重连不泄漏或误删引用，替换活动记录后仅剩一条且数量正确、取消继续、确认后停订、原库重开等待、暂停期间零成交 |
| 快切与权限 | 暂扣 Chart 上报时点击旧按钮不得发单，已上报但 Trading 尚未收到流更新时后端拒绝。NQ 慢响应不得覆盖 MNQ，旧选中提交拒绝。AI、脚本、跨 session、非 demo 控制和向 live_sim 注入或恢复均失败，前后账本相同 |
| 无 Chart | 前端模拟 disabled、failed、未就绪和缺失，验证隐藏预设及原因。Host 用 `only={"market","trading"}` 验证未启动 Chart 时账户可读、不能开仓；另用缺少 Chart 的临时模块目录验证缺失，不修改日常安装 |
| 真实 Host | 另在 tmp_path/data/modules 下按任务 8 放置 F、T 和启用标记。通过真实流执行单步、重复 stepId、两工作区、断流恢复，重启前后核对上游订阅数、成交 ID 与账本 |

```powershell
& $py -B scripts/contracts/generate.py trading
& $py -B -m pytest tests/unit/trading tests/platform/test_trading.py -q -o addopts=
Test-TraderAContracts
npm.cmd --prefix web test -- src/shell/workspacePresets.test.ts
```

### Task 7: 下单、账户及隔离演示控制

**文件**　更新 `modules/trading/talyx.module.json` 的前端入口，新增 `modules/trading/frontend/` 下的 `module.tsx`、`api.ts`、`OrderPanel.tsx`、`AccountPanel.tsx`、`FillsPanel.tsx`、`DemoControls.tsx`、`styles.ts`、`OrderPanel.test.tsx`、`AccountPanel.test.tsx`、`FillsPanel.test.tsx` 和 `DemoControls.test.tsx`。使用 SDK 和生成契约，普通公开动作用 createClient，公开流用 ctx.streams.subscribe，指定目标的面板动作用 ctx.actions.call，私有 HTTP 仅调用本模块路由。

- [x] 在 OrderPanel.test.tsx 写下面的测试。执行 `npm.cmd --prefix web test -- ../modules/trading/frontend`，预期缺 api.ts。Vitest 默认 Node，采用纯函数测试与 React 服务端渲染断言，交互在真实窗口复核。

```tsx
import { expect, it } from "vitest";
import { canSubmit } from "./api";

it("rejects stale terms and blocks a second submit", () => {
  const ready = { selected: 7, termsRevision: 7, active: true, pending: false };
  expect(canSubmit(ready)).toBe(true);
  expect(canSubmit({ ...ready, termsRevision: 6 })).toBe(false);
  expect(canSubmit({ ...ready, pending: true })).toBe(false);
  expect(canSubmit({ ...ready, selected: null })).toBe(false);
});
```

- [x] 在 api.ts 处理交易快照和版本，`canSubmit` 仅当选中版本非空且与条款一致、active 且无提交中请求时成立，组件另校验数量、价位、账户及连接。收到切图提示立即清旧报价并禁用，提交时冻结请求参数，超时重试复用 requestId，迟到结果归原订单，不改新图表单。
- [x] 开仓按钮显示方向、手数和具体合约，例如“买入 1 手 MNQH2026”。点击时先锁定按钮，取 `ctx.platform.panels.list("chart.main")` 中与选中 panelId、mountId 一致的目标，调用 `ctx.actions.call("chart.selection_state", {}, {target})`。若目标消失、pending、版本或选图不匹配、调用失败，立即中止并显示刷新原因，不能自动重发为另一品种。即使本地通过仍须后端复核。持仓行仅减仓用原持仓校验，不依赖当前图。
- [x] 注册 `trading.main`、`trading.account`、`trading.fills`。每个交易面板用自己的面板上下文订阅一次 `trading.events`，上送来自 ctx.panelRef 的 panelId、mountId 和绑定的交易 sessionId（不能用窗口的 panelRef.sessionId 代替）。SDK 在销毁作用域时自动取消订阅，禁止依赖在 dispose 中发 HTTP。收到 onEnd、onReopen 或会话切换时禁用提交，重取快照并刷新版本后再解锁。切换只读标签不改变活跃账户的引用。
- [x] 保存布局不保存账本。面板关闭前通过同步 `prepareLeave("close")` 基于最新本地快照返回 confirm 和挂单、持仓、暂停信息。仅剩最后面板且有风险时触发，工作区关闭沿用平台活动确认，避免双弹窗。测取消、确认、批量关闭、切窗以及失联重开。不确定是否为最后引用时先核对状态再关闭。
- [x] 下单面板提供“打开账户”“打开成交窗口”，已有同账户面板时激活，否则新建。同一工作区只绑定一个活动下单账户，辅助函数按当前工作区的面板类型定位，独立成交面板分别展示市场打印与个人成交（含订单号、费用、时间和来源）。预设只创建三图、下单和底部账户，允许用户再打开并停靠独立成交面板。

```tsx
import type { ModuleContext } from "@talyx/sdk";

export async function showTradingPanel(
  ctx: ModuleContext, type: "trading.account" | "trading.fills",
) {
  const panels = ctx.platform.panels;
  const existing = panels.list(type)[0];
  if (existing) panels.activate(existing);
  else await panels.open({ type });
}
```
- [x] 下单面板常显演示/实时模拟标识、账户摘要、数据源、最后行情时间、连接与保存状态。品种跟随选图，显示具体合约和跳值，支持买卖、手数、市价/限价、提交锁、拒绝原因、待成交及部分成交。市场打印和个人成交分开。无图或不支持的品种禁止开仓，保留管理已有仓位的入口。
- [x] 底部持仓、挂单、成交、账户四个标签展示设计第 2.3 节的本期字段。实现平仓、反手确认、隔离结算、撤改、取消全部确认、只读账户切换。紧急平仓未成交仍显示原仓位。未实现的风险和保证金指标不填假值。用 `--tx-*`，金额两位带货币符号，盈亏带符号和颜色，价格按跳动精度，时间带时区。支持深浅色、320px 下单栏和 1366×768 内部滚动。
- [x] DemoControls 仅在 T 模式显示“图表为历史样例，成交按演示逐笔推进”、场景、模拟时刻、当前撮合参考价、当前步骤、重置、下一步、重试和等待手动操作提示。Chart 继续读取 P02 的完整历史样例，T 合成逐笔不写回历史，不把 K 线收盘价当成当前撮合价。图表与交易同步回放留给 P04。写库失败使用测试记录证明。补测超时不跳步、重复点击、普通目录隐藏、账户分区、撤单确认、异常禁用原因及断流平仓状态。下列验证通过后提交 `feat(trading): add order ticket, account and isolated demo controls`。

```powershell
& $py -B scripts/contracts/generate.py trading
Test-TraderAContracts
npm.cmd --prefix web test -- ../modules/trading/frontend src/shell/workspacePresets.test.ts src/kernel/registry.test.ts src/shell/workspaceFramePanels.test.ts
npm.cmd --prefix web run build
```

### Task 8: 独立验收与证据归档

**文件**　新建 `docs/acceptance/P03/<batch>/report.md`、PNG、契约快照、测试和对账记录。验收后更新本计划、`2026-12-23-tradera-workspaces.md` 与 `2026-12-23-tradera-development-plan.md` 的状态及报告链接。

- [x] 从根目录初始化全局变量，再执行以下命令。新批次禁止覆盖旧记录，任一失败保留现场并记录原因。W 对比 P02 已通过的基线，包含两组策略、参数、数据摘要、订单数和净盈亏。

```powershell
$batch = Get-Date -Format 'yyyyMMdd-HHmmss'
$dir = "docs/acceptance/P03/$batch"
$trial = Join-Path $PWD "output/p03/$batch"
if ((Test-Path $dir) -or (Test-Path $trial)) { throw '批次已存在' }
New-Item -ItemType Directory -Path $dir -Force | Out-Null
Copy-Item docs/acceptance/report-template.md "$dir/report.md"
git rev-parse HEAD | Set-Content "$dir/commit.txt"
git status --short | Set-Content "$dir/worktree.txt"
& $py -B -m pytest tests/unit/trading tests/unit/market/test_futures_fixture.py tests/unit/market/test_live_trades.py tests/unit/chart/test_selection_stream.py tests/platform/test_trading.py tests/governance -q -o addopts= 2>&1 | Tee-Object "$dir/pytest.txt"
& $py -B scripts/contracts/generate.py --check 2>&1 | Tee-Object "$dir/contracts.txt"
foreach ($id in 'market','chart','trading') {
    Copy-Item "modules/$id/public/contract.json" "$dir/$id-contract.json"
}
npm.cmd --prefix web test -- ../modules/trading/frontend ../modules/chart/frontend/selection.test.ts ../modules/chart/frontend/chart/presetLayout.test.ts ../modules/chart/frontend/engine/sync.test.ts src/shell/workspacePresets.test.ts src/shell/workspacePersistence.test.ts src/shell/workspaceWindowController.test.ts src/kernel/registry.test.ts src/shell/workspaceFramePanels.test.ts 2>&1 | Tee-Object "$dir/frontend.txt"
npm.cmd --prefix web run build 2>&1 | Tee-Object "$dir/build.txt"
Copy-Item docs/acceptance/P02/baseline/before.json "$dir/before.json"
& $py -B tests/fixtures/tradera/run_w.py | Set-Content -Encoding utf8 "$dir/after.json"
& $py -B -c "import json,sys,pathlib; p=pathlib.Path(sys.argv[1]); a,b=[json.loads((p/f).read_text(encoding='utf-8-sig')) for f in ('before.json','after.json')]; assert a['version']==b['version'] and len(a['strategies'])==2 and a['strategies']==b['strategies']; print('W PASS')" $dir | Tee-Object "$dir/w-comparison.txt"
```

- [x] 准备两个全新目录。`$demo` 有 F、T 和显式控制标记，`$plain` 无样例。独立启动，不影响日常 Host。

```powershell
$demo = Join-Path $trial 'demo'
$plain = Join-Path $trial 'plain'
New-Item -ItemType Directory -Path "$demo/modules/market","$demo/modules/trading",$plain -Force | Out-Null
Copy-Item -Recurse tests/fixtures/tradera/futures_fixture "$demo/modules/market/futures_fixture"
Copy-Item -Recurse tests/fixtures/tradera/trading_demo "$demo/modules/trading/trading_demo"
New-Item -ItemType File -Path "$demo/modules/market/futures_fixture/p03-demo.enabled" | Out-Null
```

- [x] 终端 A 运行下列 Host 命令。重启测试只重复启动命令，复用同一 demo 目录及场景游标。完成演示后再改用 `$plain`。端口占用时两端一起调整并记录。

```powershell
$env:TALYX_DATA_DIR = $demo
$env:TALYX_DEV_BACKEND = 'http://127.0.0.1:18033'
Write-Output $env:TALYX_DATA_DIR
& $py -B -m scripts.dev_host --data-dir $env:TALYX_DATA_DIR --port 18033 --ui-url http://127.0.0.1:15176/
```

- [x] 终端 B 从仓库根目录运行前端，填入 A 打印的目录。每次切换数据目录先停止本批启动的两个进程，再同步重启。

```powershell
$env:TALYX_DATA_DIR = Read-Host '终端 A 的隔离数据目录'
$env:TALYX_DEV_BACKEND = 'http://127.0.0.1:18033'
npm.cmd --prefix web run dev -- --port 15176 --strictPort
```

- [x] 依下表顺序在真实应用操作，文件编号沿用原六张并追加六张。每一步等控制条确认已处理再继续。独立场景重新绑定空账户或指定快照，跨窗口检查、关闭重开和重启验证保持同一个会话。

| 必拍 PNG | 操作和通过条件 |
| --- | --- |
| 01-trading.png | 新建日内交易，不开 Market 面板。确认 1m/30m/5m 和底部账户，关闭品种联动，将右上图换 NQ 并选中，核对具体合约 NQH2026、演示时钟和历史图表提示。未推进该合约前显示等待行情，不用图表收盘价激活下单 |
| 08-symbol-switch.png | 选回左侧 MNQ，核对 MNQH2026、最小跳动 0.25、每跳 0.50，点击下单面板保持选择。快速往返切图不能错配 |
| 02-fill.png | single_step_market 推到 mnq-2 后市价买 1 手，推进 mnq-3，核对 21002.25、手续费 0.60、浮亏 0.50、权益 49,998.90 和分列成交 |
| 09-multi-workspace.png | B 打开同一演示账户，核对同一订单与成交编号，从演示 status 读取按实际合约统计的上游数、活动面板数和最后处理水位。B 选 MNQH2026，A 保留连续 MNQ，核对实际合约只订阅一次。再切 B 到 NQ，A 仍为 MNQ。关 B 不暂停 A，下一步的平仓仅成交一次 |
| 10-closed-position.png | A 提交平仓后推 21012.50，成交 21012.25，空仓、毛利 20.00、双边费 1.20、净利 18.80、余额和权益 50,018.80 |
| 03-partial.png | limit_partial_and_cancel 限价买 3 手。触价、unknown、同向均不成交，主动卖 2 手于 20999.75 时按 21000 成交 2 手，余 1 手 |
| 04-restored.png | 撤余量，记录订单号，保存工作区，原目录重启 Host 和前端，不点重置。核对同一订单已撤、持仓 2 手。重发原提交请求只返回原订单 |
| 05-disconnected.png | degraded_states 从 exposed 注入断流，禁止开仓、加仓、改入场价，减量、撤单仍可操作。分别复测 stale、gap、overflow |
| 12-emergency-close.png | 失联时提交紧急平仓，显示待成交和原持仓。恢复连接仍等待有效逐笔，推进后核对只平原仓，重复点击不会反开 |
| 11-contract-roll.png | contract_roll 跨换月点，核对旧单旧仓隔离、旧标记不变和人工结算入口。结算后复核费用和余额 |
| 06-lifecycle.png | 选择 lifecycle 场景，关闭其他交易工作区，先取消关闭验证可继续。再关闭最后工作区，截图展示挂单与持仓数量及暂停影响，确认关闭 |
| 07-resumed.png | 重开同一工作区，未推新成交前截图，显示暂停等待新行情、原单原仓。验证不补撮，推进对应品种一笔才恢复 |

- [x] 从普通工作区“添加模块”只打开一个 Trading 下单面板，再从下单面板分别打开账户和独立成交，重复点击定位原面板。补拍独立成交窗口、最后面板关闭、不同异常状态、人工结算结果、新行情恢复、普通目录隐藏控制、只读切换、窄屏及深浅色等实际交付功能。正常目录无 T、无 F，账户不可注入。按归档规则一项功能至少一张图，以上 12 张是最低要求。
- [x] 在真实窗口关闭所有 Chart 面板，补拍无选图禁开仓但可管理原仓的状态。官方模块默认启用，禁止把设置页禁用 Chart 当作手工验收步骤。用临时模块目录缺失 Chart、Host 仅启动 Market 和 Trading、前端模拟禁用或启动失败三类测试分别证明降级路径。记录场景及测试输出，不能把关面板当作模块缺失。
- [x] 附脱敏事件轨迹与账本核对记录，覆盖合约别名共享、同序号跨品种、消费端积压与恢复、撮合量分配、第二条成交写入失败时的整笔回滚、重启幂等、选图竞态、分支时点和越权拒绝。报告逐项写预期、实际、测试数量、异常与跳过。使用 [归档完整性检查](../../acceptance/README.md) 的 PowerShell，将 stage 设为 P03、batch 设为本次批号，逐张复核非空 PNG、可读性与报告中的独立相对引用。
- [x] 必测、截图、契约、W 和对账齐全才标通过，否则写未通过与复验条件，另建批次。只暂存证据目录和本阶段三份文档，确认无日常数据及密钥后执行以下提交。

```powershell
git add -- $dir docs/superpowers/plans/2026-12-23-p03-trading-core-live-trades.md docs/superpowers/plans/2026-12-23-tradera-workspaces.md docs/superpowers/plans/2026-12-23-tradera-development-plan.md
git diff --cached --check
git commit -m "docs: record P03 trading acceptance evidence"
```
