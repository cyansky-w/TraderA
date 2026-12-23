# TraderA 阶段验收档案

[分阶段计划和必拍清单](../superpowers/plans/2026-12-23-tradera-workspaces.md) · [单次验收报告模板](report-template.md)

**开发者负责拍摄和归档每个阶段实现的功能。没有完整的真实程序截图，该阶段不能标为通过。** 本目录初始只含规则和模板，验收后逐次追加证据。

## 每次怎么交付

1. 在 `docs/acceptance/P01/` 下按本地时间建立独立批次，例如 `20261223-153000/`。复验另建目录，保留前次结果。其他阶段用各自编号。
2. 复制 `report-template.md` 为本批次的 `report.md`。按计划「必拍截图」逐项保存 PNG，使用清单中的英文文件名，报告中用相对路径内嵌图片。多一张补充证据可用 `extra-01-说明.png`。不要把最终图片留在 Git 忽略的 `output/`、临时目录或浏览器缓存。
3. 使用独立测试实例，在真实桌面或应用前端操作。首图保留完整窗口与模式，细节图可截取相关面板。等待图表和数据加载完成，检查图片非空、清晰、无错误遮挡。动作前后尽量保持同一视角、同一订单或同一会话。每个实现的功能至少有一张对应截图，清单是最低要求。
4. 截图前使用合成账户与脱敏设置。不得归档密钥、鉴权地址、个人信息或未经许可可识别的原始行情。需要遮盖的部分在报告中注明，保留功能结果。真实行情阶段使用连接状态、延迟、有效事件计数等证明来源。模拟场景标识必须可见。
5. 报告写明运行命令、实际观察值、通过与失败数量、异常及跳过项。把脱敏后的测试记录、对账结果和错误复现步骤放在同批次。测试输出不能替代 UI 截图，后台的时间隔离、顺序、权限与金额计算也不能仅凭肉眼通过。
6. 核对证据后，在计划对应行写入「通过」「未通过」或「待外部验证」并链接本批报告。向用户交付时附报告链接及代表截图。若阶段仍有缺项，附原因和复验条件。最终验收需要全部必测项通过。

## 归档完整性检查

在仓库根目录执行以下 PowerShell，先把阶段和批次改为实际值。它检查文件、PNG 可读性和报告引用，画面与结论仍需逐张人工复核。仓库已有 `scripts/acceptance` 探针可以检查真实应用，但运行时会重建自己的临时数据目录，不可将档案目录作为探针的 `--data-dir`。

```powershell
$stage = 'P01'
$batch = '20261223-153000'
$dir = Join-Path "docs/acceptance/$stage" $batch
$plan = Get-Content -Raw 'docs/superpowers/plans/2026-12-23-tradera-workspaces.md'
$section = ($plan -split '(?m)^### ') | Where-Object { $_.StartsWith("$stage　") }
if (@($section).Count -ne 1) { throw '找不到唯一的阶段清单' }
$images = [regex]::Matches($section, '[0-9]{2}-[a-z-]+\.png') | ForEach-Object { $_.Value }
if (-not $images) { throw '缺少必拍清单' }
$report = Get-Content -Raw -LiteralPath (Join-Path $dir 'report.md') -ErrorAction Stop
foreach ($file in $images) {
    $path = Join-Path $dir $file
    if ($report -notmatch ('(?m)^\s*!\[[^\]]+\]\(' + [regex]::Escape($file) + '\)')) { throw "报告缺少独立的截图引用 $file" }
    & .\.venv\Scripts\python.exe -B -c "from PIL import Image; import sys; im=Image.open(sys.argv[1]); im.load(); assert im.format=='PNG' and any(a!=b for a,b in im.convert('RGB').getextrema())" $path
    if ($LASTEXITCODE -ne 0) { throw "截图损坏、纯色或缺失 $file" }
}
Write-Output "$stage 的 $(@($images).Count) 张必拍截图已归档，请逐张复核画面。"
```
