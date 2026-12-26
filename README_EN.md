<div align="center">
  <img src="pure-code/icons/icon.png" alt="PureCode Logo" width="128" height="128">
  <h1>PureCode</h1>
  <p><strong>Strip comments · Arrange file order · Prepare Word documents for review</strong></p>
  <p>
    <img src="https://img.shields.io/badge/version-release.1.0.0-blue" alt="version">
    <img src="https://img.shields.io/badge/license-AGPL--3.0-green" alt="license">
    <img src="https://img.shields.io/badge/platform-InstructionX-orange" alt="platform">
  </p>
  <p><a href="README.md">中文</a> | English</p>
</div>

## Introduction

**PureCode** is a third-party [InstructionX](https://github.com/KKPIP-Tech/InstructionX) plugin. Select source files, arrange their order, strip comments using language rules and export a Word document for review. One use case is preparing source listings for software copyright registration in China.

This code was tested with **InstructionX Alpha 1.1.4** and its bundled **UIKit alpha-v1.0.4**. The installer reads the exact framework version `alpha.1.1.4` from `IXPlugin.json`. Other versions require separate verification.

> The file format and comment handling are tool options. Check the contents, pagination and required materials before submitting anything. [Official registration measures from China’s National Copyright Administration, in Chinese](https://www.ncac.gov.cn/xxfb/flfg/bmgz/202410/t20241015_869486.html)

## Installation

The root `IXRepo.json` points to `pure-code/`. In the InstructionX plugin manager, choose the GitHub installation option and enter the repository address.

```text
https://github.com/Ender-William/PureCode.git
```

Review the plugin name, version and dependencies. InstructionX checks for `python-docx>=1.1.0`. The local development directory is `custom_plugin/pure-code/`. Features depend on the revision installed.

## Usage

![Main window](pure-code/docs/images/main_window.png)

1. Click **Select Project Directory**. The scanner skips common directories such as `.git`, `node_modules`, `.venv`, `build` and `dist`. If the background service is busy, retry later. Cancelling the file type dialog, selecting an empty directory or encountering a scan failure preserves your current selection and order.
2. Choose extensions, then check individual files or directories in the tree. **All types start selected.** Consider clearing the list first and selecting only source types. Watch for files without an extension, configuration files, binaries, third-party code and earlier exports.
3. Click **Adjust File Order** to drag files, move them up or down, or restore the default order. Each directory lists files first and then visits subdirectories. Both groups use case-insensitive name sorting. Custom order lives in the current view and resets when a new project loads.
4. Check the two switches. The UI initially keeps unmatched files and removes blank lines. Turn off **Remove blank lines** if multiline strings or spacing matter. Turn off **Keep files without a matching language rule as-is** to skip unmatched files.
5. Click **Export** and choose a `.docx` path, preferably outside the project. The default name is `{project name}_code.docx`. The log tracks file processing and document generation. After the completion message, check skipped files and open the result for review.

### File type selection

![File type dialog](pure-code/docs/images/file_type_dialog.png)

### File order

![File order dialog](pure-code/docs/images/sort_dialog.png)

### Language settings

The nine built-in languages are Python, C, C++, C#, Java, JavaScript, TypeScript, Go and Rust. The Chinese and English UI follows the framework language or the language chosen for this plugin.

![Language settings](pure-code/docs/images/language_dialog.png)

Edit an existing built-in rule and click **Save** to override it. You can restore the built-in settings later. For a new language, choose a distinct name and separate tokens with spaces. Click **Save** in the form to apply your edits. The bottom OK and Cancel buttons close the dialog. They do not revert saved changes.

User settings override rules with the same name. If multiple rules claim an extension, the first matching rule wins. The framework stores overrides under the private `language_rule_overrides` key for the plugin UUID. The UI and API read the latest saved settings for each operation. One export uses one snapshot throughout. Without a data service or plugin UUID, changes remain local to the current instance. Removing data during uninstall or changing the UUID can make earlier settings unavailable.

| Field | Type | Meaning |
| --- | --- | --- |
| `name` | string | Language name, trimmed when saved |
| `extensions` | string[] | Required extensions, normalized to lowercase with leading dots |
| `line_comments` | string[] | Line markers such as `//` or `#` |
| `block_comments` | [string, string][] | Start and end pairs such as `["/*", "*/"]`. Configure at least one type of comment |
| `string_delimiters` | string[] | Delimiters that protect common string literals |
| `docstrings` | string[] | Docstring delimiters recognized at the start of a line after optional indentation |
| `escape_char` | string | Escape character, a backslash by default |
| `nested_block` | bool | Whether block comments can nest, off by default |

## Output and safeguards

- The A4 document uses the project name as its title, relative paths as section headings and Consolas for code. The export includes the full selection without cropping to a page limit.
- Processing takes place in memory. The output must be distinct from every input, including aliases for the same file. Uncheck a previous report inside the project before updating it. Only an existing regular `.docx` file can be replaced.
- PureCode writes a temporary file in the destination directory, flushes it and verifies the Word package before replacement. It stops if it detects an intervening change or if no code remains to replace an existing document. A failed write or replacement leaves the old result in place. Close Word if it is using the document, then retry. Avoid concurrent writes to the same destination.
- With no matching files, a first export can still produce a document with just a project title. The file count includes empty files and files with no text after processing. Check the contents before sharing.

## Known limitations

- The engine uses lexical rules. A triple-quoted Python argument on its own line can be mistaken for a docstring. Inline C/C++ block comments between tokens, JavaScript regular expressions and raw strings in some languages can be misinterpreted. Removing blank lines also affects the inside of multiline strings.
- Decoding tries UTF-8 and then GB18030. Unreadable or undecodable files appear in the skipped list. Files that decode successfully but contain characters invalid in XML may stop the whole export. Prefer known text source types.
- Review the selected file types, blank lines and actual page layout for each project. See the [functional review with examples, in Chinese](pure-code/docs/reviews/2026-12-26-product-review.md).

## Public API

The framework registers two methods through `service_api`. They can also be exposed through the framework’s MCP bridge when configured. Automated export scans the directory independently and uses the default order. The current tree selection and manual sorting apply to the UI only.

```python
def list_supported_languages() -> list[dict]: ...

def export_code_document(
    project_dir: str,
    output_path: str,
    extensions: list[str] | None = None,
    remove_blank_lines: bool = False,
) -> dict: ...
```

- `list_supported_languages` returns copies of the effective rules. A built-in language retains its `builtin` flag after an override.
- Use lowercase extensions with leading dots, such as `[".py", ".pyi"]`. With `extensions=None` all scanned files participate, including files without a matching rule. The API keeps blank lines by default.
- Successful results contain `output_path`, `file_count`, `skipped` and `unmatched`. The last two lists contain relative paths. Unmatched files can still be included.
- Direct service calls raise `OutputConflictError` (a `ValueError` subclass) for unsafe destinations, `RuleStorageError` for rule storage failures, and `OSError` for file system errors. The framework’s `call_plugin_method` wraps execution errors in `RuntimeError`.

## Development and testing

The `dev` branch contains source and documentation. The `test` branch contains the pytest suite. With the plugin on `test`, run the following command from the framework root.

```powershell
.venv\Scripts\python.exe -m pytest custom_plugin/test/ -q --tb=short -p no:cacheprovider -W error
```

See the [original requirements and design](pure-code/docs/req/2026-09-07/), [Alpha 1.1.4 migration and output safeguards](pure-code/docs/req/2026-12-26/), [verification notes](pure-code/docs/reviews/2026-12-26-verification.md) and [functional review](pure-code/docs/reviews/2026-12-26-product-review.md) in Chinese.

## License

Released under the [GNU AGPL v3](LICENSE). Written by William_Kuang.
