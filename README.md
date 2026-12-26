<div align="center">
  <img src="pure-code/icons/icon.png" alt="PureCode Logo" width="128" height="128">
  <h1>PureCode</h1>
  <p><strong>去除注释 · 编排顺序 · 一键导出软著代码文档</strong></p>
  <p>
    <img src="https://img.shields.io/badge/version-release.1.0.0-blue" alt="version">
    <img src="https://img.shields.io/badge/license-AGPL--3.0-green" alt="license">
    <img src="https://img.shields.io/badge/platform-InstructionX-orange" alt="platform">
  </p>
  <p>中文 | <a href="README_EN.md">English</a></p>
</div>

## 简介

**PureCode** 是 [InstructionX](https://github.com/KKPIP-Tech/InstructionX) 的第三方插件。选中项目后，你可以按扩展名筛选源码，调整顺序，按语言规则去除注释，最后生成一份供核对的 Word 文档。常见用途是整理软件著作权登记的源程序材料。

当前代码已在 **InstructionX Alpha 1.1.4** 和随框架提供的 **UIKit alpha-v1.0.4** 上验证。安装器读取 `IXPlugin.json` 中的精确兼容声明 `alpha.1.1.4`，其他框架版本需另行验证。

> 文档格式和去注释方式是本工具的处理选项。提交前请核对实际内容、分页和所需材料。[国家版权局《计算机软件著作权登记办法》](https://www.ncac.gov.cn/xxfb/flfg/bmgz/202410/t20241015_869486.html)

## 安装

仓库根目录包含 `IXRepo.json`，索引指向 `pure-code/`。通过 InstructionX 的插件管理界面选择从 GitHub 安装，填写项目仓库地址。

```text
https://github.com/Ender-William/PureCode.git
```

确认插件名、版本和依赖后安装。框架会检查 `python-docx>=1.1.0`。本地开发时，插件目录位于 `custom_plugin/pure-code/`，实际可用功能以安装的代码为准。

## 使用方法

![主界面](pure-code/docs/images/main_window.png)

1. 点击 **选择项目目录**。插件递归扫描，跳过 `.git`、`node_modules`、`.venv`、`build`、`dist` 等目录。若后台繁忙未能启动，稍后可直接重试。重新选目录时取消粗选、目录为空或扫描失败，原项目的勾选与排序会保留。
2. 在文件类型对话框勾选需要的扩展名，再在文件树中逐目录或逐文件选择。**初始为全选**，建议先清空，再勾选源码类型。留意无扩展名配置、二进制文件、第三方代码和以前导出的文档。
3. 点击 **调整文件顺序**。可拖拽、上移、下移或恢复默认。默认每层先列文件、再进入子目录，两者各自按不区分大小写的名称排序。手动顺序保留在当前界面，确认载入新项目后重置。
4. 确认右侧开关。界面默认保留没有匹配规则的文件，并移除空行。若文本中有多行字符串或空行有意义，请关闭 **移除空行**。不需要未知文件时关闭 **无匹配语言规则的文件原样保留**。
5. 点击 **开始导出**，建议选项目目录之外的 `.docx` 路径。默认文件名是 `{项目名称}_code.docx`。处理日志显示逐文件处理和写文档两个阶段。收到完成提示后，请检查跳过清单并打开文档复核。

### 文件类型粗选

![文件类型对话框](pure-code/docs/images/file_type_dialog.png)

### 文件顺序编排

![文件顺序对话框](pure-code/docs/images/sort_dialog.png)

### 语言设置

内置 Python、C、C++、C#、Java、JavaScript、TypeScript、Go 和 Rust 共 9 种规则。界面支持中文和英文，可跟随框架或设置插件语言覆盖。

![语言设置对话框](pure-code/docs/images/language_dialog.png)

选择内置语言并点击 **保存** 可覆盖它，之后可恢复内置默认。添加语言时请使用不同名称，多个记号用空格分隔。修改后请点击表单的 **保存**。弹窗底部的确定和取消只关闭窗口，已保存的变更即时生效。

同名规则按用户设置覆盖。多种语言声明相同扩展名时，先出现的规则生效。框架按插件 UUID 在私有区 `language_rule_overrides` 保存用户规则。界面和 API 每次操作读取最新已保存配置，一次导出只使用一份规则快照。未注入数据服务或插件 UUID 时只在当前实例保留修改。卸载时清除数据或更换插件 UUID 可能使原规则不可用。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `name` | string | 语言名称，保存时去除两端空白 |
| `extensions` | string[] | 必填，规范化为带点的小写扩展名 |
| `line_comments` | string[] | 单行注释符，如 `//` 或 `#` |
| `block_comments` | [string, string][] | 块注释起止对，如 `["/*", "*/"]`。两类注释至少配置一类 |
| `string_delimiters` | string[] | 字符串界定符，用于保护常规字符串 |
| `docstrings` | string[] | 位于行首或缩进后的文档字符串界定符 |
| `escape_char` | string | 转义符，默认反斜杠 |
| `nested_block` | bool | 支持嵌套块注释，默认关闭 |

## 输出与保护

- 生成 A4 文档，项目名称作为主标题，每个文件的相对路径作为小标题，代码使用 Consolas。导出完整选择结果，不按特定模板自动截取页数。
- 处理在内存中进行。输出与任一输入为同一文件时拒绝导出，包括文件别名。若要更新项目内上次生成的文档，请先取消勾选它。已有目标必须是普通 `.docx` 文件。
- 新文档先暂存到目标目录，刷新并检查 Word 包后再替换。目标在处理中发生可检测的变动、没有正文可覆盖、写入或替换失败时，插件不会用失败结果替换旧文档。若 Word 正打开目标文档，请关闭后重试。请避免多个程序同时写同一目标。
- 首次导出没有匹配文件时仍可能生成只有项目标题的文档。文件数包含空文件和处理后没有正文的文件。请核对结果，避免只看成功提示。

## 已知边界

- 去注释使用词法规则。行首三引号可能是 Python 的多行参数。C/C++ 紧邻记号之间的块注释、JavaScript 正则、部分语言的原始字符串也可能被误判。移除空行会处理整个文件，包括多行字符串内部。
- 解码依次尝试 UTF-8 和 GB18030。读取或解码失败会记入跳过清单，能解码但含 XML 不允许字符的文件可能使整批导出失败。优先选择已知的文本源码类型。
- 文件类型、空行与页数均需按实际项目核对。更多复现实例和建议见[功能审视报告](pure-code/docs/reviews/2026-12-26-product-review.md)。

## 对外 API

框架通过 `service_api` 注册两个方法。启用并配置 MCP 桥接后，可通过框架提供的工具调用。自动化入口自行扫描目录，采用默认顺序，与当前界面勾选和排序无关。

```python
def list_supported_languages() -> list[dict]: ...

def export_code_document(
    project_dir: str,
    output_path: str,
    extensions: list[str] | None = None,
    remove_blank_lines: bool = False,
) -> dict: ...
```

- `list_supported_languages` 返回生效规则副本，含 `builtin` 标记。已覆盖的内置语言仍标为内置。
- `extensions` 请传小写带点的扩展名，例如 `[".py", ".pyi"]`。传 `None` 时扫描到的全部文件均参与处理，未匹配语言规则的文件也会保留。API 默认保留空行。
- 成功结果包含 `output_path`、`file_count`、`skipped` 和 `unmatched`。后两项是相对路径清单。未匹配规则的文件不一定被跳过。
- 直接调用服务时，输出冲突会抛出 `OutputConflictError`（`ValueError` 子类），规则存储失败抛出 `RuleStorageError`，文件系统错误抛出 `OSError`。通过框架 `call_plugin_method` 调用时，执行错误会被包装为 `RuntimeError`。

## 开发与测试

`dev` 保存插件代码和文档，`test` 维护 pytest 用例。在插件的 `test` 分支，从框架仓库根目录运行。

```powershell
.venv\Scripts\python.exe -m pytest custom_plugin/test/ -q --tb=short -p no:cacheprovider -W error
```

参阅[初版需求与设计](pure-code/docs/req/2026-09-07/)、[Alpha 1.1.4 迁移与输出保护](pure-code/docs/req/2026-12-26/)、[验收记录](pure-code/docs/reviews/2026-12-26-verification.md)及[功能审视报告](pure-code/docs/reviews/2026-12-26-product-review.md)。

## 许可证

本项目基于 [GNU AGPL v3](LICENSE) 开源。作者为 William_Kuang。
