# P01 未通过 · 损坏存档错误提示消失

2026-12-23，UTC+8，批次 20261223-175541，Codex。Windows 本地 Host 与 Chromium 真实应用前端，1600 × 960。使用独立目录 output/p01/trial，启动方式及合成样本同[最终报告](../20261223-180527/report.md)。本报告仅记录失败诊断，不计入最终通过数。

基于 4be02a1 和本轮修复中的工作树，最终修复见 a768265。重开、复制、模块启停和 Notebook 已可操作。将独立测试副本 workspace.layout.grid 改为 {}，打开时出现短暂错误提示后只剩空页面，没有返回入口。记录 1 项失败，未在同一候选版本完成整批验收。

补图 12 是故障，补图 13 是加入持久提示和返回入口后的诊断，补图 14 在加载中。该批次包含修复过程，不能用于最终通过判定。见[首轮](../20261223-174911/report.md)及[最终独立复验](../20261223-180527/report.md)。

## 现场截图

灰块遮盖图表左上报价、成交量及右下最新柱与价格标签。保留本轮全部截图。

![01-presets](01-presets.png)

![02-arranged](02-arranged.png)

![03-restored](03-restored.png)

![04-quant](04-quant.png)

![extra-04-window](extra-04-window.png)

![extra-05-notebook](extra-05-notebook.png)

![extra-06-original](extra-06-original.png)

![extra-07-ai](extra-07-ai.png)

![extra-08-developer](extra-08-developer.png)

![extra-09-blank](extra-09-blank.png)

![extra-10-enabled](extra-10-enabled.png)

![extra-11-state](extra-11-state.png)

![extra-12-corrupt](extra-12-corrupt.png)

![extra-13-recovery](extra-13-recovery.png)

![extra-14-reopened](extra-14-reopened.png)

![extra-15-copy](extra-15-copy.png)
