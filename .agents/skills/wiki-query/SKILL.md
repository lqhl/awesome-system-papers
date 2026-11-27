---
name: wiki-query
description: Answer natural-language research questions by navigating wiki/index.md and wikilinks, falling back to markdowns/ when deep detail is needed, and filing valuable syntheses back into wiki/syntheses/. Triggers on /wiki-query or questions about papers in the wiki.
---

# wiki-query

通过遍历 `wiki/` 图谱回答研究问题，并将高价值的综合分析沉淀回 wiki。

## 步骤

1. **从索引出发**
   - 先读 `wiki/index.md` 和 `wiki/overview.md`，筛选出候选的 `concepts/`、`entities/`、`syntheses/` 与 `papers/`。
2. **沿图谱深读**
   - 读取相关 wiki 页并跟随 `[[wikilink]]` 追踪跨论文关联、假设与分歧。
   - 仅当问题涉及具体公式、实验配置或 wiki 未记录的细节时，回查对应 `markdowns/<dir>/<stem>/<stem>.md`。
   - 若相关论文尚未 ingest 到 `wiki/` 但在 `markdowns/` 中存在，明确告知用户并建议按需 `/wiki-ingest`。
3. **输出有据可查的回答**
   - 用清晰中文作答，所有论断均以 `[[wikilink]]` 标注出处，明确区分「已有证据」与「开放推测」。
4. **知识回写（Compounding）**
   - 如果本次回答形成了有长期价值的**系统对比、技术脉络梳理或专题综合**，向用户提议（或按用户要求直接）将其保存为 `wiki/syntheses/{Slug}.md`。
   - 若写入新页，同步更新 `wiki/index.md` 并在 `wiki/log.md` 顶部追加 `## [YYYY-MM-DD] query | {Slug}`。
