# Binance USDT 本位永续模拟交易验收

**本地模拟通过，在线持仓跨结算待验证。** 本次交付 Trading 与 Market 扩展和复盘所需的交易接口。P04 Review 工作区尚未开发。P06 的 CME 开市验收单独进行。

| 项目 | 记录 |
| --- | --- |
| 批次 | crypto / 20261225-173713，2026-12-25 17:15–17:38，UTC+8，Codex 通过 Playwright 操作真实应用前端 |
| 版本 | `feature/crypto-simulation`，代码 `23b93be4c37671fa790877ca1673735256e54ede`，基于 `3c23b10`。截图来自该提交前的功能工作树，后补资金费接口的治理说明 |
| 环境 | Windows NT 10.0.26300，Python 3.13.5，Node 24.14.0，Playwright Chromium 151.0.7922.34，1660 × 1040 |
| 行情 | Binance USD-M 公开聚合成交与每秒标记价流，BTCUSDT.P、ETHUSDT.P，无交易密钥。实时行情无固定种子 |
| 模式 | `market=usdm`、`mode=live_sim`，初始 50,000 USDT。独立数据目录和账本，所有委托仅在本地撮合 |
| 入口 | http://127.0.0.1:15189/ → 加密货币交易。独立 Host 18039。已有验收机可在主目录运行 `.\output\crypto\review.ps1 start` |

## 复现

在功能工作树根目录使用已装好依赖的 Python 和 web 环境。下面是独立实例的启动参数，在两个 PowerShell 窗口分别运行。首次进入时从预设添加「加密货币交易」。本次共用 P06 的 Python 解释器，导入路径指向本工作树，不需要载入 Tick-Stream 配置。

```powershell
$env:PYTHONPATH="$PWD;$PWD\sdk"
$env:TALYX_DATA_DIR="$PWD\..\manual\data"
python -B -m scripts.dev_host --port 18039 --ui-url http://127.0.0.1:15189/ --data-dir $env:TALYX_DATA_DIR
```

```powershell
$env:TALYX_DEV_BACKEND="http://127.0.0.1:18039"
Set-Location web
node node_modules/vite/bin/vite.js --port 15189 --strictPort
```

## 功能实测

| 场景 | 操作与预期 | 实际观察 | 结论 |
| --- | --- | --- | --- |
| 持久化 | 重启后保持原有成交与预设 | 10 笔历史成交，空仓，三图及行情正常 | 通过 |
| BTC 做多 | 选择 10×，买入 0.002 BTC，核对方向与保证金再市价平仓 | 多仓 0.002，保证金约 10.02 USDT，平仓完成 | 通过 |
| ETH 做空 | 切换 ETH，选择 5×，卖出 0.020 ETH，再市价平仓 | 三图联动，空仓方向标为「空」，保证金约 6.38 USDT，平仓后累计 14 笔 | 通过 |
| BTC 限价 | 5× 买入 0.002 BTC，限价 44,000。改为 0.003、43,000 后撤销 | 活动委托排首位，冻结金额显示 17.64 → 25.86 → 0.00 USDT，成交笔数不变 | 通过 |
| 钱包 | 验证空仓、资金费、毛利、费用与可用资金 | 空仓、无挂单，毛利 −0.0128，手续费 0.4959，资金费 0，可用 49,999.4913 USDT | 通过 |
| 资金费 | 结算前无流水，跨结算仅记一笔，可恢复快照 | 界面期间未跨结算。两组历史输入及离线边界测试通过 | 在线跨结算待验证 |

## 截图

保留工作区、三图形态、品种、连接状态、模拟委托和账户数据。深灰遮盖区为图表报价、量值、价格轴、最新价、标记价、费率和持仓或成交价格。限价框的数字是手工输入的模拟委托价。图 01–09 为最后一轮，图 10 补充首轮反向交易。

![01 重启恢复原预设及 10 笔成交](01-restored.png)

![02 BTC 多仓 0.002，10 倍杠杆](02-btc.png)

![03 ETH 空仓方向，0.02 ETH，5 倍杠杆](03-eth.png)

![04 两合约开平后累计 14 笔，含手续费和毛利](04-log.png)

![05 限价委托等待成交并冻结保证金](05-pending.png)

![06 底部委托行改为 43000 和 0.003，冻结额随之更新](06-amend.png)

![07 撤单后活动委托和冻结金额归零](07-cancel.png)

![08 未持仓跨结算，资金费流水为空](08-funding.png)

![09 模拟账户权益及费用分解](09-wallet.png)

![10 首轮 BTC 空单及只减仓操作](10-short.png)

## 自动验证与对账

在工作树根目录使用上述 Python 环境。后端 [脱敏测试输出](tests.txt) 记录 480 通过，0 失败，0 跳过，3 条依赖弃用警告。前端 19 个文件共 96 通过，0 失败，0 跳过。契约生成一致性检查与生产构建通过，Vite 提示较大的打包块。

```powershell
python -B -m pytest -q -o addopts= tests/unit/market tests/unit/trading tests/platform/test_usdm.py tests/platform/test_trading.py tests/platform/test_tickstream_trading.py tests/platform/test_market_extension_sources.py tests/platform/test_quant_market.py tests/unit/test_quant_b2_strategy_engine.py tests/governance --tb=short
python -B scripts/contracts/generate.py --check
npm.cmd --prefix web test -- ../modules/trading/frontend ../modules/chart/frontend/chart/watch.test.ts ../modules/market/frontend ../modules/chart/frontend/chart/presetLayout.test.ts
npm.cmd --prefix web run build
```

- 对独立 SQLite 账本打开只读事务，`replay_verify("crypto_live_sim")` 和存储余额均为 49999.491310400 USDT。成交 14 笔，BTC 与 ETH 净持仓、未完成委托量、资金费均为零。已用、冻结和维持保证金均为零。
- [永续测试](../../../../tests/unit/trading/test_perpetual.py) 覆盖正费率时多付空收、同一期去重、结算时没有新成交、挂单冻结、价格跳变后重验保证金、标记价不能撮合普通订单、简化强平、平仓后资金费保留、快照恢复与分支。固定场景用 0.01 BTC、标记价 50,000 和费率 0.01%，多方付 0.05 USDT，空方收 0.05 USDT。
- 额外从公开 `fapi/v1/aggTrades` 各取 100 条聚合成交，在内存中模拟 BTC 多仓和 ETH 空仓。结算时点为 1798185600001 毫秒。将 `fapi/v1/fundingRate` 已公布的标记价与费率固定为测试输入，核对结算前为零、边界单次收付、下一时刻不重复、账本重算和快照恢复。两组均通过。此方法只验金额和时序逻辑，不能用来评价历史策略收益。未归档原始行情。
- 复验中修正了活动委托排序、重复结算防护和成交保证金复核。新增资金费接口后曾有 1 项私有接口治理检查失败，补齐说明后已重跑全部上述后端测试。

## 规则边界与复验条件

- 采用单向净持仓、USDT 全仓、1–20 倍杠杆。两合约数量步长均为 0.001，BTC 与 ETH 的最低开仓金额分别为 50、20 USDT。市价按下一笔聚合成交加一跳滑点，模拟费率 0.05%。限价按对手方成交穿价撮合，模拟费率 0.02%。按 0.5% 维持保证金模拟强平。参数固定，不覆盖交易所全部风险档位、排队和费率等级。
- 资金费按结算前最近的标记价格与公开费率估算。关闭所有永续面板会暂停模拟，离线多期不保证补算。在线复验需保持行情与面板连接，在下次结算前建立模拟持仓，跨时点核对新增一笔收支，平仓并重启后再次核对。另建批次截图，保留本次空流水证据。
- 后续 [P04 复盘要求](../../../superpowers/plans/2026-12-23-tradera-workspaces.md) 规定历史可见时点、数据缺口只看盘、会话隔离和资金费报告。
