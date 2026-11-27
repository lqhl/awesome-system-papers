---
name: wiki-lint
description: Health-check the LLM Wiki for both structural integrity (broken links, frontmatter, index sync, orphan pages) and semantic quality (contradictions across papers, stale claims, missing concepts/entities, knowledge gaps). Triggers on /wiki-lint or requests to audit the wiki.
---

# wiki-lint

对 `wiki/` 执行结构与语义双重巡检，保持知识库长期高信噪比。

## 检查项

### 1. 结构健康
- **断链检查**：所有 `[[Page]]` 目标是否存在（排除 `papers/` 中的 `.pdf` 与 `markdowns/` 中的 raw 链接）。
- **语法检查**：frontmatter 里的 wikilink 是否用双引号包裹；Markdown 表格内的别名是否转义为 `\|`；正文是否误用成对 `~` 导致删除线。
- **索引同步**：`wiki/` 下所有内容页是否均已收录在 `wiki/index.md`，且无失效条目。
- **孤立页**：既无入链也无出链的页面。

### 2. 语义健康（LLM 核心价值）
- **跨论文矛盾**：不同论文或概念页之间是否存在未说明的结论冲突。
- **过时论断**：旧页中的判断或局限是否已被后续读入的新论文打破或修正。
- **概念/实体提升**：是否有多个论文页反复提及但尚未独立成页的关键概念或系统。
- **知识缺口**：结合 `markdowns/` 中已解析但尚未 ingest 的论文，提出 2–5 篇最值得优先补读的建议。

## 输出与修复
- 默认输出清晰的巡检报告（按「阻断问题 / 语义建议 / 待补读建议」分级）。
- 经用户确认后（或显式要求修复时），直接修复结构问题与过时陈述，并在 `wiki/log.md` 顶部追加 `## [YYYY-MM-DD] lint | ...` 记录。
