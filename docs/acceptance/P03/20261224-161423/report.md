# P03 手动模拟交易验收

**通过**　2026-12-24，UTC+8，Codex 本地验收。独立工作树 feature/p03-trading，Windows、Python 3.13.9、Node 24.14.0、Playwright Chromium 151.0.7922.34。仅测试模拟账户，不连接交易商。

[窗口实测提交](commit.txt) b93fa5c，开始时仅新增归档目录，见[状态](worktree.txt)。[最终代码](final-commit.txt) e36c117 增加回放输入校验、分支归属、订单对账及测试。截图对应相同前端，最后一次后端调整由自动化复验。开发期间未合入 dev 的 Market 搜索修改。

## 复现

按 [P03 计划任务 8](../../../superpowers/plans/2026-12-23-p03-trading-core-live-trades.md) 启动。使用 output/p03/20261224-161423 下的 demo 和 plain 两个独立目录。demo 安装 futures_fixture、trading_demo 和 p03-demo.enabled。plain 不安装样例。服务端使用 scripts.dev_host 的 18033 端口，Vite 为 15176。两端切换目录时都停止再启动。手动体验可在新目录复制同一套输入，从“新建工作区”选择“日内交易”。先推进两次，点买入 1 手，点“已操作，继续”，再推进。图表是 P02 历史样例，成交仅使用演示逐笔。真实逐笔接入留给 P06。

Browser plugin not available。使用仓库 Playwright 启动独立 Chromium，在 TALYX 的工作区 iframe 内按可见标签、按钮和选项操作，读取渲染文本，使用 page.screenshot 和对话框局部截图。主视口 1760 × 1100，另测 1366 × 768 和 1232 × 880。页面标题、非空面板、无构建错误遮罩和交互结果通过。观察到 Chromium WebGL 读回性能提示，主动中断 Host 时连接暂时断开，恢复后重新同步。最后面板按钮被工具提示遮挡时用键盘 Enter 激活。未验证其他浏览器及桌面打包版。

## 功能实测

| 场景 | 预期与实际核对 | 证据 | 结论 |
| --- | --- | --- | --- |
| 选图 | 1m、30m、5m 无 Market 面板。关闭品种联动，右上 NQ 每跳 5.00，切回左侧 MNQ 每跳 0.50，均为 H2026。不用图表收盘价激活开仓 | 01、08、补 24 | 通过 |
| 市价开平 | 第三笔 21002，买成交 21002.25，浮动 −0.50，费用 0.60，权益 49998.90。平仓价 21012.25，毛利 20，费用合计 1.20，净利 18.80，余额与权益 50018.80 | 02、10、补 04 | 通过 |
| 别名及多工作区 | A 连续 MNQ，B 具体月份。账户 6c5dadbf，成交 18-0、订单 f39407c9 相同。4 面板 2 工作区一条上游，水位 3。B 改选 NQ 后 2 路，A 不变。关闭 B 后 A 平仓只成交一次 | 09、补 01–04、[事件](events.json) | 通过 |
| 限价与恢复 | 触价、unknown、同向均不成交。主动卖穿 20999.75 时按 21000 成 2 手。撤余量并保存布局，重启 Host 和 Vite，0e63f680 保持已撤，原 2 手持仓在。重试返回原提交回执，订单数不增加 | 03、04、补 05–07 | 通过 |
| 共享成交量及撤改 | 2+2 仅成交 2+1，改价和增量重排，撤余量。重复请求仍一笔，反手先确认，卖出 2 手待成交。多空反转后盈亏由纯撮合测试验证 | 补 19–23、35 | 通过 |
| 异常 | 断开、陈旧、缺号、溢出均禁开。断流撤单可用，紧急平仓保留原 2 手，恢复连接不成交，新逐笔到达平仓。慢写积压与重复紧急指令另以单测验证 | 05、12、补 08–10、33–34 | 通过 |
| 换月 | MNQZ2025 旧标记 21001，MNQH2026 新价 21000 不重估旧仓。隔离结算价 21001，毛亏 1、累计费用 2.40，余额 49996.60 | 11、补 11–12 | 通过 |
| 生命周期 | 工作区及面板最后引用提示，取消仍能推进，确认后停订。保持窗口打开中断 Host，重启恢复 934ec2fe 的 1 笔挂单和 2 手多仓，首笔新行情才恢复 | 06、07、补 13–14、29–30、36–38 | 通过 |
| 独立面板与降级 | 空白工作区只启动下单，打开账户、成交，重复定位共 3 面板。关图后可管原仓。只读查看不换交易账户。普通目录无控制且禁开。另测缺失 Chart、仅 Market 和 Trading、未就绪、禁用和启动失败 | 补 15–18、24–32 | 通过 |
| 回放隔离 | 纽约时间 09:30、09:35 开仓加仓，09:40 挂单，09:45 撤，09:50 平仓。09:42 分支仍有 2 手和挂单。恢复后相同输入的跨日权益一致。跨工作区、AI、代码调用及向 live_sim 注入被拒绝 | [后端复验](pytest-verified.txt) | 通过 |

## 自动化与对账

- 按任务 8 执行 Python pytest，含治理、真实多进程 Host、Market、Chart、Trading。[最终 92 通过](pytest-verified.txt)，0 失败、0 跳过。断流、重启和真实 F/T 跨窗口由浏览器验收，Host 自动化覆盖共享账户和未启动 Chart 两种目录。
- [Vitest 12 文件 72 项通过](frontend-verified.txt)，0 失败、0 跳过。[生产构建成功](build-final.txt)，Vite 有超过 500 kB 的分块提示。未修改分块策略。
- [契约生成一致](contracts.txt)，归档 [Market](market-contract.json)、[Chart](chart-contract.json)、[Trading](trading-contract.json)。[相同 stepId 重试](step-retry.json) 返回原游标、版本及行情水位。
- [账本复算](ledger.json) 逐本从成交重算费用、余额、净仓与均价，核对 11 个账户的订单成交量、撤销量、剩余量、持仓表与订单表。单测在第二条成交和延迟约束提交处分别制造故障，回滚后重开原库重试分配为 2+1。消费者队列限为 1，阻塞写线程并注入两笔，确认丢弃失效积压且新代次恢复。另测相同序号的两合约、选图回执、过期挂载和分支历史。
- [量化基线](before.json) 与[最终运行](after-final.json) 两组参数、数据摘要、订单数、净盈亏完全一致，[W 通过](w-comparison.txt)。CN:600519.SH 2 单 −11.49975 CNY，OKX:BTC-USDT-SWAP 2 单 +490.32245 USDT。策略引擎 20 项通过。
- [首次运行](pytest.txt) 沙箱纯测试启动 2.49 秒，超过原 2 秒门槛，84 通过 1 失败。[本机原命令复测](pytest-recheck.txt) 85 项通过。新增分支、日切、慢写、旧流、提交回滚和选图测试后再次在本机跑完整命令，未改阈值。测试记录中的本地目录已脱敏。

## 实现与计划的差异

市场增量的成交和状态由同一 Channel.send 分发。Trading 用事件流发送已提交的完整账户快照，前端按版本刷新，未另设增量事件联合类型。价格、金额和纳秒时间以字符串传输，委托输入的手数为整数字符串，视图中的已校验手数为有界整数。Chart 在工作区串行生成上报序号，后端校验并采纳为版本。重连与超时依靠提交校验、旧回执和重订快照。未做真实网络压力或券商测试。最后追加的[两项选图保护测试](verification-commit.txt)验证上报失败和服务端选择落后时拒单。逐项勾选对应验收目标，内部函数及测试组织以实际提交为准。

## 截图

12 张规定截图和 40 张补图。截图来自本批应用，全部已打开复核。补图 29 中默认 Chart 为独立背景，并未用于模拟成交。成交窗口显示各合约最新市场打印及个人成交明细。图表同步复盘及保护单不在本期。

![三图布局，右上选中 NQH2026，未收到逐笔](01-trading.png)

![MNQ 市价成交 21002.25，浮亏 0.50 美元](02-fill.png)

![限价单成交 2 手，剩余 1 手](03-partial.png)

![同目录重启后按原号重试，委托仍已撤](04-restored.png)

![断流时禁止开仓，保留原仓位，撤单见补图 33](05-disconnected.png)

![最后工作区的暂停提示，挂单 1 笔、持仓 2 手](06-lifecycle.png)

![原账本重开，等待新行情](07-resumed.png)

![快速切回 MNQH2026，最小跳动 0.25，每跳 0.50 美元](08-symbol-switch.png)

![第二工作区选具体月份，成交 18-0、订单 f39407c9 与补图 01 一致](09-multi-workspace.png)

![平仓后空仓，权益 50018.80 美元](10-closed-position.png)

![新月成交不改变旧月标记，旧挂单见补图 11](11-contract-roll.png)

![失联平仓待成交，原 2 手多仓保留](12-emergency-close.png)

![A 的订单和成交编号](extra-01-id.png)

![B 改选 NQ，订阅增至两路](extra-02-nq.png)

![A 仍为 MNQ，同一账户同一成交](extra-03-independent.png)

![开平两笔价格和双边费用](extra-04-both.png)

![触价、方向未知及同向后仍未成交](extra-05-unfilled.png)

![撤余 1 手后的订单 0e63f680](extra-06-cancel.png)

![重启恢复 2 手多仓和标记价](extra-07-restored-position.png)

![仅恢复连接，平仓仍待成交](extra-08-connected.png)

![下一笔有效行情后空仓](extra-09-flat.png)

![序号中断禁开仓](extra-10-gap.png)

![积压溢出禁开仓](extra-10-overflow.png)

![时钟推进 91 秒后行情陈旧](extra-10-stale.png)

![换月保留旧月挂单](extra-11-roll-order.png)

![旧月人工结算成交及费用](extra-12-settlement.png)

![取消关闭后继续推进](extra-13-cancel-close.png)

![原工作区新逐笔后恢复](extra-14-resumed.png)

![演示下单账户保持不变，查看实时模拟只读摘要](extra-15-readonly.png)

![1366 × 768 下单栏](extra-16-compact.png)

![浅色主题下 320 像素宽面板](extra-17-light.png)

![窄栏内部滚动至演示控制](extra-18-scroll.png)

![先后两笔各 2 手，共用 3 手成交量](extra-19-fifo.png)

![改价到 20999.50，剩余改为 2 手](extra-20-amend.png)

![确认全部撤单](extra-21-cancel-all.png)

![重复提交相同请求仅有一次成交](extra-22-duplicate.png)

![从 1 手多仓确认反手后，卖 2 手待成交](extra-23-reverse.png)

![所有 Chart 面板已关，仍可管理持仓](extra-24-no-chart.png)

![空白工作区的单个 Trading 启动入口](extra-25-launcher.png)

![从空白工作区单独打开模拟下单](extra-26-ticket.png)

![下单面板打开账户](extra-27-account.png)

![市场打印与个人成交窗口同时显示](extra-28-fills.png)

![最后交易面板的关闭提示，背景为独立 Chart 默认品种](extra-29-last-panel.png)

![最后面板确认框细节](extra-30-confirm.png)

![普通目录无演示控制，无法开仓](extra-31-plain.png)

![普通目录实时模拟账户初始摘要](extra-32-live.png)

![断开后仍可减量和撤单](extra-33-disconnected-cancel.png)

![断开期间撤单成功](extra-34-disconnected-cancelled.png)

![市价卖出委托已提交](extra-35-sell.png)

![工作区保持打开，Host 中断前](extra-36-before-exit.png)

![重启恢复原账户 934ec2fe，等待新行情](extra-37-after-exit.png)

![重启后第一笔行情恢复交易](extra-38-after-tick.png)
