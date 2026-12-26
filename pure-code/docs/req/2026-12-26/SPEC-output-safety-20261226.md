# PureCode 导出保护技术规格

创建日期 2026-12-26 · 修改日期 2026-12-26

## 模块与决策

- `function/output_guard.py` 负责识别冲突。以绝对路径比较输入和输出，已存在的目标额外比较文件身份，识别硬链接与输入端符号链接。记录目标身份、大小、修改时间，在处理和写入后复核，降低同时写入时误覆盖的风险。
- `function/export_pipeline.py` 在首个源文件读取前调用检查。检查涵盖传入的有序清单，包含读取后可能被跳过的文件。正常输出保留调用方传入的路径字符串和进度回调顺序。
- `function/document_exporter.py` 仍负责排版。`function/atomic_output.py` 将 Word 写入同目录唯一临时文件，刷新、同步并关闭句柄后在同一文件系统替换目标。异常路径清理暂存，清理失败记录上下文。Windows 不允许替换被独占的文件，应向上抛出错误。
- `ui/main_widget.py` 将后台任务传回的错误文本映射到 `text/zh.xml` 与 `text/en.xml` 的解决办法。`service.py` 与 `information.py` 说明新的拒绝条件。无数据库迁移、描述文件或配置项变更。

## 写入细节

先检查输出与输入文件身份，处理结束后再次核对目标。若已存在目标且本次导出没有正文，拒绝覆盖。暂存写入完成后执行刷新、同步和 ZIP 结构与 CRC 校验，关闭句柄后复核目标身份、大小与修改时间。Windows 首次写入用不覆盖现有文件的重命名，更新已有文档使用同目录替换。遇到短暂的权限冲突时分别等待 30、90、180 毫秒再试，每次替换前都复核目标。失败清理同样有界，清理失败时保留原错误并记录暂存路径。

## 数据流

```mermaid
flowchart LR
    UI[界面] --> P[导出流水线]
    API[服务 API] --> P
    P --> G{目标可用且未选作输入}
    G -->|否| Stop[提示并保留原文件]
    G -->|是| B[收集文件块与排版]
    B --> T[写入同目录暂存并关闭]
    T --> C{完成且目标未变}
    C -->|是| R[替换目标]
    C -->|否| Clean[清理暂存]
    Clean --> Stop
```

```mermaid
classDiagram
    PureCodeService --> ExportPipeline
    ExportPipeline --> OutputTarget
    ExportPipeline --> DocxExporter
    DocxExporter --> OutputTarget
    OutputTarget ..> OutputConflictError
```

```mermaid
stateDiagram-v2
    READY --> EXPORTING : 选择目标
    EXPORTING --> READY : 路径冲突或执行失败，显示错误并保留选择
    EXPORTING --> READY : 文档成功落盘
```

## 测试与边界

覆盖 UI、服务 API、直接调用导出器。测试文件均使用隔离目录。验证原文件字节不变、报错与重试、成功路径可回读、失败不产生半份目标、不遗留暂存。复核目标元数据不会为整个导出过程提供跨进程文件锁，同一目标应避免多个调用方同时修改。
