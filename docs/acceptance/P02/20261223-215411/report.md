# P02 首次检查未通过

2026-12-23 21:54 UTC+8，Windows，提交 [6389475](commit.txt)。标准命令使用系统临时目录，pytest 的 tmp_path 落在 TEMP 内，与 Notebook 的私有暂存目录断言冲突。[101 项通过，1 项失败](pytest.txt)。本阶段在自动检查处停止，未拍图。保留[对账数据](reconciliation.json)。

[下一批复验](../20261223-215800/report.md)指定仓库 output 下独立的 --basetemp。没有修改断言。
