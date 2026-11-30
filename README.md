# awesome-system-papers

系统领域顶会论文收藏库 + Colab GPU MinerU 解析 + 基于 **LLM Wiki** 原则构建的跨论文知识库。

**[GitHub](https://github.com/lqhl/awesome-system-papers)** · **[在线 Wiki](https://papers.lqhl.me)** · **[Wiki 目录](wiki/index.md)**

---

## 架构概览（LLM Wiki 三层模型）

```text
papers/  ──Colab MinerU──▶  markdowns/  ──Agent (.agents/skills)──▶  wiki/  ──Quartz──▶  在线站点
  PDF (Raw)                 md + 图片 (Raw)                        综合层 (Wiki)
```

1. **Raw Sources（不可变）**：`papers/` 存放系统领域顶会（`{conf}-{year}/`）、经典基座（`foundation/`）与非会议精选（扁平目录 `curated/`）PDF，`markdowns/` 存放 MinerU 解析后的 Markdown 与图片，供 Agent 低 token、高精度阅读。
2. **The Wiki（LLM 全权维护）**：`wiki/` 是唯一的综合层，包含首页 `index.md`、`log.md`、`catalog/` 分层索引，以及 `papers/`、`concepts/`、`entities/`、`syntheses/`（会议综述）、`surveys/`（专题综述）、`proposals/`（研究提案）。多标签专题分类与跨论文演进完全在 `wiki/` 层承载，不依赖 Raw 目录树。
3. **The Schema**：[AGENTS.md](AGENTS.md) 与 [`.agents/skills/`](.agents/skills/) 定义极简的目录约定和三步核心工作流：
   - **`wiki-ingest`**：读入论文并复利更新知识图谱
   - **`wiki-query`**：基于 `index.md` 与 wikilink 图谱回答问题并回写高质量综合
   - **`wiki-lint`**：定期检查断链、孤儿页、观点冲突与知识缺口

---

## 工具链

Python 依赖使用 [uv](https://docs.astral.sh/uv/) 管理。

```bash
# 下载会议论文
uv run scripts/download_usenix_papers.py osdi 2025 papers/osdi-2025
uv run scripts/download_mlsys_papers.py 2026
uv run scripts/download_sosp_papers.py 2025
# ACM DL（SOSP / ATC 2026 及以后的 ATC 由 ACM SIGOPS 主办）：按 proceedings DOI 下载
CHROME_PATH=~/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome \
  uv run --with playwright scripts/download_acm_papers.py 10.1145/3828523 papers/atc-2026

# 通过 Google Colab GPU 运行 MinerU 解析 PDF → Markdown（自动跳过已解析文件并自动关机）
uv run scripts/run_mineru_colab.py papers/osdi-2024 markdowns/osdi-2024 --gpu L4 -m txt
```

---

## 本地预览（Quartz v4）

```bash
cd quartz
npm install
npx quartz build --serve -d ../wiki
```

详细约定与工作流见 [AGENTS.md](AGENTS.md)。

---

## 免责声明

论文 PDF 版权归各会议/出版社所有，本仓库仅供学习研究使用，请遵守相应使用条款。
