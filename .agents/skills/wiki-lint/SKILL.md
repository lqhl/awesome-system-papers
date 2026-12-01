---
name: wiki-lint
description: Health-check the LLM Wiki for both structural integrity (broken links, frontmatter, index sync, orphan pages) and semantic quality (contradictions across papers, stale claims, missing concepts/entities, knowledge gaps). Triggers on /wiki-lint or requests to audit the wiki.
---

# wiki-lint

对 `wiki/` 执行结构与语义双重巡检，保持知识库长期高信噪比。

## 检查项

### 1. 结构健康（先跑脚本，再做命令复核）
先执行自动化脚本获取确定性结构报告：
```bash
uv run scripts/lint_wiki.py
```
脚本自动覆盖以下检查项：
- **断链检查**：所有 `[[Page]]` 目标是否存在（排除 `papers/` 中的 `.pdf` 与 `markdowns/` 中的 raw 链接）；区分新增断链与历史存量。
- **语法与渲染检查**：frontmatter 里的 wikilink 是否用双引号包裹；Markdown 表格内的别名是否转义为 `\|`；正文是否误用成对 `~` 导致删除线；是否裸写多个 `$` 货币符号导致中文落入 Quartz/KaTeX 数学模式。
- **原始来源与索引同步**：`source_pdf` / `source_md` 指向的原始文件是否存在；`papers/`、`concepts/`、`entities/` 下所有内容页是否均已收录在 `wiki/catalog/` 对应索引页中且无重复收录；所有 `catalog/`、`syntheses/`、`surveys/` 与 `proposals/` 页面均可从首页 `wiki/index.md` 直达；`syntheses/` 与 `surveys/` 无残留已退役的旧专题目录路径。
- **孤立页**：既无入链也无出链的页面（排除 `index.md`、`log.md` 与 `catalog/`）。

以下三项由 Agent 通过脚本/命令辅助复核：
- **Raw 层重复与预印本升级检查**：按标准化标题比对 `markdowns/curated/` 与各 `markdowns/{conf}-{year}/` 目录，检查是否存在已在后续会议中正式发表的 arXiv 预印本或重复 PDF（遵循 Camera-Ready Wins 原则提示清理并升级对应 wiki 页）。
- **统计闭环**：会议/专题综述页各方向标注篇数与实际引用篇数是否一致、`log.md` 记录的新增/更新数量是否与 git 变更一致。
- **Deprecated 状态一致性**：检查 `status: deprecated` 页面是否同步具备 `title: "[Deprecated] ..."`、`tags` 含 `deprecated`、`> [!WARNING]` 原因说明，以及 `index.md` 与父级路线图状态是否同步。

### 2. 语义健康（LLM 核心价值）
- **跨论文矛盾**：不同论文或概念页之间是否存在未说明的结论冲突。
- **跨论文描述一致性**：抽查论文页「关联脉络」中对其他 `[[Paper]]` 的括号简介，是否与目标论文页的实际主题一致（防止批量并行 ingest 时望文生义）。
- **结构腐化与导语失步**：检查 `concepts/` 与 `entities/` 是否出现按会议/年份外挂的 `## <Conf> <Year>` 独立补丁小节，以及段首总括数字（如「五大瓶颈」「五个层面」）是否与下方实际条目数一致。
- **过时论断**：旧页中的判断或局限是否已被后续读入的新论文打破或修正。
- **概念/实体提升**：是否有多个论文页反复提及但尚未独立成页的关键概念或系统。
- **知识缺口**：结合 `markdowns/` 中已解析但尚未 ingest 的论文，提出 2–5 篇最值得优先补读的建议。

## 输出与修复
- 默认输出清晰的巡检报告（按「阻断问题 / 语义建议 / 待补读建议」分级）。
- 经用户确认后（或显式要求修复时），直接修复结构问题与过时陈述，并在 `wiki/log.md` 顶部追加 `## [YYYY-MM-DD] lint | ...` 记录。
