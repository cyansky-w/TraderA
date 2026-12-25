# Trading 统一下单入口复验

**通过。** 在「日内交易」工作区内，交易表单按当前图表合约切换。添加 Trading 的默认入口、账户与持仓、成交窗口共用同一套选图规则。旧版永续面板 ID 仅供恢复布局。布局预设决定默认图表，不决定交易市场。

| 项目 | 本批记录 |
| --- | --- |
| 版本 | feature/crypto-simulation · 945069c，基于 2610595 |
| 执行 | Codex，2026-12-25 22:37–23:13 北京时间，Windows 10.0.26300，Python 3.13.5、Node 24.14.0、Chromium 151.0.7922.34，1660 × 1040 |
| 环境 | 本地 15199，Host 18049，独立验收数据。CME 为 P03 离线演示，Binance 为公开 USDT 本位永续行情。仅本地模拟，未连接实盘 |
| 启动 | 本机项目根目录执行 `.\output\crypto\unified.ps1 start`。其他环境按 [P03 演示配置](../../P03/20261224-161423/report.md)安装 futures_fixture、trading_demo、p03-demo.enabled，使用本分支的 dev_host 和 Vite，启用 Binance 公开源 |

## 操作和检查

1. 创建「日内交易」，在市价开平仓演示推进两次，确认 MNQH2026 的手数、每跳价值和美元账户。切到 BTCUSDT.P，核对数量单位、杠杆、标记价、费率和 USDT 余额。选方向后先核实空仓，再点带数量和合约的提交按钮。
2. BTC 买入 0.002，10×。切回 MNQ 后美元模拟账户保持 50,000，另一个账户持仓提示仍在。底部点「永续 · USDT」，核对 BTC 仍在并市价平仓。顶部下单目标仍为 MNQ。恢复「跟随图表」。
3. 切到 ETHUSDT.P，选卖出，核对未提交。确认卖出 0.02 ETH，5×，再市价平仓。两品种合计 4 笔成交，无挂单、空仓。只读账本重算和存储余额均为 49,999.915766700 USDT。
4. 重新打开页面，右侧面板组加号 → Trading，确认新面板跟随 ETH。关闭新增副本。在图表搜索 BTCUSDT，分别选择 Binance 现货和永续，中间切到 MNQ。现货不显示可提交表单，永续恢复币数与杠杆。复验后已将本批期货演示重置为 0/6，图表停在 BTCUSDT.P。
5. 归档隐藏 Binance 原始行情数值、报价轴、持仓及成交价格，保留合成 CME 数据、委托、方向、数量和账户结果。图 09 仅检查现货拦截，截图时行情仍在后台刷新。

## 截图

![01 同一日内交易工作区的 MNQ 下单](01-futures.png)

![02 切到 BTC，模拟开多](02-position.png)

![03 切回期货，保留另一账户的持仓提示](03-other.png)

![04 图表是 MNQ，底部独立查看 BTC 持仓](04-pinned.png)

![05 ETH 模拟开空](05-short.png)

![06 平仓后共四笔成交](06-flat.png)

![07 添加模块只出现一个 Trading 入口](07-menu.png)

![08 临时再添加一次 Trading，两份面板同步指向同一 ETH 合约](08-added.png)

![09 选中 Binance 现货时拦截](09-spot.png)

![10 从图表搜索选中 Binance 永续后恢复交易](10-chart.png)

## 回归与边界

[脱敏记录](tests.txt) 包含后端 482 项通过、3 条依赖弃用警告，前端 20 个文件 102 项通过，均无失败。契约检查、前端构建通过，Vite 提示较大打包块。

```powershell
python -B -m pytest -q -o addopts= tests/unit/market tests/unit/trading tests/platform/test_usdm.py tests/platform/test_trading.py tests/platform/test_tickstream_trading.py tests/platform/test_market_extension_sources.py tests/platform/test_quant_market.py tests/unit/test_quant_b2_strategy_engine.py tests/governance --tb=short
npm.cmd --prefix web test -- ../modules/trading/frontend ../modules/chart/frontend/chart/watch.test.ts ../modules/market/frontend ../modules/chart/frontend/chart/presetLayout.test.ts
python -B scripts/contracts/generate.py --check
npm.cmd --prefix web run build
```

旧布局类型通过组件回归验证，未重启有持仓的旧实例。最初测试目录漏放演示开关，补齐后重启专用验收实例再测。当前支持 CME 股指期货和 Binance BTC、ETH USDT 本位永续。CME 开市实连和在线跨资金费结算仍按各自计划补验。
