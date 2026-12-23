# P02 期货数据、CME 日历与三图验收

**阶段结论为通过。** 本批按 [P02 计划](../../../superpowers/plans/2026-12-23-p02-futures-data-cme-three-charts.md)核对五组必测项、七张必拍图和二十张补图。扩展后端全量套件未跑完，详见末节。

| 记录项 | 本次信息 |
| --- | --- |
| 批次与执行人 | 20261223-230819，2026-12-23 23:08 至 12-24 凌晨，UTC+8，Codex |
| 版本 | feature/p02-futures-three-charts，[def9d17](commit.txt)。[当时未提交内容](worktree.txt)仅为早期验收记录 |
| 平台 | Windows 10.0.26300，Python 3.13.9，Node 24.14.0，Playwright 控制 Chromium 153.0.8010.12，1720 × 1000 |
| 数据 | [F 清单](../../../../tests/fixtures/tradera/futures_fixture/manifest.json)与合成逐笔。另用无 F 的 OKX 合成分钟线和 P01 验收目录副本。没有实盘操作 |
| 应用 | scripts.dev_host 端口 18032，Vite 15175。按目录分别启动，真实前端操作。Host 的其它模块可自行联网，F 与本地分钟线无需外部报价 |

## 功能实测

| 场景 | 操作与预期 | 实际结果 | 结论与记录 |
| --- | --- | --- | --- |
| 目录及合约 | 新目录搜索 MNQ，点详情、切换四品种，名称另开图 | 默认 MNQH2026。按 MNQ、MES、NQ、ES 顺序，乘数 2、5、20、50，最小跳动均 0.25，每跳 0.50、1.25、5、12.50 USD，每手每边 0.60、0.60、2.50、2.50 USD。切详情不换图 | 通过，01、补 03–05 |
| 交易日与聚合 | 查冬夏令时、维护、周末、假日、重复成交、乱序、缺口与换月 | 芝加哥前日 17:00 至当日 16:00，维护一小时。2025-12-24 12:15 CT 收市。12-14 23:00 UTC 从 Z2025 换到 H2026，拒绝跨换月点的单根月线 | 通过，[测试](pytest.txt)、02、补 02 |
| 三图和同步 | 看盘后点 MES，右上切 15m，切换十字线、点击时间、可见范围，保存、关闭、从管理页重开 | 初始左 1m、右上 30m、右下 5m。重开为 MES 1m/15m/5m，右上活动，品种、十字线和时间开启，周期及范围关闭。副本改 1h 后原图仍是 15m，六个图表 ID 各自独立 | 通过，03、05、补 06–11、[快照与图表库摘要](layout.json) |
| 普通目录及兼容性 | 只提供一天的 1m，检查 5m 和 30m。无分钟线时重试、手选。重开 P01 旧档 | 数据源列表未出现 F，BTC 三图量 1/30/5。只有日线时显示恢复入口，补入分钟线后手选成功。原 v6 单图 chart-3c67c1089446 保持 1D，左宽 1204，右宽 516，上下高 378/574 | 通过，06、补 16–20、[旧档基线](../baseline/legacy.json)、[复核](legacy.json) |
| 研究一致性 | Market、Chart、Notebook 和 Signal 逐行核对，另比对 W | 每路 1m 535 根，5m 533 根。时间与 OHLCV 零差异。两次 Signal 均使用全部四个品种、两组，没有剔除品种。股票与加密资产基线一致 | 通过，04、07、补 12–15、[逐行值](reconciliation.json)、[运行摘要](signals.json) |

### 研究核对点

交易日 2025-12-15 至 12-23，窗口为 12-14 23:00 至 12-23 23:00 UTC，左闭右开。每行按开盘纳秒、收盘纳秒、开高低收、量排列，按原始顺序比较。Notebook 使用单品种 tq.data，Signal 经 quant.create_object 和 quant.start_run 单独运行，再用 tq.run 读取各自材料。运行摘要里的冻结 ID 与自动对账的 Signal 冻结 ID 相同，均与 Notebook 独立。

| 12 月 22 日 UTC | 图上 CT | 周期 | 开 / 高 / 低 / 收 | 量 |
| --- | --- | --- | --- | --- |
| 14:30 | 08:30 | 1m | 21000 / 21001 / 21000 / 21001 | 6 |
| 14:31 | 08:31 | 1m | 21002 / 21002 / 21002 / 21002 | 3 |
| 14:30 | 08:30 | 5m | 21000 / 21002 / 21000 / 21002 | 9 |

1m 运行 `run-a3df7842ac4c4d99` 对应 `frz_c679d33d21c431be5997ea9e8ecff71c`。5m 运行 `run-7199b9b7b1c842a0` 对应 `frz_e78565e0eca5f30a2f8b31685674b95d`。合成行情刻意稀疏，图中大量单价柱呈短线。研究结果仅用于验证读取路径，不能推断收益或策略成交能力。

## 复现

在仓库根目录执行以下 PowerShell。将 $data 换成新的独立目录。命令使用本地开发实例，不占用日常 Host 的单实例锁。

```powershell
$env:PYTHONPATH="$PWD;$PWD/sdk"
$env:PYTHONUTF8='1'
$data="$PWD/output/p02/review-$(Get-Date -Format yyyyMMddHHmmss)"
New-Item -ItemType Directory "$data/modules/market" -Force | Out-Null
Copy-Item tests/fixtures/tradera/futures_fixture "$data/modules/market/futures_fixture" -Recurse
& .\.venv\Scripts\python.exe -B -m scripts.dev_host --data-dir $data --port 18032 --ui-url http://127.0.0.1:15175/
```

第二个终端在根目录设置 `$env:TALYX_DEV_BACKEND="http://127.0.0.1:18032"`，运行 `npm.cmd --prefix web run dev -- --port 15175 --strictPort`。打开 [本地界面](http://127.0.0.1:15175/)，新建看盘或量化研究。普通环境用 `tests/fixtures/tradera/seed_p02_normal.py <新目录>` 代替创建目录和复制 F，传 `--empty` 可只保留日线。空目录恢复测试在重试后由同一脚本的 add_minutes 写入合成数据，再从搜索结果选中 OKX。独立 Signal 使用 `tests/fixtures/tradera/run_p02_signal.py <新目录>` 在启动界面前生成两次运行，打开该目录的 P02 · Signal。两脚本均使用项目虚拟环境和上面的 PYTHONPATH。

## 截图

![合约目录与 MNQH2026 的条款、来源和时段](01-contracts.png)

![MNQ 三图，左侧 08:30 CT 成交量 6，右下 5m 成交量 9](02-three-charts.png)

![保存 MES 布局，右上 15m 活动，品种、十字线和时间开启](03-linked.png)

![独立 Notebook 调用 tq.data 的结果](04-research.png)

![从管理页重开原工作区，复核同步开关与活动图](05-restored.png)

![普通目录 BTC 三图及 2025-12-22 本地分钟库存](06-normal.png)

![通过两个运行 ID 读取 Signal 冻结输入和成交量](07-signal.png)

### 补充证据

![预设选择器保留看盘入口](extra-01-presets.png)

![左图移到 08:31 CT，第二根 1m 成交量为 3](extra-02-minute.png)

![MES 详情不改变左侧 MNQ](extra-03-mes.png)

![NQ 合约详情](extra-04-nq.png)

![ES 合约详情](extra-05-es.png)

![关闭十字线、时间和可见范围同步](extra-06-cross-off.png)

![开启三项同步后在右上图点击并缩放](extra-07-sync.png)

![关闭菜单看完整 MES 布局](extra-08-saved.png)

![在副本中将右上改为 1h 并保存](extra-09-copy.png)

![独立窗口打开副本，右上为 1h](extra-10-window.png)

![切回原工作区，右上仍为 15m](extra-11-original.png)

![两次独立 Signal 的对象和结果](extra-12-signals.png)

![1m Signal 运行第 1 次的 IC 结果](extra-13-signal-1m.png)

![5m Signal 的四品种、公式和参数](extra-14-signal-5m.png)

![5m 第 1 次运行的分组结果](extra-15-results.png)

![仅有日线时的恢复入口](extra-16-empty.png)

![重试后搜索 OKX 本地品种，MT5 未运行提示不影响 OKX](extra-17-select.png)

![补入本地分钟线后，手选同一品种恢复三图](extra-18-recovered.png)

![普通目录三张历史图的成交量](extra-19-normal.png)

![P01 原存档的单张日线及两个右侧面板，已遮盖行情数值及绘图区](extra-20-legacy.png)

## 测试与对账

| 实际运行的检查 | 结果 | 证据 |
| --- | --- | --- |
| 计划任务 6 的 pytest，另指定独立 --basetemp=output/p02/pytest-20261223-230819 | 103 通过，0 失败，0 跳过。三条依赖警告 | [pytest](pytest.txt) |
| npm.cmd --prefix web test，计划清单加 watch.test.ts | 135 通过，0 失败，0 跳过 | [前端](frontend.txt) |
| npm.cmd --prefix web test 全量 | 两批 864 + 57 通过 | [921 项日志](front-recheck.txt) |
| npm.cmd --prefix web run build，scripts/contracts/generate.py --check | 类型检查、构建、公开契约校验通过。保留包体积警告 | [构建](build.txt)、[契约检查](contracts.txt)、[Market](market-contract.json)、[Chart](chart-manifest.json) |
| tests/fixtures/tradera/run_w.py | 前后策略测试均 20 通过。两组各 2 笔订单，净损益分别为 −11.49975 CNY、490.32245 USDT，参数和数据摘要一致 | [之前](before.json)、[之后](after.json)、[对比](w-comparison.txt) |

## 异常与复验

- [首批记录](../20261223-215411/report.md)的 TEMP 目录冲突通过独立测试目录解决。[第二批记录](../20261223-215800/report.md)发现实时订阅与组件规范问题。修复后仅在历史会话的默认窗口为空时回查本地历史，日期框使用 TxInput。安装项目所需 Playwright Chromium 1234 后全量前端通过。
- 扩展后端全量并行运行提前停止，479 通过、6 跳过、13 失败。修复后[重跑这 13 项和 4 项行情测试](extra-back.txt)，15 通过、2 项计时超限。[单独复测](timing.txt)投影通过，告警 P99 仍超限。同机再对照，[dev](timing-dev.txt) 为 38.04 ms，[当前分支](timing-branch.txt) 为 14.84 ms，门槛 20 ms，均触发 500 次。存在性能波动。本报告只确认 P02 必测范围通过，不宣称后端全量通过。
- [本批应用日志](host.txt)未发现未处理异常。Windows 的 ZMQ 使用 Tornado 额外选择器线程。旧档来自 P01 真存档副本，保留原名及原分隔，已遮盖旧档价格、数量和绘图区。截图中的独立窗口由浏览器前端打开。手选时可见非目标 MT5 未运行提示。
- CME 股指日历使用 CMES 与 pandas_market_calendars 5.7.2 的 Globex Equity 规则交叉检查，范围 2024-01-01 到 2026-01-31，范围外标为 unknown。CME 官网访问超时，未逐项核对交易所公告，尤其 2025-01-09 的临时收市。接入实盘前应另行核实。P02 不提供实时逐笔流、交易撮合或 CME 策略成交。

- [x] 阶段必测项已实测。
- [x] 七张必拍和二十张补图均来自本批真实前端并已复核。
- [x] 已核对数据来源、脱敏、后台结果与回归记录。
- [x] 设计文档及开发总览已链接本报告。
