---
name: wiki-ingest
description: "Ingest one or more papers into the LLM Wiki: ensure MinerU markdown exists (via Colab GPU if needed), create the paper note, and compound knowledge by updating related concept, entity, overview, index, and log pages. Triggers on /wiki-ingest or requests to ingest/add a paper to the wiki."
---

# wiki-ingest

遵循 LLM Wiki 的复利原则，将一篇（或一小批）原始论文综合进 `wiki/`。

## 步骤

1. **定位原始 Markdown**
   - 输入可以是 `papers/<dir>/<stem>.pdf` 或 `markdowns/<dir>/<stem>/<stem>.md`。
   - 若对应 `markdowns/<dir>/<stem>/<stem>.md` 不存在，先运行 Colab MinerU 解析：
     ```bash
     uv run scripts/run_mineru_colab.py papers/<dir>/<stem>.pdf markdowns/<dir> --gpu T4 -m txt
     ```
   - 完整阅读解析后的 `.md`；仅在关键图表或公式存在解析瑕疵时回查原 PDF 或 `images/`。

2. **了解现有 Wiki 语境**
   - 阅读 `wiki/index.md` 和 `wiki/overview.md`，明确已有概念、实体与观点，避免重复造页或遗漏关联。

3. **撰写论文页** `wiki/papers/{Name}-{Conf}{Year}.md`
   - 遵循 `AGENTS.md` 中的命名规范、Frontmatter 字段与中文写作风格。
   - 结构建议：
     - H1 中文译名 + `> **原题**：{full_title}`
     - **核心问题与洞察**（为什么现有方案不行，作者的关键观察是什么）
     - **核心设计**（抽象、机制与关键权衡，给出 `§` / 图 / 表定位）
     - **关键证据**（核心实验结论与数据边界，不抄整表）
     - **隐含假设与批判性分析**（在什么工作负载/硬件假设下会失效）
     - **关联脉络**（用 `[[wikilink]]` 链接相关概念、实体与对比论文）

4. **复利更新知识图谱（核心步骤）**
   - 检查本论文涉及的关键 `concepts/` 和 `entities/`：
     - **已有页面**：直接更新其内容，补充本论文的新机制、新数据，并显式标注与既有观点的**印证、演进或冲突**。
     - **尚无页面但具跨论文复用价值**：按需新建简洁的概念页或实体页。
   - 若本论文带来了重要趋势或范式变化，顺手更新 `wiki/overview.md`。

5. **同步索引与日志**
   - 在 `wiki/index.md` 对应分组中添加/更新一行摘要。
   - 在 `wiki/log.md` 顶部追加一条 `## [YYYY-MM-DD] ingest | {PageName}` 记录，列出新建和更新的所有页面。
