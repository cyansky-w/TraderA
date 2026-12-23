# TraderA

TraderA — приложение для анализа рынков в Windows. В нём можно просматривать графики, настраивать ценовые оповещения и проверять стратегии на Python по историческим данным.

## Запуск из исходного кода

Windows x64 · Git · [uv](https://docs.astral.sh/uv/getting-started/installation/) · [Node.js 24 LTS](https://nodejs.org/) · [WebView2](https://developer.microsoft.com/microsoft-edge/webview2/)

```powershell
git clone https://github.com/cyansky-w/TraderA.git
cd TraderA
uv sync --python 3.13 --managed-python --locked
npm.cmd --prefix web ci
& .\.venv\Scripts\python.exe -B -m host.desktop
```

[Руководство на английском](../user-guide.md) · [Происхождение проекта и лицензия](../../README.md#项目来源与许可)
