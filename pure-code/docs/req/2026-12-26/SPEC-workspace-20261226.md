# PureCode 交付工作区技术规格

创建日期 2026-12-26 · 修改日期 2026-12-26

## 方案与模块

- `entrance.py` 保持宿主胶水职责。`service.py` 组合扫描、检查、规则、项目记录与导出。`information.py` 枚举自动注册接口。仅在插件仓库忽略 `.plugin_info.json`，不写入替代身份。
- `function/` 实现检查、规则、项目记录和文档生成。检查和导出通过同一套规则处理各自读取的内容。对照预览直接使用检查快照，正式导出复核内容校验值。
- `ui/` 使用宿主引导的顶层 `InstructionX_UIKit`、主题令牌、翻译门面与布局管理器，拆分项目导航、文件树、检查/对照、规则和文档面板。任务线程经 `run_in_ui_thread` 返回，控件销毁后丢弃回调。合并同一事件循环的勾选通知，跨线程进度按批次投递。
- 同步 API 和后台任务调用同一业务入口。保留两个方法的原有位置参数和成功返回结构。增加仅检查模式与可选关键字参数。正式写入要求有效正文，自动决定默认排除按路径识别的私密配置和无法确认的语法。
- `DataProvider` 按插件 UUID、PRIVATE 空间保存有版本的项目记录。保留 `language_rule_overrides`，使用独立键，保存路径及操作选项，不写源码。内置规则位于 `config/default_rules.json`。
- `IXPlugin.json` 声明 `python-docx>=1.1.0`、`pywin32>=311`、`pypdf>=6.0,<8`。普通 DOCX 始终完整，预览及首尾页使用固定版式。本机未安装 Word 时仍可估算和导出 DOCX。

## 数据流

```mermaid
flowchart LR
    A[选择目录或自动化请求] --> B[扫描和排除]
    P[私有项目记录] --> C[筛选勾选和排序]
    B --> C
    C --> D[解码与风险检查]
    R[规则快照] --> D
    D --> E[清单与原文对照]
    E -->|调整处理方式| D
    E --> F[校验输入和目标]
    F --> G[按模板生成完整 DOCX]
    G --> H[核验与原子提交]
    G --> I[本机 Word 分页和固定版式预览]
    I --> J[按需选择首尾页并核验 PDF]
    J --> H
    C --> P
```

## 组件接口

```mermaid
classDiagram
    PureCodeMainWidget --> PureCodeService
    PureCodeService --> ProjectScanner
    PureCodeService --> RuleStore
    PureCodeService --> ProjectStore
    PureCodeService --> ExportPipeline
    PureCodeService --> WordPreview
    WordPreview --> PagePreview
    PagePreview --> PageRange
    PureCodeMainWidget --> ReviewSession
    PureCodeMainWidget --> ProjectMemory
    ProjectMemory --> ProjectStore
    ExportPipeline --> Preflight
    Preflight --> CommentStripper
    Preflight --> Manifest
    ExportPipeline --> DocxExporter
    DocxExporter --> OutputTarget
    DocxExporter --> DocumentOptions
    ProjectStore --> IDataProvider
    RuleStore --> IDataProvider
```

## 交互状态

```mermaid
stateDiagram-v2
    [*] --> Idle
    Idle --> Scanning
    Ready --> Scanning
    Scanning --> Idle: 首次取消或失败
    Scanning --> Ready: 选择完成或还原旧项目
    Ready --> Checking
    Checking --> Ready: 清单完成或取消
    Ready --> Exporting
    Exporting --> Ready: 完成或取消或失败
    Scanning --> Cancelling
    Checking --> Cancelling
    Exporting --> Cancelling
    Cancelling --> Ready: 有项目
    Cancelling --> Idle: 无项目
```

工作线程协作检查取消请求。UI 在任务结束前保持互斥。进入原子替换后以实际保存结果为准。影响内容的设置变动会使当前检查失效。检查清单位于项目工作区右侧，用户可在文件树中继续调整选择。切换语言或主题不重置业务状态。

## 验证与配置

对照 `IXRepo.json` 的 ID 和路径，核对 `IXPlugin.json`、`information.py` 的中英描述、兼容版本和依赖。检查安装包身份、升级前后私有记录、API 元数据及调用。使用隔离样本、真实原生 Qt、Word 回读、双语完整性和严格警告 pytest 验证。保留旧回调约定，UI 映射为分阶段进度。

## 文件检查与选择

- `function/automation.py` 将请求转换为 `ExportRequest`。扫描时对 `exclude_patterns` 剪枝，依次按扩展名、指定子集和优先顺序筛选。UI 先对完整目录做默认扫描，在已有索引上应用自定义模式，保留重新筛选的能力。文件背景变化通过重开项目识别，文件内容则在正式写出前再次读取。
- `function/source_reader.py` 只读取所选根目录范围内的普通文件。先看特征字节和 BOM，再尝试手动编码或默认编码序列。单文件上限 8 MiB，每次检查累计读取上限 64 MiB。字节预算独立于处理时对象占用的内存。
- `function/preflight.py` 用一份 `RuleSnapshot` 处理同一批输入。`Manifest` 保留每个文件的原文、候选正文、警告和取舍。外部只收到元数据。已排除的项不读取正文，不能预览，若需要核对可先改回按规则处理。
- `function/python_cleaner.py` 对标准 Python 规则使用 `ast` 和 `tokenize`，仅清除配置所覆盖的独立文档语句，保留值、参数和字符串中的空行。超出 2,097,152 字符、超过 60,000 个换行或无法可靠解析时标为待复核。其他语言由 `comment_stripper.py` 与 `literals.py`、`extended_literals.py`、`script_literals.py`、`markup.py` 组合处理。检测到不闭合的字面量或注释时保留原文并标为待复核。
- `ui/review_table.py` 每页只构建 100 行。窄窗口把编码和语言移到当前行详情。`ui/compare_dialog.py` 用 UIKit DiffEditor 展示差异。原文或结果超过 48,000 字符、达到 1,000 个换行或任意一行超过 450 字符时改为每段 32,000 字符的双栏阅读，选择在清单中调整。`ui/rule_trial.py` 试跑上限 12,000 字符。
- `ui/rule_picker.py` 对整份列表检索名字和扩展名，回车走原有的表单切换确认。保存、删除、恢复成功会通知工作区使旧清单失效。重开筛选时从规则存储刷新可识别的类型，无需扫描磁盘。仅查看、试跑或取消时保留清单。

## 自动化契约

宿主注册的服务方法仍是 `list_supported_languages`、`export_code_document`。参数、默认值与可执行示例见[中文说明](../../../../README.md)。原有四个位置参数的含义不变。新增三个仅限关键字的参数 `preflight_only=False`、`options=None` 和 `revision=""`。`output_path` 仍为必填参数，仅检查允许传空串。传非空值时，检查阶段也会校验输入冲突和已存在目标的类型，不会试写目标。

### options 字段

| 名称 | 类型与默认行为 | 处理规则 |
| --- | --- | --- |
| `exclude_patterns` | 字符串数组，默认空 | 规则按大小写不敏感的路径段匹配。单段名称任意层命中，多段从根匹配，末尾 `/` 仅匹配目录，独立的 `**` 跨零层或多层。模式最多 96 条，每条 240 字符 |
| `include_files` | 字符串数组，缺省取过滤后的全部文件 | 按扫描顺序取指定子集，空数组得到空清单 |
| `file_order` | 字符串数组，默认空 | 优先排列指定项，余项按默认顺序追加 |
| `keep_unmatched` | 布尔值，默认真 | 没有规则的可读文件是否保留，仍受风险和正文检查限制 |
| `file_actions` | 相对路径到动作的映射 | `auto` 使用规则，`include` 明确纳入可用的候选正文，`original` 使用解码并统一行尾的原文，`exclude` 跳过读取 |
| `encodings` | 相对路径到编码名的映射 | 支持 `utf-8`、`gb18030`、`utf-16-le`、`utf-16-be`、`big5`、`cp1252`。BOM 优先 |
| `document` | 模板对象，默认标准版式 | 仅影响排版、估算与文档内容标识，不改变源文件取舍 |

路径按 Windows 大小写和斜杠归一后从扫描索引取回原名。绝对路径、父级跳转、重复引用和范围外文件均会被拒绝。`file_order`、`file_actions` 和 `encodings` 仅能引用通过子集筛选的文件。同一文件可以同时指定取舍和编码。`options` 和 `document` 拒绝未知键。只有明确的 `true` 或 `false` 可作为布尔参数。

### 文档模板

| 字段 | 默认与范围 |
| --- | --- |
| `software`、`version` | 默认空。软件名为空时使用项目目录名，最多分别 180、64 字符 |
| `header`、`footer` | 默认空，各 180 字符以内。仅识别 `{name}`、`{version}` 和 `{project}` |
| `project_title`、`file_titles` | 默认均为真，控制项目和文件标题 |
| `contents`、`page_numbers` | 默认均为假。启用后写内部书签目录或 PAGE / NUMPAGES 域 |
| `contents_title`、`font` | API 默认分别为“文件目录”和 Consolas。均要求非空，最多 64 字符。界面应用模板时采用当时的本地化目录标题 |
| `font_size`、`line_spacing` | 默认 10 pt、1 倍。范围分别为 6–30 pt、1–3 倍 |
| `margin_top`、`margin_bottom`、`margin_left`、`margin_right` | A4 各边默认 2.54 cm，范围 0.8–6 cm |

所有模板文本为单行。紧凑预设采用 9 pt、四边 1.8 cm、开启页码和软件名称版本页眉，关闭项目标题。预设切换会保留已填的软件名和版本。

### 返回结构与校验

- 仅检查返回 `selected`、`readable`、`included`、`skipped`、`flagged`、`empty_files`、`lines`、`files`、`estimate` 和 `revision`。计数均为整数。`flagged` 是有提示的文件数，可能和纳入、跳过两类都有交集。`lines` 为实际纳入正文的逻辑行数，最后一个换行符不额外计行。
- 每项另含 `empty_kind`。零字节、仅含编码标记、仅含空白的源文件计入 `empty_files`，清理后无正文的文件可保留原文。详见[空文件识别](SPEC-empty-files-20261226.md)。
- `files` 按最终顺序排列。每项包含 `path`、`language`、`encoding`、`before`、`after`、`included`、`issues`、`action` 和 `encoding_override`。`after` 表示候选行数，写入与否依据 `included`。`issues` 收录 `outside`、`unreadable`、`large`、`budget`、`document`、`binary`、`decode`、`control`、`private`、`unknown`、`empty`、`excluded`、`original`、`uncertain` 和 `dependency` 中适用的原因。
- `estimate` 含非空行数 `nonempty`、估算排版行数 `rows`、潜在折行数 `wrapped`、估算页数 `pages`、每行估算列宽 `columns` 以及最多 20 个 `{path, line}` 长行位置。行号从 1 开始，对应候选正文。
- `revision` 基于规则快照、清单顺序、每项描述、已读取的字节摘要与候选正文生成。正式写入前对选定文件重新检查并比较。更换输出路径、调整版式、未读取的排除文件内容变化等不改变它。UI 不自动把扫描后新增的文件纳入当前勾选，API 每次都会重新扫描。
- 正常导出沿用 `output_path`、`file_count`、`skipped`、`unmatched`。这里 `skipped` 和 `unmatched` 是相对路径数组。仅因未知类型而被略过的文件只记入 `unmatched`。真正写入的文件数为 `file_count`。

## 状态、数据与交付

`ProjectStore` 的私有键由 `project_plans_` 和规范化目录的摘要组成。`schema=1`，`plans` 的空字符串键代表上次会话，每个项目最多保存 12 个命名方案。`last_project_path` 记录最近一次的项目目录。`ProjectMemory` 将相邻修改合并为 650 ms 后写入，在切换和卸载前保存待写入的更改。记录包含扫描清单的相对路径、大小和修改时间、扩展名、选择与排序、取舍、模板、排除规则和最近的 DOCX 输出位置。潜在私密配置的纳入决定不会写入。新增文件需明确勾选，修改文件不自动复用放行决定。私有记录不可读时暂停自动写入。

`ui/jobs.py` 使用宿主的协作取消任务，在宿主只提供通用异步任务接口时注入独立令牌。处理和写出两阶段进度合并，实际目标提交成功后才能显示 100%。`ui/settings_panel.py` 让日志和清单共享空间，只重译当前状态，历史记录沿用发生时的语言。

`function/atomic_output.py` 在输出目录暂存、同步和回读数据。DOCX 校验关键部件和 CRC，PDF 校验可读性与页数。发布前比较原文件身份、大小、修改时间，Windows 新建文件使用不覆盖重命名，已存在的安全目标使用替换。权限冲突做有限重试，每次重试复核目标。

`function/word_preview.py` 使用 pywin32 在工作线程创建隐藏的独立 Word 实例，只读打开生成的临时 DOCX，禁用宏及最近文件登记。通过 Word 实际分页并转换 PDF，与 pypdf 读出的页数相符后才展示。先退出 Word、清理临时目录，再在 UI 中用 QPdfView 加载内存快照。选择全部页保留原始 PDF，部分页按原序去重、移除跨页链接与批注，并保留原页码。只安装依赖包无法替代本机 Word 的分页能力。

[六阶段验收记录](../../reviews/2026-12-26-workspace-verification.md)
