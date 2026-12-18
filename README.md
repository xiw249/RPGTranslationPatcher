# RPGTranslationPatcher

把已有的 JSON 翻译字典应用到 RPG Maker 游戏。macOS 界面由 Java Swing 提供，翻译逻辑由 Python 在本机执行。无需联网、登录或配置 API 密钥。

**v0.5.2** · [翻译字典示例](examples/translation.example.json) · [更新记录](CHANGELOG.md) · [隐私说明](docs/PRIVACY.md) · [模块和扩展接口](docs/ARCHITECTURE.md) · [贡献指南](CONTRIBUTING.md) · [MIT 许可证](LICENSE)

## 快速开始

使用完整的 JDK 17 或更高版本和 Python 3.10 或更高版本。制作 App 时，JDK 还需要提供 `jpackage`。无需安装第三方 Python 包。

1. 将源码解压或克隆到有读写权限的独立目录。请把游戏和真实字典放在仓库外，先关闭游戏并保留原始备份。
2. 在项目根目录打开终端，运行 `bash start_mac.command`。启动时会在本地编译 Java 源码。
3. 拖入游戏文件夹，核对窗口显示的引擎与路径。也可以直接选择旧引擎的归档或散装数据目录。
4. 拖入对应的翻译 JSON。下表说明各引擎的写入方式。

| 引擎 | 可识别的输入 | 翻译结果 |
| --- | --- | --- |
| XP | `.rgssad` 或 `Data/*.rxdata` | 自动生成独立副本 |
| VX | `.rgss2a` 或 `Data/*.rvdata` | 自动生成独立副本 |
| VX Ace | `.rgss3a` 或 `Data/*.rvdata2` | 自动生成独立副本 |
| MV / MZ | `data/*.json`，包括常见的 `www/data` 布局 | 确认后写回原目录，创建或保留 `data.before-safe-v3` |

### XP、VX 和 VX Ace

拖入字典后会自动检查和写入。请给完整副本预留空间。匹配为零或任务失败时会弹窗。部分文件或条目被跳过时，可点击「查看日志」了解原因。

- 如果归档或 Data 旁有对应的启动文件，工具会在游戏目录旁生成带 ` [Patched]` 后缀的副本。重复运行会自动编号。点击「打开译版文件夹」，从新目录启动游戏，例如用现有的兼容环境启动副本里的 `Game.exe`。
- 若找不到启动文件，工具仅输出带 ` [Patch only]` 后缀的数据副本。将其放入另备的同版本游戏副本中进行测试。
- 原游戏目录保持不变。首次启动副本时，建议检查标题、菜单、第一段对话和角色名称。

### MV 和 MZ

选择字典后会弹出确认框。若想先检查匹配情况，可以先取消，再点「只读预演」。正式写入时，已有备份会保留，不会在每次执行前重新创建。多次修改前请另外保留所需版本。

## 字典格式

字典是 UTF-8 编码的 JSON 对象，键为原文，值为译文。请保留原有的控制码和占位符。将字典放在游戏的数据目录之外。

```json
{
  "Continue": "继续",
  "North Gate": "北门",
  "旅人": "旅行者",
  "\\C[2]Shop\\C[0]": "\\C[2]商店\\C[0]"
}
```

示例只用于说明格式。实际能否匹配取决于原文、引擎和游戏版本。

## 构建与测试

在源码根目录运行以下命令。

| 操作 | 命令 |
| --- | --- |
| 启动界面 | `bash start_mac.command` |
| 构建 macOS App | `bash build_mac.command` |
| 用模拟游戏运行自动测试 | `bash test_mac.command` |

生成的 App 位于 `dist/RPGTranslationPatcher.app`。如已有同名文件，请先移走或重命名。界面版本为 v0.5.2，macOS 打包版本为 1.0.7。App 包含 Java 运行环境，翻译仍需要本机 Python。打包脚本未配置 Developer ID 分发签名或 Apple 公证。

仓库只提供源码和示例。根目录保留启动、构建和测试三个入口。Java 界面、引擎适配器和 Python 核心的目录说明见[模块和扩展接口](docs/ARCHITECTURE.md)。当前窗口使用已有字典。自动提取和在线翻译仅有开发接口。

旧引擎也可从命令行单独预演。将以下两个路径替换为实际路径。

```bash
python3 -I -X utf8 src/python/rgss/rgss_patch.py "/path/to/Game.rgss2a" "/path/to/translation.json" --dry-run
```

将 `--dry-run` 改成 `--apply` 会检查并创建独立副本。

## 适用范围

- 旧引擎支持标准 RGSSAD v1、v3 和可识别的 Ruby Marshal 4.8 数据。归档和散装数据同时出现时优先选择归档。单个数据库超过 64 MiB 或无法解析时可能跳过。
- 工具处理常见对话、选项、名称和系统文本。自定义插件、图片文字、特殊封装和部分非 UTF-8 文本可能无法处理。请检查跳过项和游戏内实际显示。
- 界面跟随系统语言，支持简体中文、繁体中文、日文与英文。底层日志主要为中文。游戏字体和运行环境需另行配置。
- 仅处理有权修改的数据。项目的 [MIT 许可证](LICENSE) 适用于工具代码，不授予第三方游戏、素材或翻译字典的分发权。
