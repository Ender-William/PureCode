# PureCode 交付工作区技术规格

创建日期 2026-12-26 · 修改日期 2026-12-26

## 方案与模块

- `entrance.py` 保持宿主胶水职责。`service.py` 组合扫描、检查、规则、项目记录与导出。`information.py` 枚举自动注册接口。仅在插件仓库忽略 `.plugin_info.json`，不写入替代身份。
- `function/` 持有纯 Python 的检查结果、选项、规则策略、项目记录、页面设置和文档生成。按操作读取一次规则快照。复用同一份正文和文件顺序供检查、对照与导出，避免两条清理路径。仅在内存保存当次预览。检查后验证文件内容或元信息，不复用失效的决定。
- `ui/` 使用宿主引导的顶层 `InstructionX_UIKit`、主题令牌、翻译门面与布局管理器，拆分项目导航、文件树、检查/对照、规则和文档面板。任务线程经 `run_in_ui_thread` 返回，控件销毁后丢弃回调。合并同一事件循环的勾选通知，跨线程进度按批次投递。
- 同步 API 和后台任务调用同一业务入口。原方法 `export_code_document` 与 `list_supported_languages` 保持原有契约。新增操作只接受扫描范围内的相对路径，返回普通 JSON 值。默认不把可能包含配置的路径送入文档。
- `DataProvider` 按插件 UUID、PRIVATE 空间保存有版本的项目记录。保留 `language_rule_overrides`，使用独立键，保存路径及操作选项，不写源码。内置规则位于 `config/default_rules.json`。
- DOCX 使用已有 python-docx。实际页面依赖本机独立 Word 实例，限定打开本次生成的文档，退出时释放。预览及明确选择的首尾页使用固定版式以保留分页；普通可编辑 DOCX 始终完整。无 Word 时只给估计和普通导出，避免缺少可选组件导致插件加载失败。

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
    G --> I[可选本机 Word 分页和固定版式预览]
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

工作线程协作检查取消请求。UI 在任务结束前保持互斥。进入原子替换后以实际保存结果为准。配置和内容变化使检查失效。检查弹窗可返回工作区继续勾选。切换语言或主题不重置业务状态。

## 验证与配置

对照 `IXRepo.json` 的 ID 和路径，核对 `IXPlugin.json`、`information.py` 的中英描述、兼容版本和依赖。检查安装包身份、升级前后私有记录、API 元数据及调用。使用隔离样本、真实原生 Qt、Word 回读、双语完整性和严格警告 pytest 验证。保留旧回调约定，UI 映射为分阶段进度。
