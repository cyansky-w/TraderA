# TraderA

TraderA 是一款在 Windows 本地运行的行情分析和量化研究工具。你可以在同一个工作区里跟踪自选股、查看 K 线、设置价格提醒，也可以用 Python 编写指标并回测策略。

## 从源码启动

准备好 64 位 Windows、Git、[uv](https://docs.astral.sh/uv/getting-started/installation/)、[Node.js 24 LTS](https://nodejs.org/) 和 [WebView2](https://developer.microsoft.com/microsoft-edge/webview2/)。在 PowerShell 中运行以下命令。

```powershell
git clone https://github.com/cyansky-w/TraderA.git
cd TraderA
uv sync --python 3.13 --managed-python --locked
npm.cmd --prefix web ci
& .\.venv\Scripts\python.exe -B -m host.desktop
```

启动命令会同时打开后端、前端和桌面窗口。下次在仓库根目录运行最后一行即可。

## 第一次看盘

1. 在首页选择 **新建工作区**，通过 **添加模块** 打开 **行情** 和 **图表**。
2. 在图表顶部搜索品种，选择市场和周期。若没有行情，在 **设置 › 行情数据 › 数据源** 中检查数据源的连接和授权。
3. 在 **指标** 中添加均线，或通过 **警报** 设置价格提醒。按 `Ctrl+S` 保存布局。要让警报持续运行，请保持工作区打开。

想验证交易想法，可以在 **量化** 中选择历史区间、设置交易成本，再比较策略的收益和回撤。回测不会提交真实订单。需要 AI 辅助时，可在 **Agent** 中配置模型服务。

## 文档

- [使用指南](docs/user-guide.zh-CN.md) · [行情数据覆盖与限制](docs/limits.md)
- [开发环境与测试](docs/development.md) · [项目架构](docs/architecture.md) · [模块开发](docs/developer-guide.md)

## 项目来源与许可

TraderA 基于 [TalyxTerminal](https://github.com/TalyxTerminal/TalyxTerminal) 开发，采用 [Apache-2.0](LICENSE) 许可。版权及第三方声明见 [NOTICE](NOTICE)。
