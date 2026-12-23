# Windows native build tools

Pinned sources and hashes are in `assets.lock.json`. `prepare.py` downloads and verifies MSVC and the Windows SDK, caching them in `.cache/` in this folder. The cache can be deleted at any time and is prepared again when needed; nothing depends on earlier output.

Run from the repository root:

```powershell
& .\.venv\Scripts\python.exe -B tools/native-build/prepare.py
```

Add `--check` to verify the cached tools without downloading them. For normal [Quant](../../modules/quant/README.md) development, use the shared Python 3.13 environment described in the [source setup instructions](../../docs/development.md#install-from-source).

The cache keeps the files shipped with each package. Those packages are used under their original licenses and are not relicensed as part of TraderA.
