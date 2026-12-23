# TraderA

TraderA 是一款在 Windows 上執行的行情分析與量化研究工具。你可以查看行情、設定圖表警示，並用歷史資料回測 Python 策略。

## 從原始碼啟動

Windows x64 · Git · [uv](https://docs.astral.sh/uv/getting-started/installation/) · [Node.js 24 LTS](https://nodejs.org/) · [WebView2](https://developer.microsoft.com/microsoft-edge/webview2/)

```powershell
git clone https://github.com/cyansky-w/TraderA.git
cd TraderA
uv sync --python 3.13 --managed-python --locked
npm.cmd --prefix web ci
& .\.venv\Scripts\python.exe -B -m host.desktop
```

[使用指南（簡體中文）](../user-guide.zh-CN.md) · [專案來源與授權](../../README.md#项目来源与许可)
