# PureCode 空文件识别技术规格

创建日期 2026-12-26 · 修改日期 2026-12-26

## 设计与边界

- `function/project_scanner.py` 仅在收集元信息时从普通文件大小识别零字节项。目录扫描不读取文件内容，扫描时的标记不参与导出决策。
- `function/source_reader.py` 在已有严格解码和无效字符检查成功后区分原始空文件。先看解码结果及原始长度，再用 Unicode 空白判断。错误和未读取一律不推断为空。
- `function/preflight.py` 对空源跳过语法分析，保留 `empty` 原因码和原本的路径提示。只有非空原文经处理变空时才标为 `after_cleanup`。原文模式允许恢复这类文件。
- `function/manifest.py` 向仅检查结果增加整数 `empty_files` 和 `files[].empty_kind`。取值为 `zero_bytes`、`bom_only`、`whitespace`、`after_cleanup` 或 `null`。计数只含前三种，范围是本次实际检查的选中项。保留旧摘要与正式导出四个字段。
- `ui/file_tree_panel.py` 展示定位标记，`ui/review_table.py` 提供筛选，`ui/review_panel.py` 和 `ui/review_session.py` 展示操作建议。筛选只影响视图。重新检查后刷新标记，切换项目时清除上个项目的标记。没有独立后台任务或额外文件读取。
- `information.py` 与 `service.py` 说明仅检查字段，`text/zh.xml` 和 `text/en.xml` 同步维护文案。索引、插件清单版本、依赖、语言规则和项目方案格式不变。

## 数据和接口

```mermaid
flowchart LR
    Scan[扫描元数据] --> Tree[文件树提示]
    Selection[勾选与处理选项] --> Read[受限读取和解码]
    Read --> Inspect[判断原文与清理结果]
    Inspect --> Report[检查清单]
    Report --> Tree
    Report --> Filter[空文件筛选]
    Report --> API[仅检查摘要]
    Report --> Blocks[有正文的已纳入文件]
```

```mermaid
classDiagram
    ProjectScanner --> ScanResult
    FileTreePanel ..> ScanResult
    Preflight --> Source
    Preflight --> Entry
    Entry --> EmptyKind
    Manifest *-- Entry
    ReviewTable ..> Entry
    ReviewSession ..> Manifest
```

## 状态与验证

沿用工作区任务状态。单个文件的分类在每次检查中重新计算，不持久化。

```mermaid
stateDiagram-v2
    [*] --> Scanned
    Scanned --> Checking
    Checking --> Unavailable : 排除或读取失败
    Checking --> EmptySource : 零字节、仅 BOM、仅空白
    Checking --> Cleaning : 有正文
    Cleaning --> EmptyResult : 处理后无正文
    Cleaning --> Candidate : 有候选正文
    EmptyResult --> Checking : 改为保留原文
    EmptySource --> Checking : 修改文件后重新检查
```

通过混合工程、全空工程、编码与非法字节、检查后内容变化、旧文档保护、DOCX 回读和双语原生窗口测试交叉验证。
