---
name: wiki-ingest
description: "Ingest one or more papers into the LLM Wiki: ensure MinerU markdown exists (via Colab GPU if needed), create the paper note, and compound knowledge by updating related concept, entity, catalog, index, and log pages. Triggers on /wiki-ingest or requests to ingest/add a paper to the wiki."
---

# wiki-ingest

遵循 LLM Wiki 的复利原则，将一篇（或一小批）原始论文综合进 `wiki/`。

## 步骤

1. **定位与去重原始 Markdown**
   - 会议论文位于 `papers/{conf}-{year}/`，经典奠基论文位于 `papers/foundation/`，其余非会议精选论文统一扁平存放在 `papers/curated/{prefix}{year}-{firstauthor}-{keyword}.pdf`（禁止裸 arXiv ID）。
   - **去重与会议版升级（Camera-Ready Wins）**：
     - 新增单篇至 `curated/` 前，先检查该论文是否已存在于任一 `papers/{conf}-{year}/` 或 `foundation/`；若已存在则直接用会议版。
     - 批量读入**整届新会议**前，先按标准化标题扫描 `markdowns/curated/` 与新会议目录的交集：对命中的早期预印本或重复副本，保留会议目录正式版并 `git rm` 清理 `papers/curated/` 与 `markdowns/curated/` 旧副本；若该论文此前已有 `wiki/papers/` 笔记，同步升级其 `venue`/`year`/`source_pdf`/`source_md`（若文件名从 `*-arXivYY` 改为 `*-ConfYY`，全局替换所有 wikilink 并从 `Curated-Index.md` 迁移至 `{Conf}-{Year}-Index.md`），合并正式版新增证据；若此前仅在 `wiki/syntheses/` 中以「加粗 + 旧 stem」引用，同步更新 stem 或升级为 `[[Paper-ConfYY]]`。
   - 若对应 `markdowns/<dir>/<stem>/<stem>.md` 不存在，先运行 Colab MinerU 解析：
     ```bash
     uv run scripts/run_mineru_colab.py papers/<dir>/<stem>.pdf markdowns/<dir> --gpu T4 -m txt
     ```
   - 完整阅读解析后的 `.md`；仅在关键图表或公式存在解析瑕疵时回查原 PDF 或 `images/`。

2. **了解现有 Wiki 语境**
   - 阅读首页 `wiki/index.md` 与 `wiki/catalog/Concepts-Index.md`、`wiki/catalog/Entities-Index.md`，明确已有概念、实体与主线观点，避免重复造页或遗漏关联。

3. **撰写论文页** `wiki/papers/{Name}-{Conf}{Year}.md`
   - 遵循 `AGENTS.md` 中的命名规范、Frontmatter 字段与中文写作风格（含：不链接不存在的页面、表格内转义 `\|`、不用成对 `~`、不用裸 `$` 表示美元金额）。
   - 结构建议：
     - H1 中文译名 + `> **原题**：{full_title}`
     - **核心问题与洞察**（为什么现有方案不行，作者的关键观察是什么）
     - **核心设计**（抽象、机制与关键权衡，给出 `§` / 图 / 表定位）
     - **关键证据**（核心实验结论与数据边界，不抄整表）
     - **隐含假设与批判性分析**（在什么工作负载/硬件假设下会失效）
     - **关联脉络**（用 `[[wikilink]]` 链接相关概念、实体与对比论文）
   - **批量并发 ingest 纪律（防跨论文幻觉）**：并发写多篇论文页时，**禁止凭文件名猜测同批次尚未落盘论文的内容**；若需在「关联脉络」中引用同批次论文，只能基于已落盘页面或预先生成的 `{Slug: 原题 + 一句话摘要}` 清单，否则留到阶段二统一补链。

4. **复利更新知识图谱（核心步骤）**
   - 检查本论文涉及的关键 `concepts/` 和 `entities/`：
     - **已有页面**：直接**融合更新**其内容，按技术维度/问题轴并入新机制与新数据，显式标注与既有观点的**印证、演进或冲突**；**禁止按会议/年份外挂独立的 `## OSDI 2026 ...` 小节或另起第二张割裂的对比表**，并同步修正导语中的数量词（如「五大瓶颈」「五个层面」）。
     - **尚无页面但具跨论文复用价值**：按需新建简洁的概念页或实体页。
   - 仅当新增整届会议或出现跨领域范式变化时，才更新首页 `wiki/index.md`（**保持一屏极简**：只写已收录会议表、高层主线、开放张力与 `syntheses/`/`catalog/`/`concepts/` 入口，不点名具体单篇论文，不堆实验数字）；若为整届会议批量 ingest，新建/更新 `wiki/syntheses/{Conf}-{Year}.md` 并核对各方向篇数之和与总篇数一致、无遗漏论文。

5. **同步分层索引、日志与门禁校验**
   - 在 `wiki/catalog/` 对应索引页中添加/更新一行摘要：会议论文写入 `{Conf}-{Year}-Index.md`，`curated/` 与 `foundation/` 论文写入 `Curated-Index.md`（首次写入时新建并挂入 `wiki/index.md`），概念写入 `Concepts-Index.md`，实体写入 `Entities-Index.md`；若本论文属于已有专题综述（`wiki/syntheses/*-Survey.md`）覆盖范围，同步补充进相关专题综述。
   - 运行结构门禁脚本并确保 **0 error** 后再提交：
     ```bash
     uv run scripts/lint_wiki.py --base HEAD
     ```
   - 在 `wiki/log.md` 顶部追加一条 `## [YYYY-MM-DD] ingest | {PageName}` 记录，新建/更新页面数量必须与 `git status` / `git diff --stat` 精确一致。
