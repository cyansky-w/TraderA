# 参与 TraderA 开发

## 反馈问题

在 [Issues](https://github.com/cyansky-w/TraderA/issues) 中说明复现步骤、预期结果和实际结果，并附上 Windows 版本与 `git rev-parse --short HEAD` 的输出。行情或回测问题还需要注明品种、数据源、周期和日期范围。请先遮挡截图和日志中的密钥、账户信息及个人路径。

## 修改代码

按[开发指南](docs/development.md)配置环境。涉及多个模块时，先了解[模块边界](docs/architecture.md)。

- 跨模块调用使用对方的公开接口，并在模块清单中声明依赖。
- 修改操作、视图或事件时，更新 `talyx_sdk.declare` 声明，再运行 `scripts/contracts/generate.py` 生成契约和客户端。
- 编写独立扩展可直接参考[模块开发指南](docs/developer-guide.md)。安装方式见[第三方模块](docs/community-modules.md)。

## 验证与提交

为修复的问题补充回归测试。涉及金额、复权、单位换算或品种识别时，用具体输入和预期结果覆盖边界情况。按[检查清单](docs/development.md#checks)验证改动，界面变更也请在桌面端实际操作一次。

在拉取请求中说明改动目的、验证方式和未验证的部分。提交的贡献遵循仓库的 [Apache-2.0 许可证](LICENSE)。
