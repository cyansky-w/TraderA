# TraderA

TraderA は Windows 向けの市場分析ツールです。価格チャートの確認やアラートの設定、過去のデータを使った Python 戦略のバックテストができます。

## ソースから起動

Windows x64 · Git · [uv](https://docs.astral.sh/uv/getting-started/installation/) · [Node.js 24 LTS](https://nodejs.org/) · [WebView2](https://developer.microsoft.com/microsoft-edge/webview2/)

```powershell
git clone https://github.com/cyansky-w/TraderA.git
cd TraderA
uv sync --python 3.13 --managed-python --locked
npm.cmd --prefix web ci
& .\.venv\Scripts\python.exe -B -m host.desktop
```

[使い方（英語）](../user-guide.md) · [プロジェクトの出典とライセンス](../../README.md#项目来源与许可)
