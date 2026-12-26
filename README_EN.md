<div align="center">
  <img src="pure-code/icons/icon.png" alt="PureCode Logo" width="128" height="128">
  <h1>PureCode</h1>
  <p><strong>Select sources · Compare cleaned code · Prepare Word and PDF documents</strong></p>
  <p>
    <img src="https://img.shields.io/badge/version-release.1.0.0-blue" alt="version">
    <img src="https://img.shields.io/badge/license-AGPL--3.0-green" alt="license">
    <img src="https://img.shields.io/badge/platform-InstructionX-orange" alt="platform">
  </p>
  <p><a href="README.md">中文</a> | English</p>
</div>

## Introduction

**PureCode** is a third-party [InstructionX](https://github.com/KKPIP-Tech/InstructionX) plugin. Select source files, arrange their order, strip comments using language rules and compare the result before exporting a Word document. Preview pagination with local Word and save selected pages as a PDF. One use case is preparing source listings for software copyright registration in China.

This code was tested with **InstructionX Alpha 1.1.4** and its bundled **UIKit alpha-v1.0.4**. The installer reads the exact framework version `alpha.1.1.4` from `IXPlugin.json`. Other versions require separate verification.

> The file format and comment handling are tool options. Check the contents, pagination and required materials before submitting anything. [Official registration measures from China’s National Copyright Administration, in Chinese](https://www.ncac.gov.cn/xxfb/flfg/bmgz/202410/t20241015_869486.html)

## Installation

The root `IXRepo.json` points to `pure-code/`. In the InstructionX plugin manager, choose the GitHub installation option and enter the repository address.

```text
https://github.com/Ender-William/PureCode.git
```

Check the selected revision and its dependencies. `IXPlugin.json` declares `python-docx>=1.1.0`, `pywin32>=311` and `pypdf>=6.0,<8`. The local development path is `custom_plugin/pure-code/`. Features installed from GitHub depend on the chosen remote revision.

- **Full DOCX export** works without Microsoft Word.
- **Actual pagination and PDF export** require a working, activated copy of Microsoft Word for Windows. The layout panel can estimate lines and pages even without Word.

## From project to document

![PureCode with a file tree, an export list and per-file controls](pure-code/docs/images/workspace_dark.png)

1. **Open project**. PureCode initially selects extensions with known rules. If none match, it selects all types. Change the extension selection or add exclusions. Cancelling the dialog or encountering a scan failure preserves the current project.
2. **Select and order files**. Search files or folders in the tree. Select and clear affect only search matches. The filter icon reopens type selection. Use **Order** to drag items, select groups with Ctrl or Shift, move them up, down, first or last, or reset the order. Each directory lists files first, then visits folders. Both groups are sorted by name without regard to case.
3. **Check files**. Review included files, code lines, flags and skipped items. **Flagged** shows items that need attention. **Empty** lists files that had no content before cleanup. Select a row to locate it in the tree, adjust the encoding or change the file action. Double-click a readable file with content to compare it.
4. **Layout**. Choose a standard or compact template, configure headings, linked file index, header, footer, page numbers, font and margins. Review long lines and use **Preview** to check how Word paginates the document.
5. **Export Word**. Without an existing review, export runs the checks first. If it pauses on flagged items, review them and repeat the action. Select a `.docx` path outside the project. When the export completes, open the document or its folder. **Log** and **Back to list** switch views without losing the filter.

[Light workspace](pure-code/docs/images/main_window.png) · [Type filters](pure-code/docs/images/filters_en.png) · [File order](pure-code/docs/images/sort_dialog.png) · [Project plans](pure-code/docs/images/project_plans.png)

### Find empty files

The project tree marks zero-byte files as **Empty (0 B)** on opening a project. Click **Check files**, then choose [Empty](pure-code/docs/images/empty_files_en.png) to see files containing zero bytes, just a byte order mark (BOM) or only whitespace. The count covers the entire check. Searching by path narrows the visible list. Select a row and click the magnifying glass to locate it in the tree.

These files stay selected and are skipped automatically, including their headings. After filling a placeholder, choose **Recheck** to refresh the markers. If removing comments leaves no content, look under **Flagged** for **Empty after cleanup**. Choose **Keep original** to include the original text.

### Filters, checks and project plans

- Scanning skips common folders such as `.git`, `node_modules`, `.venv`, `build` and `dist` and discards linked subdirectories and junctions. Enter one case-insensitive exclusion per line. `vendor/` excludes folders of that name at any depth. `*.min.js` matches file names at any level. `src/**/test_*.py` is relative to the project root, with `**` spanning zero or more directories. Use up to 96 patterns of up to 240 characters. Drive letters, parent paths and `!` negation are unsupported.
- **Checked and included counts can differ.** The default skips paths such as `.env`, key files and common private configuration files. Dependency folders and unknown types are flagged. Path rules cannot spot all secrets embedded in source code. Review the content before sharing. The UI initially keeps readable unknown files and strips blank lines.
- A UTF-8, UTF-16 or UTF-32 BOM takes priority. Without a BOM, automatic decoding tries UTF-8 followed by GB18030. You can override the encoding for each file. Binary signatures, common document formats, invalid XML characters, read or decoding failures and empty content are reported. The read limits are 8 MiB per file and 64 MiB per batch. Explicit inclusion still requires readable, nonempty content.
- **Plans** stores the last session and up to 12 named plans per project. They include ordering, filters, encoding choices, cleanup options, layout and the last DOCX destination. Reopening a project compares paths, sizes and modification times. New files start unchecked. Changed files lose earlier inclusion overrides. Permission to include a potentially private configuration does not persist. Forgetting a project pauses autosave for it during this session until a new plan is explicitly saved.
- The host stores options and file metadata in the plugin UUID’s private namespace. Source text stays out of project records. Changing the UUID or clearing private data affects recovery. Without a data provider or UUID, changes stay in the current instance.

### Comparison and language rules

![Python source and the proposed result side by side](pure-code/docs/images/comparison_dark.png)

Compare files side by side or inline and jump between changes. Large files use paged reading. Keep the original for one file or adjust blank-line removal for the project. Applying changes triggers another check. Standard Python rules use syntax and token analysis to distinguish docstrings from string values. Other rules mostly use lexical matching. Detected incomplete syntax keeps the original for review. Check complex nesting, unusual syntax and meaningful whitespace in unknown file types manually.

The 25 built-in rules cover Python, C, C++, C#, Java, JavaScript, TypeScript, Go, Rust, Kotlin, Swift, Dart, Scala, SQL, Lua, Shell, PowerShell, PHP, Ruby, CSS, SCSS, JSONC, HTML, XML and Vue.

In [Rules](pure-code/docs/images/language_search_en.png), press Ctrl+F to find a name or extension. Enter selects the first match. Esc clears the search. **Try rule** uses the current draft without storing the sample. **Save rule** takes effect immediately. Confirming the dialog with a pending edit attempts to save it. Cancelling preserves earlier saves. Rename or copy custom rules and override or reset built-ins.

Overrides live under `language_rule_overrides`. Extension lookup checks the original nine built-ins first, then saved user rules, then the remaining new built-ins. The editor displays ownership and reports conflicts. Each batch uses one snapshot of effective rules.

| Field | Type | Meaning |
| --- | --- | --- |
| `name` | string | Language name, trimmed when saved |
| `extensions` | string[] | Required extensions, normalized to lowercase with leading dots |
| `line_comments` | string[] | Line markers such as `//` or `#` |
| `block_comments` | [string, string][] | Start and end pairs such as `["/*", "*/"]`. Configure at least one type of comment |
| `string_delimiters` | string[] | Delimiters that protect common string literals |
| `docstrings` | string[] | Docstring delimiters. Standard Python rules remove matching standalone docstring statements |
| `escape_char` | string | Escape character, a backslash by default |
| `nested_block` | bool | Whether block comments can nest, off by default |

## Layout, pagination and output safeguards

- The [layout editor](pure-code/docs/images/layout_en.png) defaults to A4, 2.54 cm margins, 10 pt Consolas, single spacing, a project heading and relative file paths. Header and footer fields recognize `{name}`, `{version}` and `{project}`. Font availability and the local Word environment affect actual page breaks.
- [Preview](pure-code/docs/images/preview_en.png) paginates a temporary DOCX in a separate local Word instance. Jump to any page or fit the page or width. PDF export defaults to all pages. Choose **First & last** to select leading and trailing ranges. Each starts at 30 pages or the total if smaller. Overlap is included once. The PDF preserves original page numbers. Partial PDFs omit annotations and navigation links. The editable DOCX always contains the full included content.
- Repeat the check if the selection or source changes. Empty content stops the export. Keep the destination distinct from the input list, including hard links and aliases. Uncheck an older export in the tree first if replacing it. Existing destinations must be regular files with the correct extension.
- PureCode writes to a temporary file in the destination folder, flushes it, checks the output and rechecks the target before replacement. Close an application holding the destination before retrying. Cancellation is cooperative. A running Word operation may need to return first. Avoid concurrent writes to the same target.

## Public API

The framework registers two methods through `service_api`. Configure the MCP bridge to expose them through the host. Each request scans independently of the UI project plan, selection and order.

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

The example assumes an existing service instance named `service` and an existing output folder. It exports automatically only when the review finds content without flags. Otherwise it prints paths and reason codes for review.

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
print("Empty files", check["empty_files"])
if check["included"] and not check["flagged"]:
    result = service.export_code_document(**request, revision=check["revision"])
    print(result["output_path"])
else:
    for item in check["files"]:
        print(item["path"], item["included"], item["issues"], item["empty_kind"])
```

- `list_supported_languages()` returns copies of effective rules. An overridden built-in retains its `builtin` flag.
- `extensions=None` includes all scanned types. `py` and `.PY` are equivalent. `""` matches files without extensions. The API keeps blank lines and readable unmatched files by default. For preflight, pass `output_path=""` or specify a path to check destination conflicts as well.
- `options` accepts `exclude_patterns`, `include_files`, `file_order`, `keep_unmatched`, `file_actions`, `encodings` and `document`. Use `include_files` for a subset and `file_order` for the leading files. The remaining files follow the scan order. Use project-relative paths in the filtered selection. `file_actions` maps paths to `auto`, `include`, `original` or `exclude`.
- Preflight returns counts, `files`, `estimate` and `revision`. It excludes source text. Pass back `revision` on export to detect changes to reviewed content, order or rules. Layout changes alone leave this check valid.
- `empty_files` counts source files whose `empty_kind` is `zero_bytes`, `bom_only` or `whitespace`. Files that become empty during cleanup use `after_cleanup`. All four retain the `empty` issue code. Other entries use `null`. See the [empty file specification in Chinese](pure-code/docs/req/2026-12-26/SPEC-empty-files-20261226.md).
- Export returns `output_path`, `file_count`, `skipped` and `unmatched`. Unmatched files may be included. For individual decisions, check the `included` field in each preflight entry.
- Direct calls raise `ValueError` for invalid options, empty output content or a stale review, its subclass `OutputConflictError` for conflicts, `RuleStorageError` for rule storage failures, and `OSError` for file system errors. The framework’s `call_plugin_method` wraps execution errors in `RuntimeError`. See the [detailed option reference in Chinese](pure-code/docs/req/2026-12-26/SPEC-workspace-20261226.md).

## Development and testing

The `dev` branch contains source and documentation. The `test` branch contains the pytest suite. With the plugin on `test`, run the following command from the framework root.

```powershell
.venv\Scripts\python.exe -m pytest custom_plugin/test/ -q --tb=short -p no:cacheprovider -W error
```

The host manages `.plugin_info.json` for each installation. Keep the local file and leave it out of commits and distribution packages.

[Requirements and design](pure-code/docs/req/2026-12-26/) · [Workspace verification](pure-code/docs/reviews/2026-12-26-workspace-verification.md) · [Migration and output safeguards](pure-code/docs/reviews/2026-12-26-verification.md) · [Initial review](pure-code/docs/reviews/2026-12-26-product-review.md) · [Original design](pure-code/docs/req/2026-09-07/)

## License

Released under the [GNU AGPL v3](LICENSE). Written by William_Kuang.
