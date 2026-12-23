# TraderA

TraderA es una herramienta de análisis de mercados para Windows. Permite consultar gráficos, configurar alertas de precios y probar estrategias de Python con datos históricos.

## Ejecutar desde el código fuente

Windows x64 · Git · [uv](https://docs.astral.sh/uv/getting-started/installation/) · [Node.js 24 LTS](https://nodejs.org/) · [WebView2](https://developer.microsoft.com/microsoft-edge/webview2/)

```powershell
git clone https://github.com/cyansky-w/TraderA.git
cd TraderA
uv sync --python 3.13 --managed-python --locked
npm.cmd --prefix web ci
& .\.venv\Scripts\python.exe -B -m host.desktop
```

[Guía de uso en inglés](../user-guide.md) · [Origen y licencia](../../README.md#项目来源与许可)
