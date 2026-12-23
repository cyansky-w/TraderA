# TraderA

TraderA 是一款在 Windows 上运行的行情分析和量化研究工具。你可以查看行情、设置图表警报，并用历史数据回测 Python 策略。

## 从源码启动

Windows x64 · Git · [uv](https://docs.astral.sh/uv/getting-started/installation/) · [Node.js 24 LTS](https://nodejs.org/) · [WebView2](https://developer.microsoft.com/microsoft-edge/webview2/)

```powershell
git clone https://github.com/cyansky-w/TraderA.git
cd TraderA
uv sync --python 3.13 --managed-python --locked
npm.cmd --prefix web ci
& .\.venv\Scripts\python.exe -B -m host.desktop
```

[使用指南](../user-guide.zh-CN.md) · [项目来源与许可](../../README.md#项目来源与许可)
