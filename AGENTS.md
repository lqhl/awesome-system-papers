# awesome-system-papers

系统领域顶会论文收藏库 + Colab GPU MinerU 解析 + **LLM Wiki** 知识库。

---

## 核心架构（LLM Wiki 三层模型）

```text
papers/  ──Colab MinerU──▶  markdowns/  ──Agent (.agents/skills)──▶  wiki/  ──Quartz──▶  静态站点
  PDF (Raw)                 md + 图片 (Raw)                        综合层 (Wiki)
```

| 层 | 目录 / 文件 | 角色 | 谁维护 | 是否可变 |
|---|---|---|---|---|
| **Raw Sources** | `papers/`, `markdowns/` | 论文 PDF 与 MinerU 解析后的 Markdown + 图片 | 下载脚本 / Colab MinerU | **不可变**（Agent 只读） |
| **The Wiki** | `wiki/` | 跨论文笔记、概念、实体、综述与对比 | Agent（通过 `.agents/skills/`） | **持续演化** |
| **The Schema** | `AGENTS.md`, `.agents/skills/` | 结构约定、命名规则与工作流 | 人与 Agent 共同演化 | 按需精简更新 |

### 设计原则
1. **复利式综合，而非批量摘要堆砌**：`papers/` 与 `markdowns/` 作为全量原始语料库随时待命；`wiki/` 按研究兴趣渐进式 ingest。每次读入一篇论文，不只新建论文页，还要同步更新相关的概念页、实体页与全局概览。
2. **探索结果回写 Wiki**：有价值的问答、跨论文对比和趋势分析，沉淀到 `wiki/syntheses/`，避免知识流失在对话历史中。
3. **语义与结构并重的 Lint**：定期巡检断链、孤立页、跨论文观点冲突与过时结论。
4. **不引入外部向量检索/复杂脚本**：依靠 `wiki/index.md` + Obsidian wikilink 图谱 + Agent 直接阅读完成导航与综合。
5. **自我演化与保持简洁**：根据实践、复盘与踩坑经验，主动调整 `AGENTS.md` 与 `.agents/skills/`，但始终保持简洁高信噪比，用通用原则替代冗长特例，防止规则膨胀。

---

## Wiki 目录与结构

```text
wiki/
├── index.md        # 首页 = 领域高层概览 + 一级导航（永远保持一屏极简；Query 必先读此文件）
├── log.md          # 追加式时间线（倒序，最新在上；记录 ingest / query / lint）
├── catalog/        # 二级全量索引（按会议/类型分文件，避免首页与单文件膨胀）
│   ├── Concepts-Index.md
│   ├── Entities-Index.md
│   ├── Curated-Index.md      # 非会议 curated/ 与 foundation/ 已入库论文索引（首次写入时建页）
│   └── {Conf}-{Year}-Index.md
├── papers/         # 单篇论文笔记：{Name}-{Conf}{Year}.md（如 vLLM-SOSP23.md）
├── concepts/       # 跨论文机制/技术：{Concept}.md（如 KV-Cache.md、MoE.md）
├── entities/       # 系统/框架/Benchmark：{Entity}.md（如 vLLM.md、SGLang.md）
├── syntheses/      # 会议全景综述与高价值 Query 对比沉淀：{Slug}.md
├── surveys/        # 跨会议/curated 纵向领域专题综述：{Topic}-Survey.md
└── proposals/      # 个人/团队研究路线与系统设计提案：{Slug}.md
```

### 命名与链接约定
- **全局唯一文件名**：Obsidian / Quartz 按文件名解析 wikilink，与子目录无关。使用 PascalCase 或 kebab-case，保持专有名词原大小写（如 `vLLM`），不用空格或中文做文件名。
- **Paper 命名优先级**：系统名 → 方法名 → `Author-Topic`，后缀为两位年份会议缩写（如 `OSDI25`、`SOSP25`、`MLSys26`、`arXiv25`）。
- **内部链接一律用 wikilink**：`[[Page]]` 或 `[[Page|显示文字]]`，不写路径、不带 `.md` 后缀；链接 PDF 保留 `.pdf`（如 `[[osdi25-gao.pdf]]`）。**只链接 `wiki/` 中已存在或本次新建的页面**；未建页的外部系统/基线用普通文本或行内代码，不加 `[[]]`。
- **YAML frontmatter 中的 wikilink 必须加双引号**：如 `source_pdf: "[[osdi25-gao.pdf]]"`、`related: ["[[KV-Cache]]"]`。
- **Markdown 表格中的 wikilink 别名必须转义 `|`** ：写成 `[[Page\|显示]]`。
- **避免 `~` 表示约数**：成对 `~` 会被渲染成删除线，改用「约 10–20」。
- **避免裸写货币符号 `$`**：同一行出现两个 `$` 会被 Quartz/KaTeX 解析为行内数学公式并破坏中文渲染，金额统一改用 `USD`（如 `USD 3/GB`）或「美元」。
- **Deprecated 页面规范**：标注 `status: deprecated` 时，frontmatter `title`（加双引号）与 H1 同步加 `[Deprecated]` 前缀（Quartz 侧边栏读 frontmatter `title`）、`tags` 加入 `deprecated`、H1 下方用 `> [!WARNING]` 写明暂缓原因与重启条件，并同步更新 `index.md` 与父级路线图状态。

### 极简 Frontmatter

| 类型 | 必填字段 |
|---|---|
| `paper` | `type, title, full_title, venue, year, source_pdf, source_md, tags, updated` |
| `concept` | `type, title, aliases, tags, updated` |
| `entity` | `type, title, kind, aliases, tags, updated` |
| `synthesis` | `type, title, kind, tags, updated` |

### 写作风格
- 正文以中文为主；系统名、模型名、benchmark、指标、API 保留英文。
- 论文页 H1 用中文译名，下方保留 `> **原题**：{full_title}`。
- 提炼**核心问题、关键洞察、机制设计、核心证据、隐含假设与局限**，不逐段复读原文；细节定位到 `§3.2`、`图 4`、`表 2`，深查回 `markdowns/` 或原 PDF。
- 研究提案（`proposals/`）须痛点驱动、正面纳入社区最强基线并设 Phase 0 真机 Go/No-Go 止损线，避免 Gap-driven 堆砌与未经 Profiling 证实的重型跨层设计。

### Log 格式（`wiki/log.md`）

倒序追加，固定标题格式便于检索（`grep "^## \[" wiki/log.md`）：

```markdown
## [YYYY-MM-DD] ingest | vLLM-SOSP23
- 新建 [[vLLM-SOSP23]]，更新 [[KV-Cache]]、[[vLLM]] 与 [[index]]
```

操作类型仅用三类：`ingest`、`query`、`lint`。

---

## 核心工作流（`.agents/skills/`）

| Skill | 触发方式 | 职责 |
|---|---|---|
| `wiki-ingest` | `/wiki-ingest <pdf或md路径>` | 读入论文（缺 md 时先调 Colab MinerU）→ 写论文页 → 联动更新 `concepts/`、`entities/` → 更新 `catalog/` 对应索引、按需更新首页 `index.md` 与 `log.md` |
| `wiki-query` | `/wiki-query <问题>` | 两级路由：先读首页 `index.md` → 按需读 `catalog/` 对应索引 → 沿 wikilink 深读 → 必要时回查 `markdowns/` → 回答并将有价值的对比/分析沉淀到 `syntheses/`（专题综述横跨 `curated/`、`foundation/` 与各会议论文，不绑定单一物理目录） |
| `wiki-lint` | `/wiki-lint` | 检查断链、frontmatter、孤儿页、跨论文矛盾、过时论断及待建概念页，并记录 `log.md` |

---

## Raw Layer 工具链

Python 依赖统一用 `uv` 管理。

### 1. 论文下载与 Raw 层组织（`papers/` & `markdowns/`）

Raw 层物理目录只分三类，**不做多主题分目录**（避免跨界论文单归属纠结与未来搬家；所有多标签专题视图完全由 `wiki/` 层承载）：

| Raw 目录 | 存放内容 | 命名规范 |
|---|---|---|
| `papers/{conf}-{year}/` | 整届顶会论文（OSDI / SOSP / ATC / NSDI / MLSys / FAST） | 保留下载脚本原始文件名，不重命名 |
| `papers/foundation/` | 跨方向经典奠基论文（如 Attention / FlashAttention / PagedAttention） | `{prefix}{year}-{firstauthor}-{keyword}.pdf` |
| `papers/curated/` | 其余所有非会议精选论文（arXiv / 期刊 / 其他会议 / 技术报告） | `{prefix}{year}-{firstauthor}-{keyword}.pdf`（禁用裸 arXiv ID） |

```bash
uv run scripts/download_usenix_papers.py osdi 2025 papers/osdi-2025
uv run scripts/download_mlsys_papers.py 2026
uv run scripts/download_sosp_papers.py 2025
```

**新增非会议论文**：放入 `papers/curated/{prefix}{year}-{firstauthor}-{keyword}.pdf` 前，先核对是否已存在于某会议目录或 `foundation/`；随后一条命令增量解析：`uv run scripts/run_mineru_colab.py papers/curated markdowns/curated --gpu T4 -m txt`（自动跳过已有 markdown）。

**整届新会议入库时的去重与预印本升级（Camera-Ready Wins）**：当新会议整届下载解析完成后，必须按标准化标题交叉扫描 `markdowns/curated/` 与新会议目录；若发现同篇论文（含早期 arXiv 预印本后中会议正式版）：
1. **Raw 层**：保留会议目录中的正式版，`git rm` 删除 `papers/curated/` 与 `markdowns/curated/` 中的旧副本；
2. **Wiki 层**：若已有 `wiki/papers/` 笔记，更新其 `venue`/`year`/`source_pdf`/`source_md`（必要时将文件名从 `*-arXivYY` 升级为 `*-ConfYY` 并全局更新 wikilink），补充正式版新增实验/结论，将目录条目从 `Curated-Index.md` 迁至 `{Conf}-{Year}-Index.md`；若仅在 `syntheses/` 提及，同步更新引用路径或升级为 `[[wikilink]]`。

ACM Digital Library 托管的会议（SOSP，以及 2026 年起由 ACM SIGOPS 接手的 ATC）用 `scripts/download_acm_papers.py`：

```bash
CHROME_PATH=~/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome \
  uv run --with playwright scripts/download_acm_papers.py 10.1145/3828523 papers/atc-2026
```

- ACM DL 有 Cloudflare 校验，`curl` / 无头浏览器都是 403；脚本用有头 Chromium + 持久化 profile（`${ACM_PROFILE:-/tmp/acm-profile}`）过校验后，用同一浏览器上下文拉 PDF。
- 第一个参数是 proceedings DOI（`10.1145/3828523` 或 proceedings URL 都可），文件名沿用 SOSP 风格的 `{proceedings_id}.{doi_suffix}.pdf`。
- ATC 2026 起不再有 usenix.org 页面，官网为 `https://atc.sigops.org/<year>/`。

### 2. Colab GPU MinerU 解析（`scripts/run_mineru_colab.py`）

PDF 不在本地跑 MinerU，统一通过 `colab` CLI 在 Google Colab GPU 上解析，并自动拉回 `markdowns/`、结束后自动销毁远端运行时：

```bash
# 解析整个目录（自动跳过已有 markdown）
uv run scripts/run_mineru_colab.py papers/osdi-2024 markdowns/osdi-2024 --gpu L4 -m txt

# 解析单篇新 PDF
uv run scripts/run_mineru_colab.py papers/curated/arxiv26-xxx.pdf markdowns/curated --gpu T4 -m txt
```

- LaTeX 矢量 PDF 推荐 `-m txt`（更快更准）；扫描件用 `-m ocr` 或 `-m auto`。
- 脚本默认使用 `try/finally` 自动执行 `colab stop`，避免闲置消耗 Compute Units。

---

## 公开发布（Quartz v4）

`wiki/` 可通过 `quartz/` 构建为静态站点：

```bash
cd quartz && npx quartz build --serve -d ../wiki
```
