# P06 Tick-Stream 阶段验收记录

**结论为待外部验证。** 独立分支已实现数据源配置、历史与实时接入、三图共享以及 Trading 本地模拟。本批只验证离线行为，未连接真实账户，未向券商发单。正式必拍图 0/12，离线补充图 39 张。保留分支，暂不合回 dev。

| 记录项 | 本次信息 |
| --- | --- |
| 计划与批次 | [修订计划](../../../superpowers/plans/2026-12-24-p06-tickstream-market-data.md) · 20261224-221100 |
| 执行人和时间 | Codex，2026-12-24 晚至 12-25 下午，UTC+8 |
| 版本 | feature/p06-tickstream，基线 59295a9，应用 ef98684，验收工具 4114e90、9b06df2，[完整提交号](revision.txt)。归档及状态文档另提交。未引入 dev 未提交的 Market 搜索功能 |
| 环境 | Windows 11 10.0.26300，Intel64 Family 6 Model 183，Python 3.13.5，Node 24.14.0，Playwright Chromium 151.0.7922.34 |
| 数据 | 每次新建临时目录。基于假 REST 和 WebSocket 的合成行情、模拟账户和假值。交易场景使用 2026-12-14、12-21 或本机时钟，负载序列固定轮转，场景标识 606 |
| 入口 | 独立工作树，Host 18036，Vite 15179，日内交易预设，Market → 数据 → 数据源 → Tick-Stream。测试完成后关闭测试进程 |

## 功能实测

| 场景 | 操作与预期 | 实测 | 结论与证据 |
| --- | --- | --- | --- |
| 选源与配置 | 测试不保存，错误替换不改变旧值，清除后停用 | 401 候选被拒绝，清除后需主动启用开发值 | 离线通过，图 06–08 |
| Windows 重启 | 手填测试值，重启同目录 Host，输入框不回显 | 重启后显示本机凭据并恢复订阅，UI 清除后单独检查临时凭据已不存在 | 通过，[检查记录](credential-check.txt) |
| 开发配置 | 显式读取工作树根 .env，进程优先于文件，本机凭据优先于两者 | 单测验证只读、目录与模块隔离，浏览器访问临时无密钥 .env 返回 403。图 08 通过开发存储适配器注入假值 | 离线通过，[Vite 检查](vite-check.txt) |
| 三图和多窗口 | 选择 MNQ 与 MES，各自下单，释放面板 | 两个工作区各持仓一手，连接数 1，面板数 4 → 3，仓位保留 | 离线通过，图 01、02、11 |
| 断流和恢复 | 断开后禁止增仓，撤单，重连等待对应品种新成交 | 可撤单，等待期间不可开仓，恢复后可提交 | 离线通过，图 03、04 |
| 权限和过载 | 延迟、运行中失权、停更、积压时拦截 | 提示暂停原因，订阅上限仅冻结对应品种，心跳不会解除休市 | 离线通过，图 09 及日志 |
| 换月 | 刷新失败时冻结，确认新月后隔离旧单和旧仓 | MNQZ2026 一手一单隔离，转至 MNQH2027。核查区间 13:59:55–14:07:07 UTC，关联一笔模拟成交，可人工结算 | 离线通过，图 10 |
| 回补 | 暂停逐笔，在同一 Host 先失败再补齐具体月份的半小时 | 30 根临时分钟保留，失败 1 处缺口，重试后 0 处，四次账本快照一致 | 离线通过，图 12 及[对账](host-reconciliation.json) |
| 供应商实连 | 授权历史、跨七天分界、开市成交及重连 | 未配置真实密钥，未发鉴权请求，休市。MNQ、MES 的实际可用性、实时权限和覆盖均未验证 | 待外部验证 |

## 测试与对账

| 检查 | 结果 | 记录 |
| --- | --- | --- |
| 后端、平台与治理 | 448 通过，无失败或跳过。3 条依赖弃用警告来自 NumPy 时间单位和 aiohttp BasicAuth | [backend.txt](backend.txt) |
| 前端 | 11 文件，61 通过，无失败或跳过 | [frontend.txt](frontend.txt) |
| 类型检查及生产构建 | 通过，Vite 提示有压缩前超过 500 kB 的构建分块 | [build.txt](build.txt) |
| 契约生成检查 | 退出码 0。Market 状态仅追加可选 reviewFrom、reviewUntil，六种状态不变 | [契约差异](contracts.txt) |
| W 对账 | 20 测试通过。版本 1，两条 RoundTrip 策略 CN:600519.SH、OKX:BTC-USDT-SWAP 结果与 P02 基线逐项一致 | [基线](before.json) · [本次](after.json) · [比较](w-comparison.txt) |
| 历史和连接专项 | 5/5 通过 | [输出](offline.txt) · [覆盖统计](coverage.json) |
| 负载专项 | 固定笔数 6/6，补充时长 6/6 | [固定笔数](load.json) · [补充时长](load-duration.json) |

### 历史覆盖与交易隔离

- 在第 0、6、22 秒收到不完整应答，每次重开 SeriesStore 后缺口仍可重试。只补中间一分钟，重复提交和旧缺档响应没有改变补齐结果。1080 分钟中 540 个独立缺口均可定位。
- 30 分钟样例第一次校正失败，第二次校正后 1m、5m、30m 分别得到 30、6、1 根，各周期的开高低收量均有相应数量的变化，总量均从 30 变成 60。跨七天分界走历史和近期两个接口，超限及权限截断保留缺口。
- 独立探针使用单独的临时 Sessions，订单部分成交一手、剩余一手，代次 4、序号 8，余额 49999.40，回补前后一致。连接探针为 MNQ 4 个引用、MES 1 个引用，每根一次订阅，失权后清队列，释放最后引用时关闭。
- 另在真实多进程 Host 隔离逐笔输入，保留心跳。对 MNQZ2026 的 2026-12-10 15:00–15:30 UTC 窗口通过测试夹具调用实际 Upstream.flush、settle 和 Data.fill。失败和成功前后各读一次 SQLite，四次均为同一笔已成交委托、余量 0、成交 1、持仓 1、均价 101.25、手续费 0.60、余额 49999.40、代次 2、序号 11。此次固定分片重试由夹具驱动。界面“重试全部数据集缺口”另有操作记录，不能据此推断所有历史均可补齐。

### 四品种逐笔负载

真实多进程 Host 与 SQLite，MNQ、MES、NQ、ES 均匀轮转。每个订单规模各测持续、突发和故障。正常组逐品种校验，合计 80000 笔全部提交，无丢失、重复、跳号或错误暂停。下表延迟从本机接收到提交完成计算。

| 历史委托 | 场景 | 目标 / 实测速率（笔/秒） | 提交 / 发送 | P99（ms） | 排空（ms） |
| ---: | --- | ---: | ---: | ---: | ---: |
| 0 | 持续 | 500 / 502.51 | 30000 / 30000 | 8.74 | 1.66 |
| 0 | 突发 | 2000 / 2006.20 | 10000 / 10000 | 10.74 | 7.49 |
| 0 | 阻塞 MNQ | 1000 / 1005.10 | 3616 / 4000 | 10.07 | 4.08 |
| 1000 | 持续 | 500 / 502.42 | 30000 / 30000 | 7.36 | 3.94 |
| 1000 | 突发 | 2000 / 2006.01 | 10000 / 10000 | 12.46 | 15.08 |
| 1000 | 阻塞 MNQ | 1000 / 1003.50 | 3615 / 4000 | 9.96 | 4.07 |

- 两次故障仅 MNQ 的队列达到 256，计入溢出触发笔后各清除 257，余下 127 / 128 笔处于重新订阅和等待恢复期间。其他三品种各 1000 笔完整提交。每组都按 2 手加 1 手在 100.25 成交，合计 8 笔，四品种各持 3 手。手续费 18.60，余额 49981.40，另有四笔减量及撤单。逐品种峰值、撤单响应、延迟分布见 JSON。
- [优化前](load-before.json)正常组只提交 15535、1356、1266、30 笔。[初次复跑](load-prior.json)全部消费，但采用 1% 速率容差，部分发送速率不足。最终取消容差，调度目标略高 0.5%。固定笔数约 59.7 秒和 4.98 秒发完。另加 1% 笔数，持续两组各 30300 笔、约 60.30 秒，突发两组各 10100 笔、约 5.03 秒。两种规模均超过目标时长和速率，正常组全部消费。
- 每批最多处理 8 笔，每笔分别提交。标价及序号差量使用 SQLite WAL NORMAL，订单、成交和账户快照保留 FULL。**机器突然断电可能丢失最近几笔标价及对应序号。** 已测失败回滚及进程重启，未做物理断电试验。满压使用面板引用模拟消费者，未测浏览器满压渲染或真实网络延迟。

## 复现步骤

在独立工作树根目录使用 PowerShell 7，按[计划任务 0、8](../../../superpowers/plans/2026-12-24-p06-tickstream-market-data.md)安装依赖和设置路径。下列命令在本批分次运行，复验使用新的输出目录。

```powershell
$py = '.\.venv\Scripts\python.exe'
$env:PYTHONPATH = "$PWD;$PWD\sdk"
& $py -B scripts/contracts/generate.py --check
& $py -B -m pytest -q -o addopts= tests/unit/market tests/unit/trading tests/platform/test_trading.py tests/platform/test_tickstream_trading.py tests/platform/test_market_extension_sources.py tests/platform/test_quant_market.py tests/governance --tb=short
npm.cmd --prefix web test -- ../modules/market/frontend/board/DataSourcesTab.test.tsx ../modules/trading/frontend ../modules/chart/frontend/selection.test.ts ../modules/chart/frontend/chart/presetLayout.test.ts ../modules/chart/frontend/engine/sync.test.ts src/shell/workspacePresets.test.ts src/shell/workspacePersistence.test.ts src/shell/workspaceWindowController.test.ts
npm.cmd --prefix web run build
& $py -B scripts/acceptance/p06_tickstream.py --offline --coverage-report output/coverage.json
& $py -B scripts/acceptance/p06_load.py --offline --profile all
& $py -B -c "from scripts.acceptance import p06_load as load;import sys;load.PROFILES.update(sustained=(500,30300),burst=(2000,10100));sys.exit(load.run(load.main()))" --offline --profile all
& $py -B tests/fixtures/tradera/run_w.py
```

- 运行 `& $py -B -m scripts.acceptance.p06_ui --offline --dev-example --rollover`，另一终端将 TALYX_DATA_DIR 设为该进程打印的临时 trial 目录，将 TALYX_DEV_BACKEND 设为 http://127.0.0.1:18036，移除前端进程中的开发变量后运行 `npm.cmd --prefix web run dev -- --port 15179 --strictPort`。打开 http://127.0.0.1:15179/ 并选择日内交易。仅使用假值。省略 --rollover 时使用本机时间。
- 同一 Host 校正预演使用 --rollover。先开启开发来源、选 MNQ，完成一手模拟成交。在 trial 的父目录写入内容为 paused 的 mode 文件，等待停更。依次新建空文件 prepare、settle、repair，每步等待对应 prepared.json、failed.json、repaired.json 出现，打开 Library → 1-minute bars 核对相同月份和起止。恢复 mode 为 normal。该场景将假历史窗口限制在七天，避免后台预热遮挡当前分片。其他试验使用独立临时目录。
- 重启试验换用 `--offline --restart-trial --rollover`，使用夹具认可的测试值，保存后在 trial 内建空文件 restart，待 Host 重启后重新打开面板，检查凭据来源并清除。只核实当前临时目录对应的 Windows 测试凭据。
- 按计划比较 W 基线与本次 version、strategies。按[归档规则](../../README.md)检查独立引用、PNG 可读性与图像内容。补图清单与正式必拍清单分别核对。

## 异常及复验条件

1. 早期预演出现了历史问题字段不符合契约、私有刷新路由缺少权限标记、换月迟报后旧月仍保留错误覆盖等问题，均已修复并复测。换月补测在 14:01:30 UTC 切月，原三个一分钟区间仅保留 14:00 的完整旧月柱，旧请求晚到不能重新写入失效区间。临时写入不能覆盖已校正的 REST 分钟。
2. 主目录及工作树均未发现 .env，进程无开发变量。未验证真实订阅、握手路径、套餐字段、具体月编码、历史授权范围及实际延迟。CME 官网拒绝自动抓取，目前以 pandas_market_calendars 5.7.2 对照，范围至 2027-03-19，需复核[时段和最后交易日证据](../../../../tests/fixtures/tradera/tickstream/cme-evidence.md)。按本机日历，下一次开市预计为 2026-12-27 23:00 UTC，即北京时间 12-28 07:00。
3. 后续新建隔离目录和正式批次。通过 Market 选中 Tick-Stream 输入本机凭据，或在本工作树根 .env 配置 TICKSTREAM_API_KEY 并按任务 8 显式使用 --tickstream-env，界面仍需启用。核验 MNQ、MES 最近完整交易日及跨七天历史，开市时确认 Realtime、新鲜首笔、两工作区共享、断开撤单、分品种恢复。按许可遮盖行情和个人信息，补齐正式 01–12 文件后再决定合并。
4. 早期截图和后续补拍来自不同隔离实例。未选品种的空图、双窗口加载中、暂停输入时的 Chart 连接提示及禁用源提示均保留现场。连接计数、合成价格和模拟账户仅证明本地行为。默认密码控件掩码，未使用真实密钥、真实逐笔或个人账户，无额外图像遮挡。

## 截图

以下均为真实应用窗口中的**合成行情**。编号对应正式清单中的检查场景，文件统一带 extra 前缀。

![合成行情 · 连接总览，核对完整窗口、模拟源、订阅和三图](extra-01-connected.png)

![合成行情 · 模拟委托成交后核对持仓与手续费](extra-02-fill.png)

![合成行情 · 校正试验后恢复逐笔，显示供应商采集至本机接收的时间差](extra-02-latency.png)

![合成行情 · 手动断开后禁止增仓，保留原委托](extra-03-offline.png)

![合成行情 · 断开时撤销挂单](extra-03-cancel.png)

![合成行情 · 重连后等待本合约首笔，可能暂留上次禁用的提示](extra-04-wait.png)

![合成行情 · 新鲜成交到达后恢复模拟下单](extra-04-recovered.png)

![合成行情 · 合成行情的覆盖范围与数据源](extra-05-coverage.png)

![合成行情 · 行情库的分钟数据集和来源](extra-05-library.png)

![合成行情 · 选中 Tick-Stream 后的密码输入框和测试、保存入口](extra-06-key-input.png)

![合成行情 · 已配置的本机凭据及替换、清除入口](extra-07-managed.png)

![合成行情 · 错误候选被拒绝，旧配置保留](extra-07-wrong-key.png)

![合成行情 · 无回退值时清除并断开](extra-07-cleared.png)

![合成行情 · 清除后开发值可用，仍须主动启用](extra-07-cleared-dev.png)

![合成行情 · Windows 隔离凭据试验，保存后还未选择图表](extra-07-saved.png)

![合成行情 · 同一临时目录重启 Host 后恢复本机配置和订阅，输入框无明文](extra-07-restarted.png)

![合成行情 · 重启试验完成后从 UI 清除，连接已断开](extra-07-removed.png)

![合成行情 · 开发来源提示及空草稿](extra-08-development.png)

![合成行情 · 圣诞假期休市，两个面板显示下次开市时间并拦截开仓](extra-09-closed.png)

![合成行情 · 延迟套餐无法实时模拟](extra-09-delayed.png)

![合成行情 · 运行中撤销权限，停止开仓](extra-09-revoked.png)

![合成行情 · MNQ 停更后暂停，持仓可见](extra-09-stale.png)

![合成行情 · 按钮下方可见积压溢出，顶部已进入等待新成交阶段](extra-09-overflow.png)

![合成行情 · 切月之前核对旧月和账户状态](extra-10-before.png)

![合成行情 · 风险窗口核实失败，冻结旧月](extra-10-freeze.png)

![合成行情 · 旧单和旧仓隔离，保留人工处理入口](extra-10-isolated.png)

![合成行情 · 新月目标与旧月迟报核查范围](extra-10-rollover.png)

![合成行情 · 工作区选择 MNQ，核对实际月份](extra-11-mnq.png)

![合成行情 · 另一工作区选择 MES](extra-11-mes.png)

![合成行情 · 第二工作区加载中的过渡状态](extra-11-dual.png)

![合成行情 · 两个工作区准备完成](extra-11-ready.png)

![合成行情 · 两个工作区共用一条连接，MNQ、MES 分别持仓](extra-11-first.png)

![合成行情 · 关闭一个账户面板后面板数下降，持仓仍在](extra-11-released.png)

![合成行情 · 数据集详情显示完整时段分片、1380 根和重试入口](extra-12-detail.png)

![合成行情 · 另一次请求无完整分钟，观察缺口提示](extra-12-gaps.png)

![合成行情 · 触发数据集更新后的中间状态](extra-12-refreshed.png)

![合成行情 · 固定 MNQZ2026 半小时窗口，30 根临时分钟待核实](extra-12-prepared.png)

![合成行情 · 同一窗口首次校正返回 0 根，仍有 1 处缺口](extra-12-failed.png)

![合成行情 · 同一窗口重试达到 30 根、0 处缺口，账户仍有 1 手、1 笔成交](extra-12-repaired.png)

## 归档核对

- [x] 离线补图、脱敏统计、契约与 W 回归记录已核对。
- [x] 已在开发总览、总体设计和阶段计划登记本批结论。
- [ ] 真实历史及开市行情实测通过。
- [ ] 正式 12 张必拍截图全部归档并逐张复核。
- [ ] 阶段最终验收通过并合回 dev。
