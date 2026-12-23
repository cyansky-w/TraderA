# P01 工作区预设与布局基础 · 复验通过

| 记录项 | 本次信息 |
| --- | --- |
| 阶段、功能与批次 | P01 · 20261223-180527，第三轮 |
| 时间与执行人 | 2026-12-23 18:05–18:11，UTC+8，Codex |
| 版本 | `feature/p01-workspace-presets`，候选版本 `a768265`，开发前 `563bc97`。见[工作树清单](worktree.txt)，原有文档改动及验收资料以外无未提交实现 |
| 环境 | Windows NT 10.0.26300，Python 3.13.9，Node 24.14.0，Playwright + Chromium Headless 153.0.8010.12，1600 × 960 |
| 数据与模式 | 隔离实例，合成日线用于布局。W v1 固定价格序列，起点分别为 2025-03-03 01:00 UTC 和 2025-01-01 00:00 UTC，离线策略撮合，无随机采样、无实盘 |
| 入口 | 本机 Host 18031、Vite 15174，首页、管理页和顶栏，存档“P01 · 布局验收” |
| 结论 | 通过。3 组必测项覆盖下表 9 个场景，9 通过、0 失败、0 跳过。候选版自动化测试 124 项通过，构建与契约检查通过 |

## 功能实测

| 场景 | 操作步骤 | 预期 | 实测 | 结论 | 证据类型与文件 |
| --- | --- | --- | --- | --- | --- |
| 入口与空白 | 首页新建，从管理页打开空白后点顶栏＋ | 五项可选，空白不预建面板 | 空白、看盘、量化研究、AI、开发均可选，空白显示添加面板入口 | 通过 | 截图 01、补图 04，前端测试 |
| 预设依赖与状态 | 在社区的已安装列表启用 P01 Demo，打开并关闭，再禁用 | 可用时传入初始值，禁用时说明原因 | 可选项 5 → 6 → 5，显示 P01 initial state OK，禁用后只在原因区显示 | 通过 | 截图 01、补图 05–07，治理与前端测试 |
| 自定义组合 | 从看盘打开图表与行情，添加 Agent，拖至右下并调整分隔，选中 Agent | 三面板可独立调整 | 图表占左列，右列上行情下 Agent，Agent 有活动标记 | 通过 | 截图 02 |
| v6 恢复与再次保存 | 命名保存、关闭、从管理页重开并再次保存 | 名称、尺寸、顺序及活动标签一致 | 图表 1120 × 912，行情 480 × 362，Agent 480 × 550，活动面板仍是 Agent，磁盘版本 6 | 通过 | 截图 02、03，[存档摘要](snapshot.json)和[窗口实测](windows.json) |
| 复制隔离 | 创建副本，拖动分隔，再切回原布局 | 原布局不变 | 副本列宽改至 1235 / 365，切回原布局仍为 1120 / 480，几何数组全等，工作区 ID 不同 | 通过 | 补图 01、02，存档摘要 |
| 独立窗口 | 在量化研究标签菜单中选择“在新窗口中打开”，切回原布局 | 两个窗口独立，原工作区保留 | 量化窗口可运行 Notebook，主窗口仍能打开原三面板。再次分离量化工作区也保持原布局 | 通过 | 截图 04、补图 10–12，窗口实测、窗口控制器测试 |
| 其余官方预设 | 管理页新建 AI，顶栏＋新建开发 | 对应面板打开 | AI 显示未配置模型时的连接引导，开发显示新建模块和模板 | 通过 | 补图 08、09 |
| 损坏存档 | 将隔离测试存档副本的 grid 置为空对象，再打开并返回管理页 | 持久提示，可退出，原文件不被修复 | “工作区已损坏”持续显示，点击“全部工作区”可新建空白，磁盘 grid 仍为空对象 | 通过 | 补图 03、04，存档摘要、持久化测试 |
| W 股票和加密资产 | 执行脚本并在 Notebook 重新运行两组策略 | 与开发前策略结果一致 | 两组参数、摘要、订单数、净盈亏全部相等 | 通过 | 截图 04、下方对账文件 |

## 四张必拍截图

实际应用前端全窗口截图。图表历史使用验收工具的合成日线，应用可能联网补齐最新一根。所有含图表的截图用灰块遮盖左上报价、成交量数值和右下最新柱与价格标签。行情面板展示数据仓库概况。W 仅用固定样本，不读取图中行情。

首页选择器。核对五个可选入口和下方禁用原因。

![首页预设选择器与空白入口](01-presets.png)

看盘新增 Agent 并调整分隔，保存前核对右下活动标签。

![保存前的图表、行情、Agent](02-arranged.png)

重开后核对顶栏名称、分隔位置和 Agent 下划线。

![重新打开 P01 · 布局验收](03-restored.png)

独立量化窗口第二次执行。代码先断言开发前、开发后和 Notebook 本次运行的完整策略数组相等，再显示结果。表格只显示四位小数及摘要前 16 位。

![量化工作台 Notebook 运行 W 基线](04-quant.png)

## 测试与对账

| 候选版执行命令 | 通过 / 失败 / 跳过 | 记录 |
| --- | --- | --- |
| `python -B tests/fixtures/tradera/run_w.py`，内部执行 `python -B -m pytest tests/unit/test_quant_b2_strategy_engine.py -q -o addopts=` | 20 / 0 / 0 | [开发前](../baseline/before.json)也通过 20 项，不重复计数。[开发后](../baseline/after.json) |
| `python -B -m pytest tests/governance/test_manifests.py tests/governance/test_boundaries.py tests/unit/platform/test_workspace_persistence.py -q -o addopts= --tb=short` | 12 / 0 / 0 | [治理与持久化](pytest.txt) |
| `npm.cmd --prefix web test -- src/shell/workspacePresets.test.ts src/shell/workspacePersistence.test.ts src/shell/PresetChooser.test.tsx src/shell/workspaceWindowController.test.ts src/shell/dockLayout.test.ts ../modules/market/frontend/board` | 92 / 0 / 0 | [前端 12 个测试文件](frontend.txt) |
| `python -B scripts/contracts/generate.py --check` | 退出码 0 | [检查](check.txt)及[Host、五个模块、manifest v5 快照](contracts/) |
| `npm.cmd --prefix web run build` | 退出码 0 | [TypeScript 与 Vite](build.txt) |

[样本及合约参数](../../../../tests/fixtures/tradera/manifest.json)和[执行脚本](../../../../tests/fixtures/tradera/run_w.py)使用 Quant ClockEngine。每组 5 根，初始资金 100000，RoundTrip 在第 0 根下买单、第 2 根下平仓单，按下一根开盘价撮合。A 股数量 100，永续数量 1。数据摘要为按键排序序列化样本的 SHA-256，完整值见基线。

| 品种 | 订单数 前 / 后 | 净盈亏 前 / 后 | 摘要前 16 位 |
| --- | --- | --- | --- |
| CN:600519.SH | 2 / 2 | −11.49975 / −11.49975 CNY | 1b5dfe03e45ead83 |
| OKX:BTC-USDT-SWAP | 2 / 2 | +490.32245 / +490.32245 USDT | 8d2a14b0b965bdc3 |

## 复现环境

从仓库根目录使用项目虚拟环境和已安装的 web 依赖。验收时，三个批次共用隔离目录 `output/p01/trial`，终轮新建独立命名布局，保留已打开的量化 Notebook 和故障副本。下列复现命令使用另一空目录，避免影响原记录。测试模块只有面板和预设，另有 Host 加载必需的空后端声明。首次启动后在社区管理其启停，不禁用官方模块。

```powershell
$env:PYTHONPATH="$PWD;$PWD\sdk"
$env:TALYX_DATA_DIR="$PWD\output\p01\replay"
$env:TALYX_DEV_BACKEND="http://127.0.0.1:18031"
$demo = Join-Path $env:TALYX_DATA_DIR 'installed-modules/p01demo'
if (Test-Path $env:TALYX_DATA_DIR) { throw '请使用新的空测试目录' }
New-Item -ItemType Directory -Path (Split-Path $demo) -Force
Copy-Item -Recurse docs/acceptance/P01/20261223-180527/fixture/p01demo $demo
& .\.venv\Scripts\python.exe -B scripts/contracts/generate.py --module-dir $demo
& .\.venv\Scripts\python.exe -B -c "import asyncio,os,pathlib; from scripts.acceptance.harness import _seed_offline_fixtures; asyncio.run(_seed_offline_fixtures(pathlib.Path(os.environ['TALYX_DATA_DIR'])))"
& .\.venv\Scripts\python.exe -B -m scripts.dev_host --data-dir $env:TALYX_DATA_DIR --port 18031 --ui-url http://127.0.0.1:15174/
```

另一终端设置相同的 TALYX_DEV_BACKEND 和 TALYX_DATA_DIR，在仓库根目录执行 `Set-Location web`，再运行 `node node_modules/vite/bin/vite.js --port 15174 --strictPort`，访问 `http://127.0.0.1:15174/`。按实测表操作。复现损坏存档时，仅在隔离目录的 platform/snapshots 内复制正常 v6 存档，使用新的 snapshotId 和 workspaceId，文件名对齐新 snapshotId，另设名称，将 workspace.layout.grid 改为 `{}`。Notebook 按图 04 执行并把 repo 改为当前仓库路径。

## 异常与复验

- [首轮](../20261223-174911/report.md)发现重开后行情抢焦点。[二轮](../20261223-175541/report.md)发现错误提示消失后无法返回。候选版限制未激活行情面板的自动聚焦，校验 v6 树并保留错误提示和返回入口，终轮复验通过。
- Windows 的 ZMQ 在 Proactor 下由 Tornado 增加 selector 线程，Notebook 正常完成。17:55:41 开发服务器记录过一次 WebSocket ECONNRESET，终轮未重现。终轮 Host 日志未见错误。构建提示 App 分块 686.12 kB，超过 500 kB 建议值。
- 本次通过范围是 P01。使用真实前端和本机 Host，未覆盖原生桌面壳、仓库全套探针、旧存档迁移或外部模型服务。“看盘”初始为图表和行情，三图在 P02。

## 补充截图

![副本调整后的分隔位置](extra-01-copy.png)

![切回后原布局未改变](extra-02-original.png)

![损坏存档持久错误与返回按钮](extra-03-corrupt.png)

![管理页新建空白及顶栏预设菜单](extra-04-blank.png)

![启用后六个可选项](extra-05-enabled.png)

![测试模块收到初始面板状态](extra-06-state.png)

![禁用后恢复五个可选项并显示原因](extra-07-disabled.png)

![AI 工作区的连接引导](extra-08-ai.png)

![开发工作区的模块工具](extra-09-developer.png)

![Notebook 运行后主窗口仍保持原布局](extra-10-main.png)

![再次在新窗口中打开量化研究](extra-11-new-window.png)

![量化窗口保留时返回主布局](extra-12-returned.png)

- [x] 本阶段必测项全部实测通过。
- [x] 4 张必拍图和 12 张补图均来自本批次真实前端并已复核。
- [x] 数据、脱敏、后台结果与回归记录已核实。
- [x] 阶段计划已链接本报告。
