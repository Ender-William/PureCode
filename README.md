<div align="center">
  <img src="pure-code/icons/icon.png" alt="PureCode Logo" width="128" height="128">
  <h1>PureCode</h1>
  <p><strong>筛选源码 · 对照注释清理结果 · 编排 Word 与 PDF</strong></p>
  <p>
    <img src="https://img.shields.io/badge/version-release.1.0.1-blue" alt="version">
    <img src="https://img.shields.io/badge/license-AGPL--3.0-green" alt="license">
    <img src="https://img.shields.io/badge/platform-InstructionX-orange" alt="platform">
  </p>
  <p>中文 | <a href="README_EN.md">English</a></p>
</div>

## 简介

**PureCode** 是 [InstructionX](https://github.com/KKPIP-Tech/InstructionX) 的第三方插件。选中项目后，你可以按扩展名筛选源码，调整顺序，按语言规则去除注释，对照检查后生成 Word 文档，使用本机 Word 预览分页并按需另存 PDF。常见用途是整理软件著作权登记的源程序材料。

当前代码已在 **InstructionX Alpha 1.1.4** 和随框架提供的 **UIKit alpha-v1.0.4** 上验证。安装器读取 `IXPlugin.json` 中的精确兼容声明 `alpha.1.1.4`，其他框架版本需另行验证。

> 文档格式和去注释方式是本工具的处理选项。提交前请核对实际内容、分页和所需材料。[国家版权局《计算机软件著作权登记办法》](https://www.ncac.gov.cn/xxfb/flfg/bmgz/202410/t20241015_869486.html)

## 安装

仓库根目录包含 `IXRepo.json`，索引指向 `pure-code/`。通过 InstructionX 的插件管理界面选择从 GitHub 安装，填写项目仓库地址。

```text
https://github.com/Ender-William/PureCode.git
```

安装时核对版本和依赖。插件在 `IXPlugin.json` 中声明 `python-docx>=1.1.0`、`pywin32>=311` 和 `pypdf>=6.0,<8`。本地开发目录为 `custom_plugin/pure-code/`。GitHub 安装取得的功能取决于所选远端版本。

- **完整 DOCX** 可直接生成，无需安装 Microsoft Word。
- **真实分页和另存 PDF** 需要 Windows 上可正常启动和激活的桌面版 Microsoft Word。没有 Word 时仍可在版式面板估算行数和页数。

## 从项目到文档

![PureCode 工作区，包括项目文件、导出清单和逐文件操作](pure-code/docs/images/main_window.png)

1. **打开项目**。首次载入默认选中有语言规则的类型，没有任何命中时列出并选中全部类型。可改选扩展名并添加排除规则。取消或扫描失败会保留已打开的项目。
2. **核对选择**。在左侧搜索、勾选文件或文件夹。搜索时全选与清除仅作用于可见文件。漏斗按钮可重新筛选。点 **排序** 后用 Ctrl 或 Shift 多选，可拖动、移到首尾、上下移动或恢复默认。默认按目录逐层先列文件再进入子目录，各自忽略大小写排序。
3. **检查文件**。右侧统计实际纳入、源码行、提示和跳过数量。**仅看提示** 列出需要复核的文件，**空文件** 单独列出原本就没有内容的文件。选中一行可定位、调整编码或更改处理方式。双击有内容的可读文件打开 **对照预览**。
4. **Word 版式**。选择标准或紧凑模板，设置标题、可点击的文件目录、页眉页脚、页码、字体和页边距。估算区列出长行示例，实际分页通过 **预览分页** 核对。
5. **导出 Word**。未检查时会先运行检查。遇到提示项会暂停，请核对清单后再次执行。选择项目外的 `.docx` 路径，完成后可打开文档或所在目录。点击 **日志** 查看详细记录，再点 **返回清单** 回到原筛选。

[起始页](pure-code/docs/images/welcome.png) · [深色英文工作区](pure-code/docs/images/workspace_dark.png) · [类型筛选](pure-code/docs/images/file_type_dialog.png) · [文件排序](pure-code/docs/images/sort_dialog.png) · [项目方案](pure-code/docs/images/project_plans.png)

### 查找空文件

打开项目时，文件树会在零字节文件旁标注 **空文件 (0 B)**。点击 **检查文件** 后，选择 [空文件筛选](pure-code/docs/images/empty_files.png) 可集中查看零字节、仅含编码标记 (BOM) 或仅含空白的文件。括号中的总数按本次检查计算，输入路径搜索只会缩小可见范围。选中一行，点击放大镜即可在左侧定位。

这些文件保留原来的勾选状态，导出时自动跳过，不写文件标题。给占位文件补上源码后，点击 **重新检查** 可更新标记。如果移除注释后文件才变空，可在 **仅看提示** 中找到“处理后无正文”的条目，按需选择 **保留原文**。

### 筛选、保护和恢复

- 扫描默认略过 `.git`、`node_modules`、`.venv`、`build`、`dist` 等目录以及子目录中的符号链接和连接点。自定义排除模式每行一条，忽略大小写。`vendor/` 排除任意层同名目录，`*.min.js` 匹配任意层文件名，`src/**/test_*.py` 从项目根目录开始，`**` 可匹配零到多个目录。最多 96 条，每条 240 字符。不支持 `!` 反选、盘符或上级路径。
- **勾选数与纳入数可能不同**。`.env`、密钥和常见配置路径默认跳过。依赖目录、未知语言会提示。识别依据包括文件名和目录名，无法发现任意源代码里写入的凭据，请核对内容。界面默认保留可读的未知类型并移除空行。
- 优先识别 UTF-8、UTF-16、UTF-32 的 BOM。无 BOM 时依次尝试 UTF-8、GB18030，也可手动指定。二进制特征、常见文档签名、无效 XML 字符、无法读取或解码、超过单文件 8 MiB 或整批 64 MiB 读取预算、缺少有效正文都会标出原因。手动纳入仍需满足可读且有正文。
- **项目方案** 按目录保存上次选择和最多 12 个命名方案，包括顺序、筛选、编码、清理设置、版式与上次 DOCX 路径。重新打开时按路径、大小、修改时间列出增删改。新增文件默认不选，变动文件重新判断取舍，潜在私密配置的放行决定不保存。可删除方案或忘记项目。忘记后本次会话暂停该项目的自动保存，主动保存新方案可恢复。
- 框架按插件 UUID 在私有区保存配置和文件元信息，不保存源码正文。更换 UUID 或清除私有数据会影响恢复。没有数据服务或 UUID 时，仅在当前实例保留更改。

### 对照与语言规则

![并排显示 Python 原文和清理结果](pure-code/docs/images/comparison.png)

对照窗口支持并排、内联及逐处跳转。过大的内容改用分段阅读。**此文件保留原文** 只作用于当前文件，**全部文件移除空行** 作用于整个项目。应用后自动复查。标准 Python 使用语法树和词法分析区分文档字符串与字符串值。其他规则主要依据词法，遇到检测出的不完整语法会保留原文待确认。复杂嵌套、非标准语法、未知类型的空行等仍需人工复核。

内置 25 种规则。Python、C、C++、C#、Java、JavaScript、TypeScript、Go、Rust、Kotlin、Swift、Dart、Scala、SQL、Lua、Shell、PowerShell、PHP、Ruby、CSS、SCSS、JSONC、HTML、XML、Vue。

打开 [语言规则](pure-code/docs/images/language_dialog.png)，按 Ctrl+F 输入语言或扩展名。回车选择首项，Esc 清空检索。**试跑规则** 使用未保存的表单，[输入与结果](pure-code/docs/images/rule_trial.png) 不会写入项目。**保存规则** 立即生效，有未保存修改时点击底部确定也会尝试保存。取消不会撤销已保存内容。自定义规则可重命名或另存，内置规则可覆盖或恢复。

同名覆盖存入 `language_rule_overrides`。原有九种内置语言优先，其后为已保存的用户规则、其余新增内置规则。编辑器显示实际生效的扩展名归属，对新增冲突给出提示。每批处理只读取一份规则快照。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `name` | string | 语言名称，保存时去除两端空白 |
| `extensions` | string[] | 必填，规范化为带点的小写扩展名 |
| `line_comments` | string[] | 单行注释符，如 `//` 或 `#` |
| `block_comments` | [string, string][] | 块注释起止对，如 `["/*", "*/"]`。两类注释至少配置一类 |
| `string_delimiters` | string[] | 字符串界定符，用于保护常规字符串 |
| `docstrings` | string[] | 文档字符串界定符。标准 Python 规则只移除匹配的独立文档语句 |
| `escape_char` | string | 转义符，默认反斜杠 |
| `nested_block` | bool | 支持嵌套块注释，默认关闭 |

## 版式、分页和输出保护

- [Word 版式](pure-code/docs/images/document_layout.png) 默认 A4、四边 2.54 cm、Consolas 10 pt、单倍行距，带项目标题和相对路径标题。页眉页脚可用 `{name}`、`{version}` 和 `{project}`。估算会考虑宽字符和换行，实际结果受字体、Word 环境等影响。
- [分页预览](pure-code/docs/images/page_preview.png) 在独立的本机 Word 实例中排版本次生成的临时文档。可跳页、适应宽度或查看整页。另存 PDF 默认全部页，切到 **首尾页** 可分别选前后页数，初值各 30 页或文档总页数中的较小值。按原序去重，保留原页码。部分页 PDF 会移除批注和跳转链接。可编辑 DOCX 始终导出完整的已纳入内容。
- 清单或源文件发生可检测变化时，重新检查再导出。没有正文时不会生成空文档。输出不得与参与处理的输入重合，包括硬链接和路径别名。更新项目内的旧文档前先从左侧取消勾选它。已有目标只允许替换对应格式的普通文件。
- 写入使用同目录暂存文件。同步到磁盘、回读校验和复核目标后才替换。文件被占用时先关闭占用程序，再重试。后台任务支持协作取消，Word 正在执行的调用可能需要等它返回。不要让多个程序同时写入同一目标。

## 对外 API

框架通过 `service_api` 注册两个方法。配置 MCP 桥后可通过宿主工具调用。每次请求独立扫描，不读取界面勾选、排序和项目方案。

```python
def list_supported_languages() -> list[dict]: ...

def export_code_document(
    project_dir: str,
    output_path: str,
    extensions: list[str] | None = None,
    remove_blank_lines: bool = False,
    *,
    preflight_only: bool = False,
    options: dict | None = None,
    revision: str = "",
) -> dict: ...
```

下面以已经取得的服务实例 `service` 为例。输出目录需存在。示例在没有任何提示时才自动导出，有提示时先列出相对路径和原因供核对。

```python
request = {
    "project_dir": r"D:\Projects\Aurora",
    "output_path": r"D:\Reports\Aurora.docx",
    "extensions": [".py", ".ts", ".vue"],
    "remove_blank_lines": True,
    "options": {
        "exclude_patterns": ["vendor/", "**/generated/", "*.min.js"],
        "file_order": ["src/main.py"],
        "document": {
            "software": "Aurora Studio",
            "version": "1.2.0",
            "header": "{name} {version}",
            "page_numbers": True,
        },
    },
}
check = service.export_code_document(**request, preflight_only=True)
print("空文件数", check["empty_files"])
if check["included"] and not check["flagged"]:
    result = service.export_code_document(**request, revision=check["revision"])
    print(result["output_path"])
else:
    for item in check["files"]:
        print(item["path"], item["included"], item["issues"], item["empty_kind"])
```

- `list_supported_languages()` 返回当前生效的规则副本。覆盖后的内置语言保留 `builtin` 标记。
- `extensions=None` 表示所有扫描到的类型，`py` 和 `.PY` 等价，`""` 表示无扩展名。API 默认保留空行和可读的未知类型。仅检查时可传 `output_path=""`，非空则同时检查输出冲突。
- `options` 可传 `exclude_patterns`、`include_files`、`file_order`、`keep_unmatched`、`file_actions`、`encodings` 和 `document`。`include_files` 选子集，`file_order` 指定优先顺序，余项按默认顺序追加。路径须在本次筛选范围内。`file_actions` 可将相对路径映射到 `auto`、`include`、`original` 或 `exclude`。
- 检查返回计数、`files`、`estimate` 与 `revision`，不含正文。正式导出时带上 `revision` 可阻止已检查的内容、顺序或规则发生变化后继续保存。修改版式不影响内容校验。
- `empty_files` 是空源文件数。每项的 `empty_kind` 取 `zero_bytes`、`bom_only`、`whitespace`、`after_cleanup` 或 `null`，只有前三种计入空文件。前三种和清理后才变空的文件都保留 `issues` 中的 `empty`。详见[空文件识别](pure-code/docs/req/2026-12-26/SPEC-empty-files-20261226.md)。
- 成功导出仍返回 `output_path`、`file_count`、`skipped`、`unmatched`。未匹配规则的文件可能被纳入。需要每个文件的实际处理结果时查看检查清单的 `included` 字段。
- 直接调用时，无效选项、无正文和清单变化会触发 `ValueError`，输出冲突触发其子类 `OutputConflictError`，规则存储失败触发 `RuleStorageError`，文件系统错误触发 `OSError`。框架 `call_plugin_method` 会将执行错误包装成 `RuntimeError`。详见[选项与返回值](pure-code/docs/req/2026-12-26/SPEC-workspace-20261226.md)。

## 开发与测试

`dev` 保存插件代码和文档，`test` 维护 pytest 用例。在插件的 `test` 分支，从框架仓库根目录运行。

```powershell
.venv\Scripts\python.exe -m pytest custom_plugin/test/ -q --tb=short -p no:cacheprovider -W error
```

`.plugin_info.json` 由宿主为当前安装生成。开发时保留本机文件，提交代码或制作分发包时排除该文件。

[本轮需求与设计](pure-code/docs/req/2026-12-26/) · [工作区验收记录](pure-code/docs/reviews/2026-12-26-workspace-verification.md) · [迁移与输出保护验证](pure-code/docs/reviews/2026-12-26-verification.md) · [初始审视](pure-code/docs/reviews/2026-12-26-product-review.md) · [初版设计](pure-code/docs/req/2026-09-07/)

## 许可证

本项目基于 [GNU AGPL v3](LICENSE) 开源。作者为 William_Kuang。
