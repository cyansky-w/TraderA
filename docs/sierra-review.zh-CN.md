# 用 Sierra Chart 准备 TraderA 复盘数据

Sierra Chart 负责用已授权的账户获取成交。项目按本地 SCID 文件检查覆盖，抽样后才读取该时段的逐笔，聚合成 Market 使用的列。工具不会登录、修改 Sierra Chart 设置或把真实行情写入演示数据源。仅供本机授权用途。

## 第一次下载

1. 在 Sierra Chart 里确认服务为 `SC Data`，存储单位为 `1 Tick`。点击 `Apply All`，再点 `OK`。默认清单的日期范围用 3650 天已足够。天数仅为上限，旧文件不会因改设置自动补齐。
2. 在项目根目录运行下方命令，或在本机双击 `scripts\watch_sierra_review.cmd`。默认读取 `D:\SierraChart2994\Data`，其他安装目录可设置环境变量 `SIERRA_DATA`。

   ```powershell
   .\.venv\Scripts\python.exe -m scripts.sierra_review --data 'D:\SierraChart2994\Data' --seed 42
   ```

3. 打开 `Global Settings → Intraday File Update List → Import`，先选 `output\sierra-review\pilot.txt`，点击 `OK`，确认 `File → Connect to Data Feed` 已连接。两份文件都应增长。查看 `Window → Message Log` 排查权限、代码和下载错误。试用白名单不含 NQ 和 MNQ。
4. 等下载完成，重跑命令或保持双击启动的窗口打开。监视模式每 30 秒检查一次，文件不再变化后再扫描。显示的 `common windows` 是候选场次。若为 0，先看 `output\sierra-review\coverage.json` 的文件状态、首尾时间，排除空文件、缺月份、错误存储粒度和过期合约数据不足。检查后再按需导入完整清单 `symbols.txt`。已有的试下载代码不用重复添加。

## 调整范围

复制 `examples/sierra-review.toml`，用 `--config 路径` 和 `--out 输出目录` 分开运行多组配置。默认 NQ 与 MNQ 对应同一季度。标普建议另建一组 `["ES", "MES"]`。同一组的全部品种必须共同覆盖。只填 `["MES"]` 可以单独测试。合约区间为含首尾的 CME 交易日，使用到期周周一切换的研究约定，可手动改为核对过的实际换月日。不复权，不跨月合并价格。

默认按纽约时间 09:30 起连续 240 分钟筛选。19:00 属于前一自然日。使用项目 CME 日历，拒绝超出核验区间的配置，跳过窗口超出交易时段的日期。文件中的最后一个成交分钟不参与抽样。每分钟至少一笔是保守筛选，可能排除确实没有成交的分钟，也不能证明分钟内没有丢笔。

## 输出和边界

- `coverage.json` 每次扫描重写，含文件状态、全部合格时段和一个抽样结果。相同候选集和种子可重复抽取，结果包含真实日期，勿直接用于盲测界面。未传种子时随机选择。
- `scripts.sierra_review.load_selected(data, report)` 返回按品种分组的实际合约 ID、Market 逐笔列和完整的 1m、5m、30m K 线。UTC 纳秒区间左闭右开。方向为买 +1、卖 −1、未知 0。未知方向只计入总量。逐笔 ID 依赖文件记录位置，重下文件须重建索引。
- 当前仅提供离线数据准备与检查。尚未注册为应用内行情源，也未实现 Review 会话、历史预热或时钟控制。接入时须保存具体抽样结果、校验文件版本，并按复盘时钟逐步揭示数据。

[Sierra Chart 批量更新说明](https://www.sierrachart.com/index.php?page=doc/GlobalSettingsMenu.html#IntradayFileUpdateList) · [历史数据权限](https://www.sierrachart.com/index.php?page=doc/SierraChartHistoricalData.php)
