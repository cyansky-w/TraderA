# TraderA

TraderA는 Windows에서 실행하는 시장 분석 도구입니다. 차트에서 가격을 확인하고 알림을 설정하거나 과거 데이터로 Python 전략을 백테스트할 수 있습니다.

## 소스에서 실행하기

Windows x64 · Git · [uv](https://docs.astral.sh/uv/getting-started/installation/) · [Node.js 24 LTS](https://nodejs.org/) · [WebView2](https://developer.microsoft.com/microsoft-edge/webview2/)

```powershell
git clone https://github.com/cyansky-w/TraderA.git
cd TraderA
uv sync --python 3.13 --managed-python --locked
npm.cmd --prefix web ci
& .\.venv\Scripts\python.exe -B -m host.desktop
```

[사용 설명서(영어)](../user-guide.md) · [프로젝트 출처 및 라이선스](../../README.md#项目来源与许可)
