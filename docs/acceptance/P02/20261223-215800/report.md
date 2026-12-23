# P02 第二批未通过

2026-12-23 21:58 UTC+8，Windows，提交 [6389475](commit.txt)。指定独立 --basetemp 后，[后端 102 项](pytest.txt)、[前端 135 项](frontend.txt)、[构建](build.txt)和 [W 回归](w-comparison.txt)通过，已取得[四路对账](reconciliation.json)、[布局](layout.json)、[运行摘要](signals.json)和下列截图。

扩大检查时发现[订阅前额外读取会导致 Chart 历史翻页、告警订阅失败](full-back.txt)，另有计时和启动超时。并行后端套件提前停止。[前端全量检查](full-front.txt)发现日期输入组件和颜色变量不符合设计规范，同时缺少项目锁定的 Chromium 版本。

[下一批复验](../20261223-230819/report.md)修复历史会话和日期框，安装匹配的无头浏览器，重新检查并重拍。旧档图片遮盖行情。

![合约目录与 MNQH2026 的条款、来源和时段](01-contracts.png)

![MNQ 三图，左侧 08:30 CT 成交量 6，右下 5m 成交量 9](02-three-charts.png)

![保存 MES 布局，右上 15m 活动，品种、十字线和时间开启](03-linked.png)

![独立 Notebook 调用 tq.data 的结果](04-research.png)

![从管理页重开原工作区，复核同步开关与活动图](05-restored.png)

![普通目录 BTC 三图及 2025-12-22 本地分钟库存](06-normal.png)

![通过两个运行 ID 读取 Signal 冻结输入和成交量](07-signal.png)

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
