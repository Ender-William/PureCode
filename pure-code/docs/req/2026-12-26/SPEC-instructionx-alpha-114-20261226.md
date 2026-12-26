# PureCode 迁移技术规格

创建日期 2026-12-26 · 修改日期 2026-12-26

## 设计与模块

1. `ui/main_widget.py` 处理任务是否受理。新版 `register_async_task` 可能返回 `None` 且不调用回调。只在提交阶段捕获异常、处理拒绝，任务已受理则由原回调封送到 UI 线程。保留上一个已载入项目直到新项目确认。
2. `function/rule_store.py` 负责合并私有覆盖与内置规则，`function/export_pipeline.py` 在导出开始时按扩展名构建一次快照。框架自动注册的服务和界面服务分别实例化，私有写入不触发订阅。按操作读取同一私有键即可同步两个入口，无需向公开区发布规则或维护跨实例订阅。扩展名冲突沿用原有首次命中顺序。
3. `ui/language_dialog.py` 的子表单交给外层布局管理。三个对话框、确认及提示使用 UIKit 的按钮参数和 `text/zh.xml`、`text/en.xml` 中的文案。错误通过界面和框架日志反馈。
4. 目标为 Windows、InstructionX `alpha.1.1.4`、UIKit `alpha-v1.0.4`、PySide6 6.12。仅在插件 `IXPlugin.json` 设置 `compatible_framework_versions`，不改框架、索引、API 或规则格式。保留 `PRIVATE/language_rule_overrides`，不迁移数据库。

## 数据流

```mermaid
flowchart LR
    Form[语言设置] -->|保存| DP[(DataProvider 私有规则)]
    DP --> Store[合并规则]
    Builtin[内置规则] --> Store
    Store --> List[API 查询]
    UI[界面导出] --> Task{受理任务}
    Task -->|否| Error[恢复操作并提示]
    Task -->|是| Run[开始导出]
    API[API 导出] --> Run
    Run --> Snapshot[固定本次规则]
    Store --> Snapshot
    Snapshot --> Code[逐文件处理] --> Word[生成 Word]
```

## 类与接口

```mermaid
classDiagram
    PureCodeMainWidget --> BackgroundTaskManager : register_async_task
    PureCodeMainWidget --> PureCodeService
    LanguageDialog --> RuleStore
    PureCodeService --> RuleStore
    PureCodeService --> ExportPipeline
    ExportPipeline --> RuleStore : 读取规则快照
    RuleStore --> IDataProvider : 读写私有键
    ExportPipeline --> DocxExporter
```

## UI 状态与故障恢复

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> SCANNING : 选择目录
    READY --> SCANNING : 重新选目录
    SCANNING --> IDLE : 未加载过项目且未完成
    SCANNING --> READY : 确认新项目或保留原项目
    READY --> EXPORTING : 选中非空且确认保存路径
    EXPORTING --> READY : 成功、失败或拒绝
```

## 验证

在插件 test 分支新增独立用例，保留旧断言。覆盖正常受理、未注入服务、拒绝、异常、重试，多实例增删改和恢复、导出期间规则变更、私有数据读写失败，以及中英文弹窗和布局。用真实窗口与任务池复测满队列，回读 Word 验证顺序、内容、空行和源文件完整性，最后检查安装器兼容状态与热重载。
