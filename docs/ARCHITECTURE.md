# 目录与扩展接口

## 改某个功能时，从哪里开始

Java 源码的包根为 [com.rpgtranslationpatcher](../src/java/com/rpgtranslationpatcher/)。程序入口为 [ui/Main.java](../src/java/com/rpgtranslationpatcher/ui/Main.java)。

| 需求 | 位置 | 责任 |
| --- | --- | --- |
| 调整拖拽、按钮和提示 | [ui](../src/java/com/rpgtranslationpatcher/ui/) | Swing 事件和后台任务 |
| 增加界面语言 | [i18n](../src/java/com/rpgtranslationpatcher/i18n/) | 根据系统语言选择文案 |
| 区分自动生成副本与确认写回 | [app/PatchService.java](../src/java/com/rpgtranslationpatcher/app/PatchService.java) | 复核目标引擎和字典，调用已选择的适配器 |
| 查找游戏或接入新引擎 | [engine](../src/java/com/rpgtranslationpatcher/engine/) | 路径识别、引擎注册、写入方式和结果 |
| 调整 Python 解释器 | [runtime/PythonRunner.java](../src/java/com/rpgtranslationpatcher/runtime/PythonRunner.java) | 发现解释器、运行子进程、读取输出 |
| 调整 MV/MZ 文本匹配 | [mv_mz](../src/python/mv_mz/) | JSON 数据、控制码、备份和写回 |
| 调整 XP/VX/VX Ace | [rgss](../src/python/rgss/) | 归档解析、数据编辑、独立副本和复核 |
| 准备新字典 | [translation](../src/python/translation/) | 文本提取与翻译服务接口、去重和导出 |
| 修改打包输入 | [scripts/common.sh](../scripts/common.sh) | 编译、生成 JAR、收集 Python 源码与许可证 |

## 如何增加引擎

1. 在 `engine` 包实现 [EngineAdapter](../src/java/com/rpgtranslationpatcher/engine/EngineAdapter.java)。`identify` 只读检查目标，未知格式返回空字符串。归档类可以实现 `isArchive`，并用 `preferArchive` 声明与散装数据并存时的优先级。
2. 选择写入方式。`AUTO_COPY` 只能创建经过复核的独立副本，成功时返回输出目录。`CONFIRM_IN_PLACE` 用于需要确认的原目录写入。为新引擎添加适合其数据格式的确认文案和备份逻辑。
3. 实现 `patch`，预演时保留原文件。返回 [PatchResult](../src/java/com/rpgtranslationpatcher/engine/PatchResult.java)。新 Python 核心放进 `src/python` 下的独立目录，由适配器相对于 `pythonRoot` 定位。
4. 在 [EngineRegistry](../src/java/com/rpgtranslationpatcher/engine/EngineRegistry.java) 注册。匹配按注册顺序进行。应用不会扫描或加载游戏目录里的第三方插件。
5. 在 `tests/` 中添加识别、预演、写入、失败和原文件保护测试。运行根目录的 `test_mac.command`。

当前 MV/MZ 适配器会在游戏 `data` 的上级目录使用与内置脚本相同的文件，或创建同目录临时脚本。RGSS 适配器在一次调用中检查并生成副本。两条路径在执行前都会复核游戏类型。

## 如何接入文本提取和翻译服务

[translation/pipeline.py](../src/python/translation/pipeline.py) 提供两个 Python 接口。它们尚未接到桌面按钮，当前版本没有真实的文本提取器或在线翻译服务。

| 接口 | 输入 | 输出 |
| --- | --- | --- |
| `TextExtractor.extract` | 本地游戏路径 | 依次返回需要翻译的原文 |
| `TranslationProvider.translate` | 去重的原文元组、源语言和目标语言 | 原文到译文的映射 |

`build_dictionary` 保留原文顺序和前后空白，过滤空行与重复原文，并核对返回的键和译文类型。`save_dictionary` 只新建 UTF-8 JSON 文件，不覆盖已有文件。具体服务还应校验控制码、分行和占位符。当前字典格式中，同一原文只能对应一个译文。

可参考 [本地替身测试](../tests/python/test_translation.py) 替换提取器或翻译器。未来接入网络服务时，应先让用户明确选择服务并确认发送哪些文本。密钥应由用户在本机提供，避免写入源码、请求日志或示例配置。

## 授权与构建

[LicenseManager](../src/java/com/rpgtranslationpatcher/app/LicenseManager.java) 是现有功能检查的占位实现，默认允许所有操作，没有登录或付费验证。项目代码的许可由根目录的 [LICENSE](../LICENSE) 说明。

`start_mac.command` 直接编译源码并传入 `src/python`。`build_mac.command` 将 JAR 与 `python/` 放在同一目录，再使用 `jpackage` 构建 App。测试源码不会进入正式 JAR。压缩发行包前，请检查是否带入本地脚本、凭据或游戏数据。
