# P03 交易核心、逐笔行情契约与手动模拟 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 交付 Trading 模块的手动模拟下单、逐笔撮合、账本持久化、会话隔离与工作区生命周期，同时交付 Market 公开逐笔流 `market.live_trades` 和 Chart 活动选中流 `chart.selection`，使离线样例和后续实时数据源共用同一交易接口。

**Architecture:** Market 新增 `market.live_trades` 公开流并由 `futures_fixture` 提供离线推送与状态注入；Chart 新增不含任何交易词汇的通用活动选中流 `chart.selection`；Trading 作为新官方模块（强依赖 `market`，可选依赖 `chart`）实现纯确定性撮合引擎、SQLite 原子账本、按 `(sessionId, generation, sequence)` 幂等的会话管理、引用计数上游订阅以及基于平台 `activity` 的关闭提示与暂停恢复机制，并提供“日内交易”预设及下单/账户面板。

**Tech Stack:** Python 3.13、Pydantic、SQLite (WAL)、pytest；React、TypeScript、Dockview、@talyx/sdk、vitest。

**Spec:** `docs/superpowers/plans/2026-12-23-tradera-workspaces.md`（第 2.3、2.8、2.9、2.10 节，第 3–4 节契约与依赖规则，第 7.3、7.5 节 T 样例与数值，第 8 节 P03）

## Global Constraints

- 只依赖 P01、P02 与当前仓库已交付能力；不依赖 Review、图形化交易、保护单（P05）、Tick-Stream 实时数据源（P06）或 AI 权限扩展（P10）。
- 严格遵守无环依赖：Market 不依赖 Trading；Chart 不依赖 Trading；Trading 依赖 Market，并声明可选依赖 `chart`（`{"optional": true}`），Chart 不可用时隐藏“日内交易”预设。
- 交易写操作（`trading.orders.submit`、`cancel`、`amend`）声明 `callers=["user", "module"]`，禁止 AI 或外部脚本直接越过用户下单。
- 同一数据目录仅保留一个实时模拟账户（`live_sim`）；演示账户（`demo`）与实时行情模拟账户账本分开保存，切换账户只读展示，不复制账本。
- `market.live_trades` 订阅后只推送新成交，不回放历史。
- 写库失败不得广播成交，内存状态与磁盘事务保持一致，订单维持未成交/待处理；重启后余额与已提交成交记录完全一致。
- 所有面板使用项目现有 `--tx-*` 设计 token，金额保留两位小数，价格按合约最小跳动格式化，时间带时区标签；禁用按钮必须展示原因。
- 每项先写失败测试，再做最小实现，再运行治理（`test_boundaries.py`、`test_manifests.py`）、契约生成与检查（`scripts/contracts/generate.py --check`）及前端构建。

## Review Focus

- **重复逐笔与重复提交幂等：** 同一 `(sessionId, generation, sequence)` 的逐笔重复送达不重复成交；相同 `requestId` 的 `trading.orders.submit` 重复调用只生成一个订单并返回既有订单。
- **同笔成交量多单分配：** 同一笔逐笔的 `size` 在多个符合条件的限价挂单间按委托时间顺序扣减，总量只分配一次，不能被多个挂单重复吃满。
- **写库失败原子回滚：** 成交写入 SQLite 失败时，内存订单/持仓/余额必须回滚且不向前端广播成交；重启后从账本恢复的余额与已持久化成交完全一致。
- **异常行情与换月隔离：** `disconnected` / `stale` / `gap` / `overflow` 期间禁止新开仓、加仓和修改入场价格，但允许撤单、减少入场挂单数量、提交紧急平仓（状态为待成交，不显示已平仓）；`contract_changed` 时隔离旧单旧仓，禁止按新月价格自动成交，并提供人工结算入口。
- **多工作区引用计数与最后关闭生命周期：** 多个工作区打开同一模拟账户时只维持一份 `market.live_trades` 订阅和一套撮合，不重复成交；最后一个交易工作区关闭前通过平台 `activity` 提示挂单与持仓，确认后停止订阅并暂停新单、保留订单与持仓；重开后处于“暂停等待新行情”状态，不回放暂停期间消息，等对应品种新成交再恢复。
- **多图选品与跨品种隔离：** 下单品种严格跟随当前选中图表，切换图表同步品种与合约条款，不存在跨品种价格映射；无选中图表时禁用提交并提示原因。

## 文件与任务分工

| 任务 | 主要改动 | 验证 |
| --- | --- | --- |
| 0 | 准备 T 演示账户样例（`trading_demo`）与前置回归检查 | T 清单完整，P02 与治理基线通过 |
| 1 | Market `market.live_trades` 公开流与 `futures_fixture` 离线流/状态注入 | 订阅不回放历史、单步逐笔、异常状态与契约检查 |
| 2 | Chart `chart.selection` 通用活动选中流（无交易词汇） | 多图/多面板切换活动图实时推送，无循环依赖 |
| 3 | Trading 核心撮合引擎与 SQLite 原子账本（`matching.py`、`ledger.py`） | 滑点/手续费/权益、限价穿价部分成交、同笔分配、写库失败回滚、换月隔离 |
| 4 | Trading 会话、幂等、生命周期、公开契约与 `talyx.module.json` | 引用计数订阅、最后工作区关闭暂停与重开等待、预设校验与边界检查 |
| 5 | Trading 下单面板与底部账户/持仓/挂单/成交面板 | 选图同步、市场成交与个人成交分列、异常状态禁用与撤单、前端测试与构建 |
| 6 | 真实应用逐项验收、6 张必拍截图与证据归档 | 5 组必测项全部实测通过并归档报告 |

所有路径相对仓库根目录。每个任务在对应测试通过后单独提交，只暂存本任务相关文件。

---

### Task 0: 准备 T 演示账户样例与前置基线确认

**Files:**
- Create: `tests/fixtures/tradera/trading_demo/manifest.json`
- Create: `tests/fixtures/tradera/trading_demo/scenarios.json`
- Verify: `tests/unit/market/test_futures_fixture.py`、`tests/governance/test_boundaries.py`、`tests/governance/test_manifests.py`

**Interfaces:**
- Consumes: P02 已交付的 `tests/fixtures/tradera/futures_fixture/manifest.json` 与 `trades.jsonl`。
- Produces: T 演示账户固定种子（初始 50,000 美元、MNQ 每手每边手续费 0.60 美元、市价单不利滑点 1 跳、单步逐笔、限价部分成交、失联/陈旧/缺口/溢出、重复请求、写库失败、换月隔离和命名快照）。

- [ ] **Step 1: 核对前置测试与治理基线**

```powershell
& .\.venv\Scripts\python.exe -B -m pytest tests/unit/market/test_futures_fixture.py tests/governance/test_boundaries.py tests/governance/test_manifests.py -q -o addopts=
& .\.venv\Scripts\python.exe -B scripts/contracts/generate.py --check
```

Expected: 全部 PASS。

- [ ] **Step 2: 创建 T 样例清单与场景定义**

创建 `tests/fixtures/tradera/trading_demo/manifest.json`，固定：
- `version: 1`、`accountType: "demo"`、`initialBalance: "50000.00"`、`currency: "USD"`、`marketSlippageTicks: 1`；
- 合约规则引用 F 的 MNQ/MES/NQ/ES 参数（MNQ：`tickSize: "0.25"`、`multiplier: "2"`、`tickValue: "0.50"`、`feePerSide: "0.60"`）；
- 核心数值断言：
  - `market_buy_after_tick2`: 下一笔 `21002` 成交于 `21002.25`，手续费 `0.60`，浮亏 `-0.50`，权益 `49998.90`；
  - `limit_partial_fill`: 挂买 3 手限价 `21000`；触价 `21000` 不成交、方向 `unknown` 不成交、主动卖 2 手于 `20999.75` 时按 `21000` 成交 2 手（剩余 1 手），撤余量后持仓 2 手、挂单状态 `cancelled`。

创建 `tests/fixtures/tradera/trading_demo/scenarios.json`，包含：
- `single_step_market`（F 前三笔，第 2 笔后买 1 手 MNQ）；
- `limit_partial_and_cancel`（独立 3 手限价买单 + 触价/未知方向/穿价 2 手 + 撤余量）；
- `multi_order_allocation`（两张同价限价买单共享同一笔主动卖出 `size`）；
- `degraded_states`（依次注入 `disconnected`、`stale`、`gap`、`overflow`）；
- `contract_roll`（沿用 F 换月点 `2025-12-14T23:00:00Z` 触发 `contract_changed`）；
- `named_snapshots`（空账户快照与含持仓/挂单/最后序号的命名恢复快照）。

- [ ] **Step 3: 提交 T 样例**

```bash
git add tests/fixtures/tradera/trading_demo/manifest.json tests/fixtures/tradera/trading_demo/scenarios.json
git commit -m "test: add P03 T trading demo fixture manifest and scenarios"
```

---

### Task 1: Market 公开逐笔流 `market.live_trades` 与 `futures_fixture` 离线实现

**Files:**
- Create: `modules/market/backend/live_trades.py`
- Modify: `modules/market/backend/models/actions.py`
- Modify: `modules/market/backend/app.py`
- Modify: `modules/market/backend/entry.py`
- Modify: `modules/market/backend/sources/futures_fixture.py`
- Regenerate: `modules/market/public/contract.json`、`modules/market/public/ts/types.tsx`、`modules/market/public/python/client.py`
- Test: `tests/unit/market/test_live_trades.py`

**Interfaces:**
- Consumes: `Market` 实例、`FuturesFixtureSource`、`Instrument` 模型、`@module.stream()`。
- Produces:
  - `@module.stream("live_trades")`: 参数 `LiveTradesParams(instrumentId?: str, symbol?: str, contractId?: str)`；输出 `LiveTradesStreamItem` 联合类型：
    - `LiveTradeMessage`: `{ type: "trade", instrument: str, contractId: str, sourceKind: "fixture" | "live", generation: int, sequence: int, exchangeTime: str, receivedAt: str, price: str, size: str, aggressorSide: "buy" | "sell" | "unknown", tradeId?: str | null }`
    - `LiveTradeStatusMessage`: `{ type: "status", state: "connected" | "disconnected" | "stale" | "gap" | "overflow" | "contract_changed", instrument: str, contractId?: str | null, previousContractId?: str | null, generation: int, sequence?: int | null, reason?: str | null, at: str }`
  - `LiveTradesHub`（挂在 `market.live_trades`）：按 `(instrumentId, contractId)` 引用计数复用上游订阅；订阅建立时仅发送 `connected` 状态，**绝不回放历史逐笔**；仅当 `futures_fixture` 已注册时允许通过内部/受控 fixture 驱动方法推进单步逐笔或注入异常状态（普通环境无此源时拒绝）。

- [ ] **Step 1: 写失败测试**

创建 `tests/unit/market/test_live_trades.py`：

```python
async def test_live_trades_does_not_replay_history_on_subscribe(fixture_market):
    # 订阅 MNQ live_trades，先收到 connected 状态；在未推新成交前不收到任何历史逐笔。
    # 推进第 1 笔新成交后，收到 sequence=1、sourceKind="fixture"、aggressorSide="buy" 的 trade 消息。

async def test_live_trades_shares_upstream_and_isolates_status_events(fixture_market):
    # 两个订阅者订阅同一 MNQ 时共享 1 份上游引用计数；退订一个后仍维持 1 份，全部退订后归零。
    # 注入 disconnected / stale / gap / overflow / contract_changed 时，订阅者按顺序收到对应 status 消息。

async def test_live_trades_requires_valid_instrument_and_rejects_missing_fixture_driver(plain_market):
    # 普通目录没有 futures_fixture 时不暴露样例逐笔流驱动。
```

- [ ] **Step 2: 运行测试确认失败**

Run: `& .\.venv\Scripts\python.exe -B -m pytest tests/unit/market/test_live_trades.py -q -o addopts=`

Expected: FAIL，`live_trades` 模块与流声明尚未实现。

- [ ] **Step 3: 实现 `live_trades.py`、模型与契约注册**

- 在 `modules/market/backend/models/actions.py` 新增 `LiveTradesParams`、`LiveTradeMessage`、`LiveTradeStatusMessage`、`LiveTradesStreamItem`（`extra="forbid"`，价格与数量使用十进制字符串，时间使用带时区 ISO 字符串）。
- 创建 `modules/market/backend/live_trades.py`：
  - 实现 `LiveTradesHub`，维护按 `(instrumentId, contractId)` 分组的订阅者集合与引用计数；
  - `open(params)` 解析品种与合约，校验存在后推送 `status(state="connected")`，随后仅转发订阅之后到达的 `trade` 与 `status`；
  - 提供 `publish_trade(...)`、`publish_status(...)` 以及面向 `futures_fixture` 的确定性单步推送接口（按 T/F 脚本逐笔发送，支持自定义 `generation`、`sequence` 与状态注入，不访问网络）。
- 在 `modules/market/backend/app.py` 初始化 `self.live_trades = LiveTradesHub(self)`。
- 在 `modules/market/backend/entry.py` 注册 `@module.stream("live_trades")`；若需前端/验收脚本在 `futures_fixture` 模式下驱动单步逐笔和状态注入，仅在 `futures_fixture` 已加载时通过受控 action（如 `fixture_trades_control`，无 `futures_fixture` 时返回 `unavailable`）驱动 `market.live_trades`。
- 生成契约：`& .\.venv\Scripts\python.exe -B scripts/contracts/generate.py market`。

- [ ] **Step 4: 运行测试与契约检查**

```powershell
& .\.venv\Scripts\python.exe -B -m pytest tests/unit/market/test_live_trades.py tests/unit/market/test_futures_fixture.py -q -o addopts=
& .\.venv\Scripts\python.exe -B scripts/contracts/generate.py --check
```

Expected: 全部 PASS。

- [ ] **Step 5: 提交**

```bash
git add modules/market/backend/live_trades.py modules/market/backend/models/actions.py modules/market/backend/app.py modules/market/backend/entry.py modules/market/backend/sources/futures_fixture.py modules/market/public tests/unit/market/test_live_trades.py
git commit -m "feat(market): add market.live_trades public stream and fixture driver"
```

---

### Task 2: Chart 活动图表选中公开流 `chart.selection`

**Files:**
- Modify: `modules/chart/backend/models.py`
- Modify: `modules/chart/backend/app.py`
- Modify: `modules/chart/backend/routes.py`
- Modify: `modules/chart/backend/entry.py`
- Modify: `modules/chart/frontend/module.tsx`
- Regenerate: `modules/chart/public/contract.json`、`modules/chart/public/ts/types.tsx`、`modules/chart/public/python/client.py`
- Test: `tests/unit/chart/test_selection_stream.py`

**Interfaces:**
- Consumes: Chart 现有前端 `store.layouts[panelId].active`、`store.charts[chartId].chart.document.instrument` 与私有路由机制。
- Produces:
  - `@module.stream("selection")`：参数 `SelectionStreamParams()`；输出 `ChartSelectionEvent`（`{ workspaceId: str, panelId: str | null, chartId: str | null, instrumentId: str | null, symbol: str | null, timeframe: str | null }`）。
  - 订阅立即收到该工作区当前活动图表的选中快照（无活动图时全为 `null`），之后每当活动图表或活动图表的品种/周期变化、或最后一个图表关闭时推送新快照。
  - Chart 内部不出现任何 Trading/订单/账户词汇，保持单向无环依赖。

- [ ] **Step 1: 写失败测试**

创建 `tests/unit/chart/test_selection_stream.py`：

```python
async def test_selection_stream_emits_initial_and_updates_on_active_chart_change(chart_app):
    # 订阅 chart.selection 初始收到 null；
    # 上报面板 p1 选中 NQ 图表 c1 后收到 symbol="NQ", chartId="c1"；
    # 切换选中 MNQ 图表 c2 后收到 symbol="MNQ", chartId="c2"；
    # 面板卸载后收到 chartId=None, instrumentId=None。
```

- [ ] **Step 2: 运行测试确认失败**

Run: `& .\.venv\Scripts\python.exe -B -m pytest tests/unit/chart/test_selection_stream.py -q -o addopts=`

Expected: FAIL，`chart.selection` 尚未实现。

- [ ] **Step 3: 实现 `chart.selection` 后端与前端上报**

- 在 `modules/chart/backend/models.py` 新增 `SelectionStreamParams` 与 `ChartSelectionEvent`。
- 在 `modules/chart/backend/app.py` 维护按 `workspaceId` 分组的当前活动选中状态与订阅者队列（`update_selection`、`clear_panel_selection`、`follow_selection`）；工作区关闭时清理。
- 在 `modules/chart/backend/routes.py` 新增私有路由 `POST /selection` 接收前端面板上报的当前活动图信息；在 `modules/chart/backend/entry.py` 注册 `@module.stream("selection")`。
- 在 `modules/chart/frontend/module.tsx` 的 `mountPanel` 中，当面板显示、获得焦点、切换 `layout.active`、或活动图的 `instrumentId`/`timeframe` 变化时上报当前选中；面板 `dispose` 时清理该面板选中。
- 运行 `& .\.venv\Scripts\python.exe -B scripts/contracts/generate.py chart`。

- [ ] **Step 4: 运行测试、契约与边界检查**

```powershell
& .\.venv\Scripts\python.exe -B -m pytest tests/unit/chart/test_selection_stream.py tests/governance/test_boundaries.py -q -o addopts=
& .\.venv\Scripts\python.exe -B scripts/contracts/generate.py --check
npm.cmd --prefix web run build
```

Expected: 全部 PASS。

- [ ] **Step 5: 提交**

```bash
git add modules/chart/backend/models.py modules/chart/backend/app.py modules/chart/backend/routes.py modules/chart/backend/entry.py modules/chart/frontend/module.tsx modules/chart/public tests/unit/chart/test_selection_stream.py
git commit -m "feat(chart): expose generic active chart selection stream"
```

---

### Task 3: Trading 核心撮合引擎与 SQLite 原子账本

**Files:**
- Create: `modules/trading/backend/__init__.py`
- Create: `modules/trading/backend/models.py`
- Create: `modules/trading/backend/matching.py`
- Create: `modules/trading/backend/ledger.py`
- Test: `tests/unit/trading/test_execution.py`
- Test: `tests/unit/trading/test_ledger.py`

**Interfaces:**
- Consumes: Market `FuturesExecutionMaterial` 条款字段（`multiplier`、`tickSize`、`tickValue`、`feePerSide`、`contractId`）、`LiveTradeMessage` 与 `LiveTradeStatusMessage`。
- Produces:
  - `MatchingEngine`（`matching.py`）：
    - `submit_order(order_req, contract_terms, market_state) -> Order`
    - `cancel_order(order_id) -> Order`
    - `amend_order(order_id, *, price=None, qty=None, market_state=...) -> Order`
    - `process_tick(tick, contract_terms) -> list[Fill]`
    - `apply_status(status_event) -> MarketHealthState`
    - `settle_isolated_position(contract_id, settle_price) -> Fill`（换月隔离人工结算）
  - `LedgerStore`（`ledger.py`）：
    - SQLite WAL 持久化（表：`accounts`、`orders`、`fills`、`positions`、`session_checkpoints`）；
    - `apply_fill_atomic(session_id, order, fill, checkpoint)`：单事务写入成交、订单状态、持仓、余额和最后 `(generation, sequence)`；写库失败抛出异常且不修改内存快照；
    - `account_summary(session_id, marks) -> AccountSummary`：计算 `balance`、`realizedPnl`、`unrealizedPnl`、`fees`、`equity`、`dailyPnl`；
    - `replay_verify(session_id) -> Decimal`：从持久化成交序列重算余额并与当前余额核对。

- [ ] **Step 1: 写撮合与账本失败测试**

创建 `tests/unit/trading/test_execution.py`，使用 `Decimal` 精确断言：

```python
def test_market_buy_applies_one_tick_adverse_slippage_fee_and_equity():
    # 初始 50,000；MNQ tickSize=0.25, multiplier=2, feePerSide=0.60。
    # F 第 2 笔后市价买 1 手 MNQ；第 3 笔 price=21002 到来：
    # 成交价 == Decimal("21002.25")，手续费 == Decimal("0.60")，
    # 标记价 21002 下浮亏 == Decimal("-0.50")，权益 == Decimal("49998.90")。

def test_limit_buy_requires_opposite_aggressor_and_strict_price_through():
    # 挂买 3 手限价 21000：
    # 1) 主动卖于 21000（触价）-> 不成交；
    # 2) aggressorSide="unknown" 于 20999.75 -> 不成交；
    # 3) aggressorSide="buy" 于 20999.75 -> 不成交；
    # 4) aggressorSide="sell", size=2, price=20999.75 -> 按 21000 成交 2 手，余 1 手；
    # 5) 撤余量 1 手 -> 持仓 2 手，订单状态 cancelled，filledQty=2, remainingQty=0。

def test_single_tick_volume_allocates_once_in_order_priority():
    # 先后挂两张限价买单（各 2 手 @ 21000）；来一笔主动卖 size=3 @ 20999.75：
    # 第一单成交 2 手（filled），第二单成交 1 手（partial，余 1 手），总成交量 == 3。

def test_degraded_market_blocks_new_open_add_and_entry_price_amend_but_allows_cancel_reduce_and_pending_close():
    # 对 disconnected / stale / gap / overflow 逐一验证：
    # 新开仓、加仓、修改入场价格 -> 拒绝并给出原因；
    # 撤单、减少挂单数量 -> 允许；
    # 紧急平仓 -> 允许并进入 pending_close（不显示已平仓），直到恢复 connected 且新有效逐笔到达才成交。

def test_contract_changed_isolates_old_orders_and_positions():
    # 持仓与挂单在 MNQZ2025；收到 contract_changed(MNQZ2025 -> MNQH2026)：
    # 旧单旧仓标记 isolated=True；后续 MNQH2026 逐笔不触发旧单成交、不以新月价平旧仓；
    # 通过人工结算入口结算后，旧仓关闭并计入已实现盈亏。
```

创建 `tests/unit/trading/test_ledger.py`：

```python
def test_sqlite_write_failure_rolls_back_and_suppresses_broadcast(tmp_path):
    # 注入写库异常（monkeypatch 事务提交失败）：
    # 订单保持未成交/待处理，内存余额与持仓不变，广播回调调用次数 == 0。

def test_restart_reloads_positions_orders_and_matches_fill_replay(tmp_path):
    # 完成部分成交 + 撤余量后关闭并重新打开 LedgerStore：
    # 持仓数量/均价、已撤订单状态、余额与从 fills 表重放的结果完全一致。
```

- [ ] **Step 2: 运行测试确认失败**

Run: `& .\.venv\Scripts\python.exe -B -m pytest tests/unit/trading/test_execution.py tests/unit/trading/test_ledger.py -q -o addopts=`

Expected: FAIL，模块尚不存在。

- [ ] **Step 3: 实现 `models.py`、`matching.py`、`ledger.py`**

- 全部价格、数量、手续费、盈亏与余额计算使用 `Decimal`（序列化为字符串，杜绝浮点误差）。
- `matching.py` 实现市价滑点、限价反向主动严格穿价、FIFO 同笔量分配、异常状态门控、紧急平仓待成交状态与换月隔离。
- `ledger.py` 使用 SQLite WAL 模式，所有写操作在单一事务内提交；失败时完整回滚并抛出 `TradingPersistenceError`，由调用方阻断事件广播。

- [ ] **Step 4: 运行测试确认通过**

Run: `& .\.venv\Scripts\python.exe -B -m pytest tests/unit/trading/test_execution.py tests/unit/trading/test_ledger.py -q -o addopts=`

Expected: 全部 PASS。

- [ ] **Step 5: 提交**

```bash
git add modules/trading/backend/__init__.py modules/trading/backend/models.py modules/trading/backend/matching.py modules/trading/backend/ledger.py tests/unit/trading/test_execution.py tests/unit/trading/test_ledger.py
git commit -m "feat(trading): implement matching engine and atomic SQLite ledger"
```

---

### Task 4: Trading 会话、生命周期、公开契约与模块清单

**Files:**
- Create: `modules/trading/talyx.module.json`
- Create: `modules/trading/backend/sessions.py`
- Create: `modules/trading/backend/entry.py`
- Create: `modules/trading/backend/routes.py`
- Generate: `modules/trading/public/contract.json`、`modules/trading/public/ts/types.tsx`、`modules/trading/public/python/client.py`
- Test: `tests/unit/trading/test_sessions.py`

**Interfaces:**
- Consumes: `market.live_trades`、`market.instruments.get`、`market.instruments.terms`、`chart.selection`（可选）、`platform.workspace.changes`、`ctx.activity(...)`。
- Produces:
  - `trading.session.open` / `feed_tick` / `advance_to` / `snapshot` / `branch` / `restore`
  - `trading.orders.submit` / `cancel` / `amend` / `list`（写操作 `callers=["user", "module"]`）
  - `trading.account.summary` / `positions` / `fills` / `settle_isolated`
  - `trading.events` 实时流（推送账户、持仓、订单、个人成交、市场成交打印、行情状态、暂停状态）
  - `modules/trading/talyx.module.json`：声明 `panels`（`order`、`account`）、`requires`（`market: {}`、`chart: {"optional": true}`）以及 `presets`（`day_trading` “日内交易”）。

- [ ] **Step 1: 写会话、幂等与生命周期失败测试**

创建 `tests/unit/trading/test_sessions.py`：

```python
async def test_session_isolation_idempotent_ticks_and_request_id():
    # 两个不同 sessionId 账本完全隔离（demo 与 live_sim 互不影响）；
    # 重复 feed_tick 相同 (sessionId, generation, sequence) 只撮合一次；
    # 重复 submit 相同 requestId 只生成一个订单并返回同一 orderId。

async def test_snapshot_branch_and_restore():
    # snapshot 导出账户/订单/持仓/最后序号；
    # branch 从某时刻复制出新 sessionId，原会话后续变动不影响分支；
    # restore 从命名快照恢复后继续撮合结果一致。

async def test_ref_counted_subscription_and_last_workspace_close_lifecycle():
    # 两个工作区打开同一 live_sim 账户 -> 只建立 1 份 market.live_trades 订阅、成交不重复；
    # 关闭第一个工作区 -> 订阅不中断；
    # 最后一个工作区有挂单或持仓时 -> 已向平台注册 activity（标题含挂单数与持仓数）；
    # 确认关闭最后一个工作区 -> 停止上游订阅、暂停新单、保留订单与持仓；
    # 重新打开交易工作区 -> 状态为 paused_waiting_new_trade，不回放暂停期间消息，
    # 收到对应品种新成交后恢复 active。

async def test_trading_manifest_and_day_trading_preset_hide_when_chart_disabled():
    # 校验 talyx.module.json 符合 manifest_v5.schema.json；
    # chart 可选依赖缺失时，日内交易预设不可用且报告原因。
```

- [ ] **Step 2: 运行测试确认失败**

Run: `& .\.venv\Scripts\python.exe -B -m pytest tests/unit/trading/test_sessions.py -q -o addopts=`

Expected: FAIL，模块与契约尚不存在。

- [ ] **Step 3: 实现 `talyx.module.json`、`sessions.py`、`entry.py`、`routes.py`**

- `modules/trading/talyx.module.json`：
  - `id: "trading"`、`manifestVersion: 5`、`requires: { "market": {}, "chart": { "optional": true } }`；
  - `panels`: `order`（“模拟下单”）与 `account`（“账户与持仓”）；
  - `presets`: `day_trading`（“日内交易”，`vertical` 嵌套 `horizontal`：上方左 `chart.main` 三图 `0.74` + 右 `trading.order` `0.26`，下方 `trading.account` `0.28`）。
- `modules/trading/backend/sessions.py`：
  - 区分 `demo` 与 `live_sim` 两个持久化命名空间（同一数据目录仅一个 `live_sim` 账户）；
  - 实现 `open`、`feed_tick`、`advance_to`、`snapshot`、`branch`、`restore`；
  - 按 `(sessionId, generation, sequence)` 幂等跳过已处理逐笔，按 `(sessionId, requestId)` 幂等返回既有订单；
  - 维护工作区与账户的引用计数映射：多个工作区附加同一账户时只开启 1 份 `market.live_trades` 订阅；
  - 当账户处于最后一个打开的交易工作区且存在活跃挂单或持仓时，通过 `ctx.activity(workspace_id, title)` 注册活动（展示挂单数与持仓数），使 `WorkspaceCloseFlow` 自动弹出确认框；工作区关闭事件到达且引用计数归零时，取消上游订阅、置账户为 `paused_waiting_new_trade` 并保留挂单和持仓；下次重开工作区重新订阅 `market.live_trades`（不回放历史），收到对应品种新成交后切回 `active`。
- `modules/trading/backend/entry.py` 与 `routes.py`：
  - 注册所有公开 `@module.action` 与 `@module.stream("events")`；写操作标记 `callers=["user", "module"]`；
  - 订阅 `platform.workspace.changes` 驱动工作区打开/关闭引用计数；
  - 若 `chart` 模块可用则订阅 `chart.selection`（不可用时静默降级）。
- 生成契约：`& .\.venv\Scripts\python.exe -B scripts/contracts/generate.py trading`。

- [ ] **Step 4: 运行测试、契约与治理检查**

```powershell
& .\.venv\Scripts\python.exe -B -m pytest tests/unit/trading/test_sessions.py tests/unit/trading/test_execution.py tests/unit/trading/test_ledger.py tests/governance/test_manifests.py tests/governance/test_boundaries.py -q -o addopts=
& .\.venv\Scripts\python.exe -B scripts/contracts/generate.py --check
```

Expected: 全部 PASS。

- [ ] **Step 5: 提交**

```bash
git add modules/trading/talyx.module.json modules/trading/backend/sessions.py modules/trading/backend/entry.py modules/trading/backend/routes.py modules/trading/public tests/unit/trading/test_sessions.py
git commit -m "feat(trading): add session lifecycle, public contracts, and day-trading preset"
```

---

### Task 5: Trading 前端下单面板与账户/持仓/挂单/成交面板

**Files:**
- Create: `modules/trading/frontend/api.ts`
- Create: `modules/trading/frontend/styles.ts`
- Create: `modules/trading/frontend/OrderPanel.tsx`
- Create: `modules/trading/frontend/AccountPanel.tsx`
- Create: `modules/trading/frontend/module.tsx`
- Create: `modules/trading/frontend/OrderPanel.test.tsx`
- Create: `modules/trading/frontend/AccountPanel.test.tsx`

**Interfaces:**
- Consumes: `modules/trading/public/ts/types.tsx`、`modules/market/public/ts/types.tsx`、`modules/chart/public/ts/types.tsx`（可选）、`@talyx/sdk`。
- Produces:
  - `trading.order` 面板：顶部持续显示账户类型（演示 / 实时模拟）、数据源、连接状态与最后行情时间；自动同步当前选中图表的品种与合约条款（无选中图表时提示并禁用提交）；买入/卖出切换、手数输入、市价/限价与限价输入框、提交按钮（含方向与手数，提交中锁定防双击，携带唯一 `requestId`）；异常状态条（断流/陈旧/序号中断/积压溢出/换月隔离/暂停等待新行情/写库失败）；分别显示最新市场成交打印与个人成交反馈。
  - `trading.account` 面板：4 个标签（持仓 / 挂单 / 成交 / 账户）；持仓支持平仓与换月隔离人工结算；挂单支持撤单、改单（异常行情下仅允许减量不允许改入场价）和取消全部（带确认框）；成交区明确区分个人成交与市场成交；账户标签支持只读切换演示/实时模拟账户，不复制账本。

- [ ] **Step 1: 写前端组件失败测试**

创建 `modules/trading/frontend/OrderPanel.test.tsx` 与 `modules/trading/frontend/AccountPanel.test.tsx`：

```tsx
// OrderPanel.test.tsx
it("blocks submission with clear reason when no chart is selected", ...);
it("syncs symbol and contract terms when active chart switches from NQ to MNQ", ...);
it("disables new open on disconnected/stale/gap/overflow and shows cancel/pending-close affordance", ...);
it("renders demo/live_sim badge, paused-waiting state, and distinct market vs personal fills", ...);

// AccountPanel.test.tsx
it("renders positions, orders (filled/remaining), fills, and account tabs with formatted currency and timezone", ...);
it("shows isolated roll badge and manual settlement button on contract_changed", ...);
```

- [ ] **Step 2: 运行测试确认失败**

Run: `npm.cmd --prefix web test -- ../modules/trading/frontend/OrderPanel.test.tsx ../modules/trading/frontend/AccountPanel.test.tsx`

Expected: FAIL，组件尚未创建。

- [ ] **Step 3: 实现前端面板与样式**

- `api.ts` 封装 Trading、Market（`instruments.terms`）及可选 Chart（`chart.selection`）的调用与流订阅；不打开 Market 面板也能接收 `market.live_trades` 驱动的账户/成交更新。
- `OrderPanel.tsx` 与 `AccountPanel.tsx` 严格使用 `@talyx/sdk` 组件与 `--tx-*` token，右侧面板最小宽度 320px，内部滚动无整页横向滚动；金额两位小数带货币符号、盈亏带正负号与颜色、价格按合约 `tickSize` 精度、时间带时区标签；取消全部挂单弹窗确认。
- `module.tsx` 注册 `trading.order` 与 `trading.account` 两个面板，卸载时通知后端释放该工作区面板引用计数。

- [ ] **Step 4: 运行前端测试、预设测试与生产构建**

```powershell
npm.cmd --prefix web test -- ../modules/trading/frontend/OrderPanel.test.tsx ../modules/trading/frontend/AccountPanel.test.tsx src/shell/workspacePresets.test.ts
npm.cmd --prefix web run build
```

Expected: 全部 PASS。

- [ ] **Step 5: 提交**

```bash
git add modules/trading/frontend
git commit -m "feat(trading): add OrderPanel and AccountPanel UI with chart selection sync"
```

---

### Task 6: 真实应用验收与证据归档

**Files:**
- Create: `docs/acceptance/P03/<batch>/report.md`
- Create: `docs/acceptance/P03/<batch>/01-trading.png` … `06-lifecycle.png`
- Verify: 全部 Trading/Market/Chart 单元测试、治理测试、契约检查与前端构建

- [ ] **Step 1: 运行全套自动化验证**

```powershell
& .\.venv\Scripts\python.exe -B -m pytest tests/unit/market/test_live_trades.py tests/unit/chart/test_selection_stream.py tests/unit/trading/test_execution.py tests/unit/trading/test_ledger.py tests/unit/trading/test_sessions.py tests/governance/test_manifests.py tests/governance/test_boundaries.py -q -o addopts=
& .\.venv\Scripts\python.exe -B scripts/contracts/generate.py --check
npm.cmd --prefix web test -- ../modules/trading/frontend/OrderPanel.test.tsx ../modules/trading/frontend/AccountPanel.test.tsx src/shell/workspacePresets.test.ts
npm.cmd --prefix web run build
```

Expected: 全部 PASS。

- [ ] **Step 2: 在独立隔离数据目录执行真实应用逐项验收**

准备新隔离目录并复制 F 样例至 `<TALYX_DATA_DIR>/modules/market/futures_fixture/`，启动 `scripts.dev_host` 与 Vite：

1. 新建“日内交易”预设（不打开 Market 面板）：核对三图、下单面板、底部账户面板与模拟标识；选中 NQ 图表确认下单品种为 NQ，切换选中 MNQ 图表确认下单面板同步为 MNQ 与合约条款；在另一工作区打开同一账户确认不重复订阅/撮合；截图 `01-trading.png`。
2. 在 F 第二笔后市价买入 1 手 MNQ，推进第三笔 `21002`，核对成交价 `21002.25`、手续费 `0.60`、浮亏 `-0.50`、权益 `49,998.90`，以及市场成交与个人成交分开展示；截图 `02-fill.png`。
3. 独立场景挂买入 3 手限价 `21000`，验证触价与方向未知不成交，主动卖 2 手于 `20999.75` 时按 `21000` 成交 2 手、余 1 手；截图 `03-partial.png`。
4. 撤余下 1 手，重启 Host 与前端后核对同一订单（已撤、成交 2 手）与持仓（2 手）；验证重复提交同一 `requestId` 仅生成一单；截图 `04-restored.png`。
5. 注入 `disconnected` / `stale` / `gap` / `overflow`，核对失联状态条、禁止新开仓/加仓/改入场价，同时撤单、减量与紧急平仓（待成交）可用；核对测试记录覆盖同笔多单量分配、写库失败不广播与重启余额一致；截图 `05-disconnected.png`。
6. 用 F 换月样例验证 `contract_changed` 隔离旧单旧仓且不按新月价成交；关闭最后一个交易工作区时触发挂单与持仓确认提示，确认后重开核对处于“暂停等待新行情”状态且不回放暂停期间消息；截图 `06-lifecycle.png`。
7. 归档所有测试输出、契约快照（`market`、`chart`、`trading`）、6 张必拍图、补充截图与验收报告 `docs/acceptance/P03/<batch>/report.md`，更新 `docs/superpowers/plans/2026-12-23-tradera-workspaces.md` 与 `docs/superpowers/plans/2026-12-23-tradera-development-plan.md` 中的 P03 状态链接。

- [ ] **Step 3: 提交验收报告与证据**

```bash
git add docs/acceptance/P03/<batch> docs/superpowers/plans/2026-12-23-tradera-workspaces.md docs/superpowers/plans/2026-12-23-tradera-development-plan.md
git commit -m "docs: record P03 trading core and live_trades acceptance"
```

---

## Self-Review

- **Spec coverage:** 覆盖 `market.live_trades` 契约与不回放历史、`trading.session.*`、`trading.orders.*`、T 样例数值（`21002.25` / `0.60` / `-0.50` / `49,998.90` 与限价 3→2→撤 1）、多图选品同步（`chart.selection`）、引用计数订阅、最后工作区关闭提示与暂停重开、4 种异常行情门控、换月隔离、写库失败回滚、可选 Chart 依赖隐藏预设和全部 6 张必拍图。
- **Step scan:** 每个任务按失败测试 → 运行确认失败 → 最小实现 → 运行通过 → 提交推进，命令和断言明确，无空泛步骤。
- **Type consistency:** `LiveTradesParams`、`LiveTradesStreamItem`、`ChartSelectionEvent`、`MatchingEngine`、`LedgerStore`、`day_trading`、`trading.order`、`trading.account` 在各任务间命名一致。
- **Review Focus:** 6 类高风险失效模式均已映射到具体任务的失败测试与验收步骤。
- **Proportion:** 严格限定在 P03 范围，不提前实现 P04 复盘会话、P05 覆盖层/保护单/风险草稿或 P06 真实 Tick-Stream 适配。
