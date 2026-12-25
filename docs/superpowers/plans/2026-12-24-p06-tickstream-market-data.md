# P06 Tick-Stream 真实历史、实时行情与本地模拟 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 用户在 Market 选择 Tick-Stream 时可直接配置 API Key，加载真实 CME 期货历史与三图，开市时用新鲜逐笔驱动 Trading 本地模拟。开发测试可显式读取项目根 `.env`。

**Architecture:** Market 管理凭据、合约映射、历史覆盖和每个启用账户的一条共享流，向图表和 Trading 分别提供聚合行情与增量成交。Trading 在现有会话中校验身份、时序与新鲜度，沿用 P03 撮合。历史只进 Market 行情库与图表。

**Tech Stack:** Python 3.13、asyncio、aiohttp、Decimal、python-dotenv（开发依赖）、pytest、React、TypeScript、Vitest、TALYX SDK 与系统凭据库。

**Spec:** [总体设计](2026-12-23-tradera-workspaces.md) 第 2.3、2.8–2.10、3–9 节，[总览](2026-12-23-tradera-development-plan.md)，[P03 验收](../../acceptance/P03/20261224-161423/report.md)，[归档规则](../../acceptance/README.md)。

## Global Constraints

- 已完成[真实历史复验](../../acceptance/P06/20261225-142718/report.md)和休市握手，开市成交及重连仍待核实。独立分支已实施，[待外部验证](../../acceptance/P06/20261224-221100/report.md)。20261224-221100 批次含 39 张离线应用截图、历史与账本对账、两轮严格速率负载和 W 结果。勾选记录已核实的步骤，涉及供应商或尚未逐项取证的组合检查保留待复核。顺序 P03 → P06 → P04 → P05。P06 仅依赖已交付的 P02、P03。外部验证未完成时不得写通过，P04 仍可使用合成数据。
- 仅做 MNQ、MES、NQ、ES，真实开市验收至少覆盖 MNQ、MES。仅本地模拟，禁止向券商发单。不做深度、期权、Review 回放、保护单、AI、Pine Script 或通用行情供应商重构。
- 复用 P02 日历、行情库、三图和研究读取路径。P03 的 demo、live_sim、replay 各自隔离。Market 和 Chart 不依赖 Trading，跨模块只用已声明契约和生成客户端。公开字段只允许追加可选项。不得开放新的密钥读取、AI 写单或脚本下单权限。
- [认证](https://tick-stream.xyz/docs/authentication) · [实时流](https://tick-stream.xyz/docs/streaming) · [合约](https://tick-stream.xyz/docs/symbols) · [REST](https://tick-stream.xyz/docs/rest) · [历史](https://tick-stream.xyz/docs/historical) · [限制](https://tick-stream.xyz/docs/limits) · [使用条款](https://tick-stream.xyz/terms)。按 2026-12-24 查阅结果设计，实施时核对套餐、字段、允许用途与留存范围。不得复用旧原型的实测结果作为验收。
- 真实原始逐笔只在内存处理。仅保留应用运行所需的授权聚合缓存、合约证据、模拟账务及统计。禁录真实帧、鉴权 URL、密钥、请求转储或含这些信息的截图。用合成数据做可重复的精确对账。行情展示和归档遵守订阅许可。
- 以下示例中的新函数与测试夹具是本期拟实现的接口。每项先写测试并跑红，确认缺失的目标行为，排除导入路径、依赖和异步测试未执行等错误。再实现、复跑同一命令、记录通过数。按任务只暂存对应文件，执行 `git diff --cached --check` 后按建议提交。验收后合回，保留主工作区已有的 Market 搜索改动。

## 用户操作与交付顺序

1. 打开 Market → 数据 → 数据源，选中 **Tick-Stream**。在右侧直接填写 API Key，点击“测试连接”检查鉴权和可用品种，点击“保存并启用”后可加载历史。设置页与 Trading 的未配置提示可直达这张表单。
2. 重开只显示“已配置 · 本机凭据”或“开发环境”，可更换、清除、断开和重连。测试不落库，空输入保留现值。已保存的无效凭据必须报错，不自动换账号。清除只移除界面保存的值并停用，不能改写用户文件。环境值仍存在时需主动选择“使用开发环境并启用”。
3. 在三图选择 MNQ 或 MES，看到历史覆盖区间、最新行情时间与状态。切换活动图表时核对 Trading 的根代码、实际月份与“本地模拟”。闭市、权限不足、尚无新成交时解释阻断原因，已有委托仍可管理。
4. 开发者可在独立工作树根目录的 `.env` 写入 `TICKSTREAM_API_KEY`，用任务 8 的开发命令启动。可省去手输步骤，仍需显式启用该源。日常 `python -m host` 无需该文件。

| 任务 | 可单独核验的结果 | 依赖 |
| --- | --- | --- |
| 0 | 基线、合成传输与可控时钟 | P02、P03 |
| 1 | 凭据隔离、受控请求、未启用时无自动联网 | 0 |
| 2 | 选择数据源即配置、测试、保存与清除 | 1 |
| 3 | CME 日历、根代码和具体月映射 | 0、1 |
| 4 | 历史分页、分钟聚合、覆盖与缺口 | 3 |
| 4.1 | 历史缺口重试、覆盖持久化与跨月 K 线专项验证 | 4 |
| 5 | 单连接共享、实时三图、失效和恢复 | 2、4.1 |
| 6 | Trading 实时模拟、换月与重启 | 5 |
| 6.1 | 订单水位恢复、跨进程时序与四品种负载专项验证 | 6 |
| 7 | 工作区联动、端到端故障演练与回归 | 6.1 |
| 8 | 离线、真实开市验证与证据归档 | 7 |

## 任务 0　锁定基线与离线测试工具

**文件**　新增 `tests/unit/market/tickstream/{__init__.py,fakes.py,test_protocol.py}`、`modules/market/backend/sources/tickstream_protocol.py`。复用 `tests/unit/market/test_live_trades.py` 和 `tests/unit/trading/`。

- [x] 先核对三份计划文档均已进入实施分支的基线，未跟踪文件不会自动进入独立工作树。确认该工作树包含 P03 及本计划。记录分支、版本和未提交文件。不要把主目录未提交的搜索实现当成依赖。若已合入，补测搜索浏览。安装仓库锁定依赖，以下命令均在工作树根目录运行，每个 PowerShell 7 终端先初始化。

```powershell
$py = '.\.venv\Scripts\python.exe'
$env:PYTHONPATH = "$PWD;$PWD\sdk"
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
function Test-TickStreamCases {
    & $py -B -m pytest -q -o addopts= @args
}
git status --short
git rev-parse HEAD
& $py -B scripts/contracts/generate.py --check
Test-TickStreamCases tests/unit/market/test_live_trades.py tests/unit/market/test_futures_fixture.py tests/unit/market/test_cme_calendar.py tests/unit/trading tests/platform/test_trading.py
```

- [x] 先测时间单位。命令 `Test-TickStreamCases tests/unit/market/tickstream/test_protocol.py`。用仅按秒读取的最小桩确认首个断言失败。随后实现以下换算，测试再覆盖非法类型、负值、溢出及两字段冲突。

```python
def test_wire_units():
    assert tick_ns({"ts": 1700000000, "tsu": 1700000000123456}) == 1700000000123456000
    assert tick_ns({"ts": 1700000000}) == 1700000000000000000
    assert tick_ns({"ts": 1700000000123456}, history=True) == 1700000000123456000

def tick_ns(row, *, history=False):
    micro = history or "tsu" in row
    raw = row["ts" if history or not micro else "tsu"]
    if type(raw) is not int or raw <= 0:
        raise ValueError("invalid tick timestamp")
    if not history and micro and "ts" in row and raw // 10**6 != row["ts"]:
        raise ValueError("inconsistent tick timestamp")
    value = raw * (1000 if micro else 10**9)
    if value >= 2**63:
        raise ValueError("tick timestamp outside range")
    return value
```

- [ ] `fakes.py` 提供可控 UTC 与单调时钟、可编排 REST 响应、可阻塞的 WS 队列、订退订计数、超时/鉴权/重定向错误及断开后晚到帧。所有默认测试阻止外网，凭据使用临时假值。异步测试沿用 `asyncio.run`，平台用 `tests.platform.harness.run`。准备标明“合成”的四品种、两个月份、正常与延迟套餐、跨页重复成交及换月数据。
- [x] 复跑本项与基线。提交 `test(market): establish Tick-Stream wire and timing fixtures`。

## 任务 1　凭据、显式启用与受控联网

**文件**　新增 `.env.example`、`scripts/tickstream_dev.py`、`modules/market/backend/sources/tickstream.py`、`tests/unit/market/tickstream/test_credentials.py`。修改 `scripts/dev_host.py`、`pyproject.toml`、`uv.lock`、`host/supervisor.py`、`modules/market/backend/{app.py,routing.py,network.py}`、`modules/market/talyx.module.json`。复用 `host/secrets.py` 与 `sources/base.py`。

- [x] 先用 `Test-TickStreamCases tests/unit/market/tickstream/test_credentials.py` 验证默认不读文件、显式启用、优先级、子进程隔离。初始凭据库没有开发值，现有子进程会继承变量。

```python
def test_dev_key_is_scoped(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("TICKSTREAM_API_KEY=file-test\n", encoding="utf-8")
    monkeypatch.setenv("TICKSTREAM_API_KEY", "process-test")
    assert take_dev_key(tmp_path, enabled=True) == "process-test"
    assert "TICKSTREAM_API_KEY" not in os.environ
    assert take_dev_key(tmp_path, enabled=False) is None
    assert take_dev_key(tmp_path, enabled=True) == "file-test"

def take_dev_key(root, *, enabled):
    value = os.environ.pop("TICKSTREAM_API_KEY", "").strip()
    if not enabled:
        return None
    if value:
        return value
    from dotenv import dotenv_values
    values = dotenv_values(root / ".env", interpolate=False, encoding="utf-8-sig")
    return (values.get("TICKSTREAM_API_KEY") or "").strip() or None
```

- [x] `.env.example` 仅写 `TICKSTREAM_API_KEY=` 和用途说明。核验 `git check-ignore .env`，确认示例可跟踪。显式声明开发依赖 python-dotenv，同步锁文件。`scripts/dev_host.py` 新增 `--tickstream-env`，在启动任何子进程前调用 `take_dev_key(ROOT, ...)`。只查工作树根目录，不向上搜索、不插值、不调用 `load_dotenv`。Vite 不读取该值，不使用 `VITE_` 前缀，不把值放入 argv、前端构建、页面存储或诊断。
- [x] 用 `HostConfig.secrets_store` 包装现有平台 store，精确匹配 `Secrets(root).target("market", "source:tickstream:devApiKey")`，只对本目录的 Market 提供内存只读值，其他读写委托原 store。Windows 保留 Credential Manager，内存后端明确显示仅本次运行有效。普通 Host 不加载该文件，Supervisor 组装子进程环境时排除这一开发变量。测试其他模块、目录、重启及普通启动均不可获取开发值。
- [x] 注册内置源 `tickstream`，清单与 `app._official()` 同步。声明 `secret_settings = ("apiKey",)`，唯一可写目标 `source:tickstream:apiKey`。统一解析已存值 → 开发进程变量 → 开发文件 → 无。区分本机已保存与开发可用，正确更新 `key_configured`、`configured_secrets`、内部 digest。开发值不得通过保存空表单复制到系统凭据库。未选用时显式默认关闭，覆盖 Registry 默认启用语义。启动、浏览、批量测试、含 F 的演示实例均不得隐式访问该源。
- [x] REST 仅由 Market 经 `Egress.request` 请求 `https://api.tick-stream.xyz/v1`，用 Bearer 头，关重定向。WS 仅经后端连接 `wss://stream.tick-stream.xyz/v1/stream`，按 Streaming 文档在握手时编码查询参数。认证页另列 `/v1`，实测不符时停下核对官方路径，不自动携密钥尝试其他地址。保留现有代理、TLS 校验和调度。为 WS 在跟随重定向前拦截 3xx，不能仅事后检查最终地址。禁止任意主机覆盖。
- [ ] 在 `test_credentials.py` 中替换 `Egress.probe` 为记录调用的假实现，清空近期网络成功记录，分别模拟 REST 和 WS 超时。先复现 `transport_failure → Reachability.network_up` 触发 OKX、Binance、Yahoo 探测。对 Tick-Stream 单独跳过跨站探测，在构造通用错误前完成脱敏，保留其他源的默认诊断。验证每次超时、代理失败及重定向时探测计数和目标外连接数均为 0，测试本身不访问外网。
- [ ] 传输层将错误转成允许的状态码、原因枚举与重试时间，阻断原异常链、URL、返回正文和头部进入日志。用假密钥及其编码形式断言 401/403/429、3xx、握手失败、超时、代理异常、重试和调试日志不泄露。验证目标外请求数为 0。复跑任务 1、契约检查。提交 `feat(market): isolate Tick-Stream credentials and network access`。

## 任务 2　选源时填写和管理 API Key

**文件**　修改 `modules/market/backend/{panel.py,admin.py,sources/official.py,sources/tickstream.py}`、`modules/market/frontend/{board/DataSourcesTab.tsx,board/dataPanelShared.ts,board/DataSourcesTab.test.tsx,board/Board.tsx,SourcesSettings.tsx,panel/targets.ts}`、`modules/market/locales/zh-CN.json`。新增 `tests/unit/market/tickstream/test_configuration.py`。

- [x] 先测选中即显示密码框、测试不写入、无效替换不改变原会话、清除时关闭旧连接。先跑下方命令，当前表单没有 Tick-Stream 详情状态，`_configure` 也缺少写前验证。

```powershell
Test-TickStreamCases tests/unit/market/tickstream/test_configuration.py tests/unit/market/test_data_panel.py
npm.cmd --prefix web test -- ../modules/market/frontend/board/DataSourcesTab.test.tsx
```

- [x] 在 `LiveSourceSettingsForm` 复用 `visibleSourceSettings`、`TxInput type="password"`、`configuredSecrets`。选中 `source:tickstream` 打开详情，无需再找设置页。测试、保存、更换、明确清除和断开/重连各有进度及结果，切源、关闭详情和提交完成即清空草稿。只在初次输入或替换时发送候选值，禁止把输入放入 URL、持久状态、埋点或异常。补中文文案与窄面板键盘操作。

```tsx
const schema: SettingSpec[] = [{ name: "apiKey", label: "API Key", type: "string", secret: true, required: true }]
expect(buildSourceConfigurePayload(schema, {}, { apiKey: "" }).values).toEqual({})
expect(buildSourceConfigurePayload(schema, {}, { apiKey: " test-only " }).values)
  .toEqual({ apiKey: "test-only" })
expect(canVerifyTickStream("", "stored")).toBe(true)
expect(canVerifyTickStream("", "none")).toBe(false)
```

- [ ] 按现有 Vitest 风格提取 canVerifyTickStream，候选非空或有可用凭据时允许测试。首次空值时两个按钮禁用。私有 `panelCall` 的 `POST /panel` 发送源 ID、操作与必要的候选字段。`_sources` 仅返回 `credentialOrigin = stored | env | none`、是否已保存、授权、连接状态及逐品种统计。公开 configure、扩展和普通设置路径都拒绝密钥字段，含嵌套、别名与开发目标。非秘密启停沿用 `write_source`。
- [ ] 将该源的候选校验放在任何写操作之前。按源串行修改，测试只向 `GET /v1/symbols` 发一次只读请求，显示“鉴权成功，实时权限待确认”及可见根代码。保存时对当前候选重新验证，失败或过期响应不能覆盖旧值。平台写失败保持旧连接，成功才更新状态、停旧代次并按需重订。若已保存但后续连接失败，明确显示“已保存，未连接”，允许重试。清除时停止自动重连、清队列并禁用，删除失败如实提示。断开保留凭据。
- [x] 回归其他数据源的表单、已保存状态与测试按钮。重跑本项，提交 `feat(market): configure Tick-Stream directly in source details`。

## 任务 3　CME 日历、品种和合约身份

**文件**　修改 `modules/market/backend/{cme_equity.py,calendars.py,instruments.py,terms.py,routing.py,sources/tickstream.py}`、`tests/unit/market/test_cme_calendar.py`。新增 `modules/market/backend/sources/tickstream_contracts.py`、`tests/unit/market/tickstream/test_contracts.py` 和 `tests/fixtures/tradera/tickstream/cme-evidence.md`。

- [x] 运行 `Test-TickStreamCases tests/unit/market/test_cme_calendar.py tests/unit/market/tickstream/test_contracts.py`。当前 `cme_equity.LAST` 为 2026-01-31，以下首个证据断言会失败。另测缺失月份、未知到期、延迟映射、重复刷新与旧合约请求。

```python
def test_current_calendar_evidence():
    page = calendars.sessions("CME", date(2026, 12, 21), date(2026, 12, 25))
    assert page["evidence"] == "verified"
    days = {row["date"]: row for row in page["sessions"]}
    assert "2026-12-25" not in days
    assert days["2026-12-24"]["short"]
```

- [ ] 依据 [CME Globex 节假日时段](https://www.cmegroup.com/trading-hours.html) 与 CME 产品到期日历逐项核对，登记链接、查阅日期、时区、特殊收盘及合约最后交易时刻。覆盖历史目标区间、执行日与最近一次换月，至少核对 2026 全年及当前交易月到期所需区间。同步 `SPECIAL`、日期范围与 `FINGERPRINT` 使旧日历缓存失效。保留 P02 既有时段回归，补测夏令时、周日晚、维护、短日、跨年。未获证据区间保持 unknown，禁用实时模拟，不能单独调大 LAST。
- [ ] `GET /v1/symbols` 解析期货行 `symbol/name/exchange/contract/contractSince/subscribed/streaming`，仅接收 CME 白名单。生成 `MarketInstrument`，`venueId=xcme`、`calendarId=CME`。根代码和当前具体月可检索并解析到同一份条款，订阅和历史请求只传根代码。实际月份不能直接请求，`contract_not_addressable` 不重试。校验月码与年份，禁止套用 F 到期日或按未校验的第三个周五推算。
- [x] 复用 `FuturesExecutionMaterial`。USD、最小跳动 0.25，以下佣金为本地模拟参数，非行情商报价。测试 Decimal 乘积与 P03 一致。

| 根代码 | 每点美元 | 每跳美元 | 每手每边模拟佣金 |
| --- | ---: | ---: | ---: |
| MNQ | 2 | 0.50 | 0.60 |
| MES | 5 | 1.25 | 0.60 |
| NQ | 20 | 5.00 | 2.50 |
| ES | 50 | 12.50 | 2.50 |

- [x] 按 `sourceId + root + contractId` 保存必要的映射证据。`validFrom` 取已验证的 `contractSince`，为 null 时只从首次核实当前映射的时间起算，跨重启稳定。`validUntil` 先用已核实的最后交易时刻作最晚上界。查询还须满足当前映射有效、尚未实际切月、未过期。另记实际切换边界并限制历史查询，冻结已写入账本的条款，避免 `Sessions.ensure` 每次刷新误报变更。若证据冲突冻结对应品种，保留审计原因。
- [ ] 首订、重连、恢复开市及定时刷新时核实映射。常规每 60 秒批量一次，换月风险窗口内每 10 秒一次，遵守限流。常规下连续两轮未确认即暂停，已知冲突、到期、缺少有效证据立即暂停。映射检查和定时器都要覆盖没有新帧的情况。
- [ ] 初始在最后交易日前 10 个 CME 交易日内将轮询间隔缩短到 10 秒，已核实的换月窗口更早时提前开始。记录窗口依据，不能把到期日等同于切月日。只要映射新鲜且没有冲突，仍可模拟。进入已核实的切换时段而月份归属不明确、窗口内首次刷新失败或出现映射冲突时，立即冻结该根的开仓、已有挂单撮合及标价更新，清空交易缓冲，图表保留连续行情并提示原因。恢复必须重新核实映射、授权和新鲜首笔。过期仍未核实新月时保持冻结。
- [x] 确认换月先作废旧代次，发送旧合约的 `contract_changed`，再解析新月、重订并等待新鲜首笔。若 `contractSince` 缺失，仅从新映射首次核实之后接收新月成交。核实前的时间段不归入具体月，不以到期时刻猜测切换点。首次启动、断线或重启跨过切换点也要核对账本旧月。
- [ ] 根代码逐笔不带月份，轮询无法排除两次核实之间切换或供应商迟报。Market 保存上次可靠核实时间、已知切点和停止旧流时间。任务 5 传递核查范围，任务 6 关联模拟成交 ID、仓位、标价和盈亏，提示人工核对并保留原账。失效的具体月缓存撤销覆盖，连续图按任务 4.1 处理。
- [ ] 验证 Market 的浏览、条款、历史和实时路由均选到同一源。F 演示目录与真实目录隔离，检测到演示标记时阻止混用并提示切换目录。禁用或换源后不能静默回落到 F。复跑本项和 `test_futures_fixture.py`。提交 `feat(market): verify CME sessions and map continuous futures to active contracts`。

## 任务 4　真实历史、分页与三图同源

**文件**　新增 `modules/market/backend/sources/tickstream_history.py`、`tests/unit/market/tickstream/test_history.py`。接入 `sources/tickstream.py`、`modules/market/backend/{data.py,jobs.py,store.py}` 与 `modules/market/frontend/board/{DataGetTab.tsx,DataLibraryTab.tsx}`。复用 `calendars.bar_grid` 和 `bars.group`。

- [x] 运行 `Test-TickStreamCases tests/unit/market/tickstream/test_history.py`。先测纳秒半开区间转换、跨页末秒多笔相同成交和单秒超限。直接按最后一行加一秒会漏笔，整页追加会重算。

```python
def test_seconds_and_cut():
    assert request_seconds(1_000_000_001, 3_000_000_000) == (1, 2)
    rows = [{"ts": t} for t in (1000001, 2000001, 2000001)]
    assert split_truncated(rows) == (rows[:1], 2)

def request_seconds(start, end):
    if start >= end:
        raise ValueError("empty interval")
    return start // 10**9, (end - 1) // 10**9

def split_truncated(rows):
    cursor = rows[-1]["ts"] // 10**6
    return [r for r in rows if r["ts"] // 10**6 < cursor], cursor
```

- [x] 固定请求时刻，最近 7 天走 `/v1/ticks`，更早走 `/v1/history/ticks`。按交易日分片，边界再按本地 `[start_ns,end_ns)` 过滤。REST 行 `ts` 为微秒，查询为秒，结束秒包含在内。近期默认 1 万、最多 10 万行，历史默认 5 万、最多 50 万行。按套餐和实际返回记录覆盖，Realtime 的一年窗口不代表每个品种都有整年数据。
- [x] `truncated=true` 时只提交末秒之前的完整秒，从末秒重取。游标不前进时增大 limit 至上限，仍不前进或空截断页则标明缺口并停止该片，允许人工重试。跨页保留未完分钟，不能把分页点当收盘。按时间及原顺序处理同时间戳，不按价格、时间、方向、数量去重。重复请求以完整分钟替换，禁止累计两次。
- [ ] 通过 `History.columns/next/none/unavailable` 传递真正覆盖和可重试问题。区分休市、已知无成交、缺档、权限不足、限流、未核实月份、`history_clamped/window/note/snapshot_until`。检查实际返回范围及条数。未证实的空结果与缺档保留可重试状态，禁止使用 `empty_reason` 或通用 `partial_holes` 推定无成交。按任务 4.1 验证落库结果。数据管理页显示请求范围、实际起止、缺口原因和重试入口，取消或失败只保留已确认完整段。
- [ ] 用 CME 交易时段聚合未复权的 1m OHLCV，5m/30m 从同份基础分钟派生。连续图保留换月价差和提示，月份未证实的历史仅进连续序列。无成交不造 K 线。缓存隔离来源、品种、合约、环境与周期。验证 Chart、行情库、研究读取与合成逐笔独立计算的 OHLCV、根数、时间和总量一致。跨日、短日、换月及相同成交重复出现均需覆盖。
- [ ] 历史路径禁止发布 `market.live_trades`。纯历史请求不启动 WS。对已有实时订阅的图表，历史补到当前分钟开头。当前分钟只显示接入后的临时量并标注未完整，闭合后由任务 5 接通 REST 校正。先用合成历史复测重叠、乱序、回补失败和重复替换，无双计、无伪造连续覆盖。复跑本项。提交 `feat(market): load Tick-Stream history with explicit coverage and gap handling`。

## 任务 4.1　历史缺口、覆盖持久化与换月边界

**文件**　新增 `tests/unit/market/tickstream/test_coverage.py`。修改 `modules/market/backend/{data.py,sources/tickstream_history.py,sources/tickstream.py}`，按需调整 `store.py`。复用 `bar_gaps.split_covered_spans`、`SeriesStore` 和 `Spans.missing`，保留 MT5 的缺口重试语义。

- [x] 先跑 `Test-TickStreamCases tests/unit/market/tickstream/test_coverage.py tests/unit/market/test_bar_gaps.py`。用临时行情库和已核实的 CME 开市区间，令 `t` 为首分钟开盘纳秒，`m = 60 * 10**9`。构造如下混合页，`columns` 只含首、尾两根完整分钟，`retry` 为下一次可请求时刻。经 `Data.commit` 写入，再用新建的 `SeriesStore` 从同一目录读取 `pointer`。当前实现可能将整段写成 have，导致首个断言失败。

```python
gap = (t + m, t + 2*m)
page = History(columns, unavailable=[(*gap, retry, {"reason": "recording_gap"})])
await data.commit(plan, page, t, t + 3*m)
pointer = SeriesStore(root).pointer(plan.key)
assert Spans.missing(pointer["spans"], t, t + 3*m) == [gap]
assert data.missing(plan, t, t + 3*m, now=retry-1) == []
assert data.missing(plan, t, t + 3*m, now=retry) == [gap]
```

- [x] 在 `Data._store_answer` 计算 Tick-Stream 的实际覆盖，先按页边界裁剪并合并待重试、截断、未完成分钟和其他排除区间，再从候选 fetched 扣除。只对有明确无成交证据的区间写 none，休市由日历排除。未确认空页不得写整段 have。检查同页 have、none、unavailable 互斥，旧响应不能覆盖后来补齐的区间。
- [ ] 在第 0、6、22 秒模拟连续三次缺档，复现通用 `PartialGapTracker.classify` 第三次返回 none 的行为。验证 Tick-Stream 在三次失败、重启及超过 512 个零散缺口后仍可重试。再补齐中间分钟，断言只请求缺段、原缺口消失、重复补齐总量不变。对权限截断、单秒超限、取消及 [官方记录缺口](https://tick-stream.xyz/historical-data#gaps) 的合成样例重复核对。页面和研究查询均能区分完整与部分覆盖。
- [ ] 实现源级 `check_periods(instrument, opens, closes)`，复用 P02 在 `Data.render` 聚合后的校验。分别将已知切点置于 1m、5m、30m 柱内及左右边界。满足 `open < roll < close` 时阻止混合价格并提示改选有证据的具体月份或更细周期，恰在边界时按半开区间归属。切点不明时保留连续标识和不确定提示，禁止推导具体月。验证回溯发现换月后的缓存重读与重新聚合。
- [x] 复跑本项、`test_history.py` 和 `test_futures_fixture.py`。保存覆盖前后区间及 OHLCV 差异统计。提交 `fix(market): keep uncertain history retryable and reject mixed expiry bars`。

## 任务 5　共享实时连接与故障恢复

**文件**　新增 `modules/market/backend/sources/tickstream_stream.py`、`tests/unit/market/tickstream/test_stream.py`。修改 `modules/market/backend/{sources/tickstream.py,live.py,live_aux.py,live_trades.py,entry.py}` 和 `tests/unit/market/test_live_trades.py`。核对 `models/actions.py` 及 `modules/market/public/contract.json`。如需补充换月核查区间，在本任务同步声明可选字段并生成客户端，按任务 7 的契约检查步骤验证。

- [x] 运行 `Test-TickStreamCases tests/unit/market/tickstream/test_stream.py tests/unit/market/test_live_trades.py tests/unit/market/test_live_aggregated_healing.py`。当前 `LiveTradesHub.open` 只接受 F。用任务 0 的假传输和新增池接口验证合约解析后的根代码引用计数。

```python
async def check_shared(pool, wire):
    async with pool.listen("MNQ") as chart:
        async with pool.listen("MNQ") as orders:
            assert wire.opens == 1
            assert wire.subscribed == {"MNQ"}
            await wire.emit_trade("MNQ")
            assert (await chart.next_trade()).sequence == (await orders.next_trade()).sequence
        assert wire.subscribed == {"MNQ"}
    assert wire.subscribed == set()
```

- [x] 用同步测试包装以上协程。每个源实例一条 WS。按根代码合并引用，首个消费者发送 `{"op":"subscribe","channel":"ticks","symbols":["MNQ","MES"]}` 中实际所需的集合，最后一个退出才 unsubscribe，所有引用归零即关闭。重连只发送当前集合。三图、具体月、逐笔显示、Trading 和多个工作区不得各自开 WS。账户额度以 welcome 和错误响应为准，不消耗第二条连接做测试。
- [ ] 校验 welcome 套餐与品种状态。只有已确认实时授权、合约有效、交易时段有效且有新鲜逐笔才能向交易侧放行。延迟、未知或无权限仅按许可展示并标识。区分 REST 已鉴权、WS 在线、已订阅、闭市、等待首笔、实时、陈旧、异常。校验 `tick` 顶层 symbol、exch、price、size、side、ts/tsu，Decimal 价格对齐跳动，正整数手数，未知方向用 unknown。非法行不撮合，报告异常并标识数据缺口。
- [x] 在 Market 收帧处立即记录 `time.time_ns()` 和当前连接代次，队列等待不改变时间。复用 `TradeKey`，按具体合约在分发前生成本地递增 sequence，跨重连/重启递增 generation。行情采集时间、接收时间分别写 `exchangeTime`、`receivedAt` 十进制纳秒字符串。`sourceKind="live"`。本地序号只能发现本地漏发，远端缺口另看供应商警告。新订阅者先收到带当前水位的 status，之后只收新逐笔。
- [ ] 三路分发分别进入 `live.Upstream` 的 subscribed、bar(row, closed)、gap，`live_aux` 的显示流，以及 `live_trades` 的不可合并增量流。允许图表预热和替换，不向交易流发送旧快照。慢消费者单独清队列、发送 overflow、结束订阅后重新建流。避免一个面板阻塞全局。保证旧 socket 的晚到帧在分发和消费两处均被拒绝。
- [ ] 首次接入和断线恢复都先建立共享 WS 的图表缓冲，再按任务 4 拉取已闭合分钟。复用 `Upstream.flush/settle`，对接入不完整、断线或缺口影响的分钟强制标为 provisional，即使延迟刷盘时已过发布时间也不写 have。完整 REST 成功后按分钟替换，重算受影响的 5m、30m 并向所有图表发 replace。失败或返回部分覆盖时保持缺口和重试入口，重启可恢复，未闭合分钟不被覆盖。补测第 37 秒接入、跨分钟断线、首次校正失败和重复校正，历史前后交易水位不变。
- [ ] 用假连接测试运行中权限降级、密钥撤销、单品种拒绝以及恢复。首个明确失权信号即撤销交易许可，清队列并作废相关代次，账户级错误覆盖全连接。重新授权后重新核实套餐、订阅及月份，等待对应品种的首笔有效新成交。心跳、测试连接成功和单独重启面板均不能解禁。
- [x] 保留 `TradeState` 六个枚举。用现有 `status.reason` 传稳定原因码，Trading 据此显示中文提示。交易流无可解析合约时由条款查询返回阻断原因，不伪造 `TradeKey`。Market 展示连接与交易许可分别判断。

| 情形 | 交易流 state | reason 示例 | Trading 行为 |
| --- | --- | --- | --- |
| 已获权限且映射有效，等新成交 | connected | awaiting_trade | 仅登记水位，首笔提交后才允许开仓 |
| 闭市、暂停、网络中断 | disconnected | market_closed、manual_disconnect、network_error | 分别等开市、手动重连或退避重连 |
| 无权限、延迟、权限未知 | disconnected | permission_revoked、delayed、permission_unknown | 停止交易，按授权范围展示 |
| 成交超时、时间异常 | stale | no_trade、clock_skew | 暂停，时钟恢复后重建边界 |
| 缺号、上游漏发、月份待核实 | gap | sequence_gap、ticks_lagged、mapping_uncertain | 清缓冲，映射未确认时禁止循环重订 |
| 队列溢出 | overflow | slow_consumer | 仅重建受影响的订阅 |
| 已确认切月 | contract_changed | rollover | 永久隔离旧账本，重新解析连续选图 |

- [x] 在 `LiveTradeStatusMessage` 增加可选的 `reviewFrom`、`reviewUntil`，均为与 `receivedAt` 同口径的 UTC 纳秒字符串，按左闭右开解释。覆盖最后一次可靠核实至停止旧流，若回溯切点更早则向前扩展并计入时钟偏差。无可靠起点时核查该旧合约全部模拟成交。重启后订阅旧合约也能获得隔离原因与范围。
- [ ] 下表为初始本地保护参数，测试用可控时钟核验边界，实连记录观测值后再调整。各品种独立计时，闭市显示下次开市，心跳不能刷新成交时间。

| 输入 | 动作和验收 |
| --- | --- |
| 约 15 秒 JSON ping 或原生 ping | 回 `{"op":"pong"}`，保留原生 pong。连续 45 秒无任何帧主动重连 |
| 开市后某品种连续 10 秒无新成交 | 该品种 stale，其他品种继续。行情采集至接收超过 5 秒或向未来偏移超过 2 秒时暂停并提示检查时钟 |
| `ticks_lagged`、feed 重启、序号缺口 | gap，冻结对应流，无法定位时冻结全连接，标记历史回补区间并建立新代次 |
| 网络断开、服务端异常 | disconnected，单一重连任务，1、2、4、8、16、30 秒封顶加抖动。稳定后复位，人工断开取消重试 |
| 4029 或连接超限、重连过快、429 | 分别至少等待 45 秒、60 秒或服务端 Retry-After，遵守更长限制，合并并发重试 |
| 401/403、plan_required、unknown_symbol、symbol_limit_reached | 显示可操作原因，停止相应重试，保留其他有效订阅。权限变更后重新确认 |
| 换月、换密钥、禁用、退出 | 关闭旧代次并丢弃缓冲。切换单个根时其余订阅若需重连也必须重新等待首笔 |

- [x] 复跑本项，检查连接释放、无任务泄漏和日志脱敏。提交 `feat(market): share real-time futures ticks across charts and simulated trading`。

## 任务 6　Trading 的 live_sim 会话与旧合约隔离

**文件**　修改 `modules/trading/backend/{subscriptions.py,entry.py,models.py,demo.py,sessions.py,ingress.py,matching.py,ledger.py}`。新增 `modules/trading/backend/market_time.py`、`tests/unit/trading/test_live_sim.py`。复用 P03 撮合与账务测试。

- [x] 运行 `Test-TickStreamCases tests/unit/trading/test_live_sim.py tests/platform/test_trading.py`。用任务 0 时钟验证新会话在非零当前时刻查条款、无 F 可启动、真实流能激活。现有 `resolve` 拒绝非 demo，`read` 只消费 fixture，`command` 缺省使用上一笔行情时刻。
- [ ] 测试下单、改价、增量改单和紧急平仓的时间边界。下面的最小断言只校验同代次新订单的比较，另用 P03 撮合测试验证跨代次等待、部分成交及重启未完成委托。

```python
def test_buffered_print_cannot_fill_new_order():
    assert not follows_order(100, 8, 101, 7)
    assert not follows_order(101, 9, 101, 7)
    assert not follows_order(102, 7, 101, 7)
    assert follows_order(102, 9, 101, 7)

def follows_order(received, sequence, accepted, watermark):
    return received > accepted and sequence > watermark
```

- [x] 抽出通用 UTC 纳秒、ISO 与条款查询，`Service.start/resolve/day_for` 用当前 UTC 时间调用 `market.instruments.terms` 和 `market.calendar.sessions`。核对 `sourceId=tickstream`、具体合约 ID、交易日和选中版本。保留 demo 的 F/T 时钟与 replay 的会话时钟。跟踪 `session.open`、`self.live` 和 `self.current`，按 sessionId 使用最新已提交账户，切回实时模拟时禁止复用启动时快照。
- [ ] `read/reconcile/consume` 对照模式校验 `sourceKind`、两种具体合约标识、订阅对象、generation 和 sequence。实时模式按本机时刻在入队与取出两次测龄。初始每合约最多 256 条，队列上限 2 秒，监测最老年龄、峰值、处理延迟及丢弃数。开市无新成交用独立定时器转 stale。缺号、超龄或溢出时先禁交易、清缓冲，按任务 5 的原因决定是否重订，connected 只更新代次和水位，当前合约首笔新鲜有效成交才能恢复。时钟回拨时暂停重建时间边界。
- [x] 在 `models.Order` 末尾追加内部可空字段 `acceptedGeneration: int | None = None` 和 `acceptedSequence: int | None = None`。复用 `received` 保存实际接受纳秒。会话锁内完成最新选图、权限、时钟、队列及代次复核后，采集接受时刻和该合约 Ingress 已收到的最高序号，通过 `Sessions.command(..., at=..., watermark=...)` 传入撮合器。`watermark` 为可空的 `(generation, sequence)` 整数对，和订单、请求回执同事务提交，不参与客户端请求内容的幂等比较。避免把内部字段直接通过 `asdict` 暴露给公开响应。
- [x] 新单、反手、改价及增量改单写入新边界，减量保留原边界与优先级。断流紧急平仓保留接受时刻和最后有效水位，无可靠水位时等下一次订阅握手。先验证身份、有效订阅代次和序号连续性，再调用上面的 `follows_order`。同代次使用订单水位与本次订阅起始水位的较大值，新代次使用新订阅起始水位，拒绝旧代次。始终要求 `receivedAt > received`，因此 Market 在下单前收到、Trading 下单后才收到的逐笔也不能触发新单。保留 P03 的 FIFO、价格、共享量、手续费及 unknown 方向规则。
- [x] 旧 P03 账本读取时缺字段默认空，原记录、撤单和幂等回执保持可用。只有 live_sim 存量单需要重新建立订阅下界，再等首笔有效成交。重启或同代次重订均清空旧缓冲，禁止以零水位回放。按旧持久化格式核对订单和回执，避免新增默认字段导致 `LedgerStore.replay_verify` 误判。demo 与 replay 保留原时钟和撮合行为。
- [x] 命令入口和 UI 同时拦截断流、超龄、闭市、权限与合约异常期间的新开、加仓、反手、改入场价。允许撤单、减量和仅减仓紧急平仓，紧急单显示待成交。换月旧账本进入 isolated，仅可撤减旧单和按 P03 人工结算。新月独立建账，不能跨月使用标价、触发旧单或替旧仓平仓。
- [x] 遇到 `mapping_uncertain`、权限降级或已过交易时段时，停止撮合已有挂单及更新标价。以账户状态、当前订阅令牌与最新许可共同判断，入队成功不代表已提交。逐笔出队后在写库前再次核验，已失效的在途任务不得复活旧流。收到 `contract_changed` 后按核查区间关联模拟成交 ID 与受影响的仓位、标价和盈亏，记录到本地审计信息并提供人工核对入口，不改写历史成交。
- [ ] 按现有生命周期合并活动选图、挂单和持仓的订阅。切图不撤销原合约风险监控。关闭最后活动面板或工作区时提示挂单和持仓数量，取消则继续，确认则释放交易订阅并保留账本。重开或重启后按品种等待首笔新成交，暂停时段不补撮。检查实时账本快照与写库路径，排除 `lastTrade` 原始行及行情事件回放，仅保留必要标记、去重水位和模拟交易结果。用合成哨兵查 SQLite、事件与诊断，验证写库失败回滚、重启无重复成交。
- [x] 复跑 `Test-TickStreamCases tests/unit/trading tests/platform/test_trading.py`。提交 `feat(trading): enforce live simulation freshness and contract boundaries`。

## 任务 6.1　订单水位恢复与逐笔处理能力

**文件**　新增 `tests/unit/trading/test_live_watermarks.py`、`tests/platform/test_tickstream_trading.py` 和 `scripts/acceptance/p06_load.py`。复用任务 0 的假传输，在本任务建立仅测试可用的 Host 注入入口，任务 7 复用。根据测量结果调整 `modules/trading/backend/{subscriptions.py,sessions.py,ledger.py,matching.py,ingress.py}`。

- [ ] 运行 `Test-TickStreamCases tests/unit/trading/test_live_watermarks.py tests/platform/test_tickstream_trading.py`。用旧订单格式与任务 6 的输出分别验证兼容加载和水位持久化。下表使用合成时钟，先断言账本和订单，再检查交易事件。重复同一 requestId 不得重置边界。

| 情景 | 必须观察到的结果 |
| --- | --- |
| 代次 4，接受时刻 101，最高序号 7 | 第 8 笔在 Market 于 100 收到，跨进程阻塞至 102 才交付，推进消费水位但不成交。第 9 笔于 103 收到才可成交 |
| 改价、增量、单纯减量 | 前两者重置时间和水位并重新排队，减量保留两者与优先级 |
| 同代次重订、跨代次、旧帧晚到 | 重订水位前的消息无效。代次 5 从水位 0 开始时首笔可撮合旧单，代次 4 后到的成交和状态均无效 |
| 部分成交后异常重启，重试原命令 | 只撮合余量，回执相同，订单、手续费和余额无重复，旧格式账本通过对账 |
| 10:00:00 窗口内刷新失败，10:00:05 上游切月，10:00:08 新月穿价，10:00:10 才确认 | 冻结后旧单不成交、旧仓不重估。另测刷新成功后上游无预警切月，审计能定位受影响的模拟成交和盈亏，重启后仍可见 |

- [x] `p06_load.py` 仅使用临时目录、合成四品种、真实多进程 Host 和 SQLite。固定种子 606，按单调时钟独立定速发送，均匀轮转 MNQ、MES、NQ、ES，禁止等待消费确认后再发下一笔。启动订阅并预热后开始计数。分别预置 0 和 1000 笔已结束委托，加上相同的一组合成挂单，覆盖部分成交和撤改。每组独立运行以下场景。

| 场景 | 四品种合计输入 | 验收条件 |
| --- | --- | --- |
| 持续 | 500 笔/秒 × 60 秒，共 30000 笔 | 完整消费并提交，无丢失、重复、跳号或错误暂停 |
| 突发 | 2000 笔/秒 × 5 秒，共 10000 笔 | 按相同标准核对，单独记录峰值与排空时间 |
| 故障 | 在单品种入队后阻塞其消费，超过 256 条或 2 秒 | 仅该流暂停，清缓冲后重新订阅，等待新成交，其他品种继续。另测全局写库失败按 P03 暂停并回滚 |

- [x] 分别实现 `--profile sustained`、`burst`、`fault` 与 `all`。运行 `& $py -B scripts/acceptance/p06_load.py --offline --profile all` 记录优化前结果。输出单份脱敏 JSON，按场景和订单规模记录计划及实际速率、发送与提交数、每品种序号缺口和重复数、队列峰值、最老年龄、接收至提交延迟 p50/p95/p99/最大值、排空时间、丢弃和暂停原因、撤单响应耗时及机器环境。发送器未达到目标速率时报告负载无效并重测。用独立期望序列逐笔核对成交、费用、余额和持仓，不能仅比对最后序号。
- [x] 将上述速率作为初始本机验收目标，报告偏差。实连后如需校准，先记录依据和新目标，再复验并保留原结果。正常场景不得以丢弃、合并逐笔或放宽 2 秒限制达标。故障场景单独核对预期丢弃数和恢复边界。任一断言失败或负载无效时脚本退出非零。
- [ ] 测量持锁时间、全账户序列化、历史订单重复写入与 UI 广播开销。按实测瓶颈减少重复写入、限制单次持锁处理量、合并 UI 展示更新。每笔仍独立完成 P03 的原子提交和去重，写失败不推进、不广播成交。复跑同一负载、专项测试及 `Test-TickStreamCases tests/unit/trading tests/platform/test_trading.py`。提交 `test(trading): verify live order boundaries and sustained tick processing`。

## 任务 7　工作区联动与端到端验收预演

**文件**　修改 `modules/trading/frontend/{api.ts,OrderPanel.tsx,AccountPanel.tsx,FillsPanel.tsx,OrderPanel.test.tsx,AccountPanel.test.tsx}` 与 `modules/trading/backend/subscriptions.py`。扩展 `tests/platform/test_tickstream_trading.py`，新增 `scripts/acceptance/p06_tickstream.py`。只在新增可选公开字段时修改契约声明及对应生成文件。

- [x] 先跑下方命令。验证无配置直达、配置后原选图恢复、切换时版本不一致不可提交。现有面板硬编码“暂无实时逐笔数据源”，配置后不会自动重解选图。

```powershell
Test-TickStreamCases tests/platform/test_tickstream_trading.py tests/platform/test_trading.py
npm.cmd --prefix web test -- ../modules/trading/frontend ../modules/market/frontend/board/DataSourcesTab.test.tsx
```

```tsx
const ready = { selected: 7, termsRevision: 7, active: true, pending: false }
expect(canSubmit({ ...ready, active: false })).toBe(false)
expect(canSubmit({ ...ready, termsRevision: 6 })).toBe(false)
expect(canSubmit({ ...ready, active: true })).toBe(true)
```

- [ ] 在真实 Host 集成测试中覆盖上述条件的实际来源。激活状态由后端交易许可、同一合约的新成交和当前选图版本共同决定。显示数据源、实际月份、交易日、行情时间差、模拟标识、暂停原因、撤单与人工结算入口。无 Chart、无源、仅 REST 成功、延迟账户分别给出可操作提示。Trading 通过平台面板目标跳转，禁止直接导入 Market 前端。
- [ ] 切月时即使选图 revision 没变，也要清除所有受影响工作区的旧目标并停用旧按钮。连续图重新查条款，显式选中的旧月份保持原身份且不可开仓。验证旧按钮提交、旧代次状态晚到、临时失权后仍有排队逐笔和恢复后仅一个品种先到首笔。显示映射待核实、受影响的模拟成交与盈亏核查范围，已确认隔离后仅允许撤减旧单和人工结算。
- [x] 为当前仍有活动面板且尚未解析成功的选图提供可取消的重试，初始 2 秒、最长间隔 30 秒，选图变化或关闭面板时取消，提供立即刷新。仅重新查询公开条款，禁止未启用时触发外网。旧异步结果不覆盖新 revision。两个工作区同账户不同选图分别提交正确合约，切图时旧按钮与挂单管理互不干扰。
- [ ] 离线探针用独立临时数据目录与假服务驱动实际前后端。仅测试入口可注入传输，明确显示“模拟行情”，不能开放生产端点重定向或任意主机设置。覆盖 401、错误替换、清除、无权限、闭市、单品种停更、溢出、旧代次、提前切月与迟报、重启、运行中失权、临时分钟校正失败和历史回补。支持 `--coverage-report` 指定输出路径，按任务 4.1 输出脱敏 JSON，含请求区间、每次重试及重启后各类覆盖、校正前后三周期差异和账本对账结果，探针无实连默认值，不能接触日常数据。
- [x] 用相同源做三周期并行、三图切品种、跨两个工作区和仅行情消费者场景。记录物理连接数、每根代码订阅次数、每种引用数、延迟和处理积压。验收一条物理连接，同根仅订阅一次，最后引用释放后关闭。回补期间隔离实时输入，比较前后订单 ID、状态、成交数、仓位、余额及最后消费水位，均不变化。重连后才允许新鲜逐笔影响账本。
- [x] 复跑本项。若契约变化先执行 `& $py -B scripts/contracts/generate.py`，检查差异无必填字段或权限扩展，再跑 `--check` 和 `Test-TickStreamCases tests/governance`。提交 `feat(trading): connect workspace selection to live source health`。

## 任务 8　阶段验收、截图和归档

**文件**　`docs/acceptance/P06/<本地时间批次>/`、本计划、[总体设计](2026-12-23-tradera-workspaces.md)、[开发总览](2026-12-23-tradera-development-plan.md)。每次复验新建批次，不修改 P02、P03 归档。

- [x] 在任务 0 初始化的终端执行。只保留已脱敏的测试输出，包含真实鉴权的运行禁止录制原始日志或网络跟踪。记录命令、版本、成功/失败/跳过数、异常和修复后复测。

```powershell
$batch = Get-Date -Format 'yyyyMMdd-HHmmss'
$dir = "docs/acceptance/P06/$batch"
New-Item -ItemType Directory -Path $dir
Copy-Item docs/acceptance/report-template.md "$dir/report.md"
git rev-parse HEAD | Set-Content "$dir/revision.txt"
& $py -B scripts/contracts/generate.py --check 2>&1 | Tee-Object "$dir/contracts.txt"
Test-TickStreamCases tests/unit/market tests/unit/trading tests/platform/test_trading.py tests/platform/test_tickstream_trading.py tests/platform/test_market_extension_sources.py tests/platform/test_quant_market.py tests/governance 2>&1 | Tee-Object "$dir/backend.txt"
npm.cmd --prefix web test -- ../modules/market/frontend/board/DataSourcesTab.test.tsx ../modules/trading/frontend ../modules/chart/frontend/selection.test.ts ../modules/chart/frontend/chart/presetLayout.test.ts ../modules/chart/frontend/engine/sync.test.ts src/shell/workspacePresets.test.ts src/shell/workspacePersistence.test.ts src/shell/workspaceWindowController.test.ts 2>&1 | Tee-Object "$dir/frontend.txt"
npm.cmd --prefix web run build 2>&1 | Tee-Object "$dir/build.txt"
& $py -B scripts/acceptance/p06_tickstream.py --offline --coverage-report "$dir/coverage.json" 2>&1 | Tee-Object "$dir/offline.txt"
& $py -B scripts/acceptance/p06_load.py --offline --profile all | Set-Content -Encoding utf8 "$dir/load.json"
foreach ($file in 'coverage.json','load.json') {
    $result = Get-Content -Raw -LiteralPath (Join-Path $dir $file) | ConvertFrom-Json
    if ($result.passed -ne $true -or -not $result.cases.Count) { throw "专项验收缺失或失败 $file" }
}
Copy-Item docs/acceptance/P02/baseline/before.json "$dir/before.json"
& $py -B tests/fixtures/tradera/run_w.py | Set-Content -Encoding utf8 "$dir/after.json"
```

- [x] 两个探针的 JSON 报告均含布尔字段 `passed` 和用例数组 `cases`，执行全部预定用例、核对预期数量且逐项通过后才能设为 true。失败时先保留已完成用例和原因，再退出非零。负载脚本 stdout 只写 JSON。任务 4.1 的覆盖对账和 6.1 的两种订单规模、三种负载均需在报告列出结果。如做过性能优化，附同机优化前后数据。
- [x] 运行 W 对账，基线版本与两条策略结果必须精确一致。失败保留差异并定位，不更新基线来消除差异。

```powershell
$before = Get-Content -Raw "$dir/before.json" | ConvertFrom-Json
$after = Get-Content -Raw "$dir/after.json" | ConvertFrom-Json
if ($before.version -ne $after.version -or $before.strategies.Count -ne 2) { throw 'W 基线或版本错误' }
& $py -B -c "import json,sys,pathlib; p=pathlib.Path(sys.argv[1]); a,b=[json.loads((p/f).read_text(encoding='utf-8-sig')) for f in ('before.json','after.json')]; assert a['version']==b['version'] and len(a['strategies'])==2 and a['strategies']==b['strategies']; print('W PASS')" $dir | Tee-Object "$dir/w-comparison.txt"
```

- [x] 准备相互隔离的离线、手填和环境配置实例，按顺序运行，先正常关闭上一轮的测试 Host 和 Vite。手填时去掉 `--tickstream-env`，环境配置时使用下面命令。每次新建空目录，不放入 F、T 或演示标记。确认端口空闲，遇占用同时改两端配置，禁止结束用户正在运行的 Host。

**终端 A · 开发 Host**

```powershell
$env:TALYX_DATA_DIR = Join-Path $env:TEMP ("TraderA-P06-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $env:TALYX_DATA_DIR
$env:TALYX_DEV_BACKEND = 'http://127.0.0.1:18036'
Write-Output $env:TALYX_DATA_DIR
& $py -B -m scripts.dev_host --data-dir $env:TALYX_DATA_DIR --port 18036 --ui-url http://127.0.0.1:15179/ --tickstream-env
```

**终端 B · 前端**

```powershell
$env:TALYX_DATA_DIR = Read-Host '终端 A 的隔离数据目录'
$env:TALYX_DEV_BACKEND = 'http://127.0.0.1:18036'
Remove-Item Env:TICKSTREAM_API_KEY -ErrorAction SilentlyContinue
npm.cmd --prefix web run dev -- --port 15179 --strictPort
```

- [x] 访问 [本地测试实例](http://127.0.0.1:15179/)。先用假密钥验证表单、失败、替换与清除，再用开发环境配置验证来源提示、空草稿和禁用后不重连。用相同手填目录重启一次验证凭据保留，验收结束通过 UI 清除该测试目录的凭据。测试 `.env` 文件由开发者本机管理，不输出内容。核对浏览器不能直接下载该文件，构建产物无测试哨兵。
- [ ] 已获授权时验证真实历史。至少各请求 MNQ、MES 最近一个完整交易日及跨越 7 天分界的区间。记录每段实际覆盖、权限截断和无法提供的区间。对一个完整时段在内存核算三周期 OHLCV，仅归档数量、边界、差异统计与许可允许的画面。用缺口重试验证历史修复不会驱动模拟成交。
- [ ] 在 CME 开市且账户确认 Realtime 时实连。逐一观察 MNQ、MES 的新鲜成交和本地接收时间差，在三图及第二工作区切换活动图表，核对根代码、实际月、连接数、订阅数。使用隔离模拟账户提交可识别的委托，断开后撤一笔、保留另一笔，重连先看到等待首笔，再逐品种恢复。记录本地模拟结果、重连次数、延迟分布、积压峰值与丢弃数。不能用历史、心跳、延迟行情或旧项目截图替代。
- [x] 休市时先做离线故障演练、凭据管理和授权历史对账，按已核实的 CME 日历记录下次开市的 UTC 与本地时间，开市后新建完整批次复验。真实条件不足时把已完成的自动化、离线应用截图与可用历史证据归入本批，明确未验证品种、权限、时段或网络及复验条件。离线图使用 `extra-XX-说明.png` 标记，不能冒充实连图。只剩外部依赖时写“待外部验证”，缺口误判、水位错误、负载未达标、功能或回归失败写“未通过”。后续另建完整批次。

### 必拍截图与结论

- `01-source.png`　完整窗口中的真实连接、脱敏配置来源、权限、订阅品种与连接数。
- `02-live.png`　开市时 MNQ、MES 的有效成交计数、时间差、活动图表及本地模拟标识。
- `03-offline.png`　主动断开后禁止增仓，原委托可撤。
- `04-recovered.png`　重连后同品种新成交解除暂停，附等待首笔的前置画面。
- `05-coverage.png`　真实历史请求与实际覆盖、截断或缺口，隐藏未经许可的行情。
- `06-key-input.png`　选择 Tick-Stream 后直接显示 API Key 密码框和测试、保存入口，使用假值。
- `07-key-managed.png`　已配置状态、更换与清除入口，附错误替换保留旧配置、清除后断开的画面。
- `08-dev-env.png`　开发环境配置来源与启用状态，输入框为空。
- `09-restricted.png`　无实时权限或延迟状态及下单拦截，附运行中权限降级、单品种陈旧和积压暂停画面。
- `10-rollover.png`　模拟换月后的旧单、旧仓隔离与人工结算入口，附切月前冻结与迟报核查范围。
- `11-shared.png`　三图和多工作区复用连接、选图切换与下单目标，附关闭面板后的计数变化。
- `12-backfill.png`　历史补齐前后覆盖变化，委托、模拟成交及持仓对账一致，附临时分钟校正与失败重试画面。

- [ ] 首图保留完整窗口。涉及密钥输入的场景用本地假值，真实画面遮盖鉴权、个人信息和无再分发许可的价格、图形与明细。保留模拟标识、状态、统计和操作结果，说明遮挡范围。附图使用 `extra-XX-说明.png`，逐项注明真实或合成。每个实现功能都要有对应的真实程序画面。
- [ ] 在 `report.md` 独立行内嵌每张 PNG，附脱敏状态统计、历史与账本对账、契约快照或无变化证明、W 结果、异常和未验证项。按 [验收归档规则](../../acceptance/README.md) 将归档校验脚本的阶段设为 P06、批次设为本次目录，验证 12 张必拍图及引用可读，再逐张人工复核。检查暂存区无密钥、原始行情或日常数据。
- [ ] 覆盖与负载专项、自动化、治理、构建、W、真实开市和历史、故障演练及全部截图均符合后方可标记通过。更新三份计划文档中的状态及报告链接，提交 `docs: archive P06 Tick-Stream acceptance evidence`，验收后合回 dev。P04 单独制定计划。
