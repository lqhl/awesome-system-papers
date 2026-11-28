# 论文下载脚本

这个文件夹包含用于下载会议论文的脚本。

## 脚本列表

### `download_usenix_papers.py`

通用的 USENIX 会议论文下载脚本，支持 OSDI, ATC, NSDI 等会议。

#### 使用方法

```bash
python3 download_usenix_papers.py <conference> <year> [output_dir]
```

#### 示例

```bash
# 下载 OSDI 2025 论文
python3 download_usenix_papers.py osdi 2025 osdi-2025

# 下载 ATC 2025 论文
python3 download_usenix_papers.py atc 2025 atc-2025

# 下载 NSDI 2025 论文
python3 download_usenix_papers.py nsdi 2025 nsdi-2025
```

#### 特性

- 自动从会议 technical sessions 页面提取所有论文
- 验证下载的文件是否为有效的 PDF
- 支持断点续传（已下载的论文会跳过）
- 自动过滤掉无效的下载（如 404 页面）
- 礼貌地添加延迟，避免对服务器造成压力

#### 输出

- 论文保存为 `{conference}{year}-{paper-id}.pdf`
- 下载完成后会显示统计信息

### `download_acm_papers.py`

从 ACM Digital Library 下载会议论文（SOSP，以及 2026 年起由 ACM SIGOPS 主办的 ATC）。ACM DL 有 Cloudflare 反爬，脚本用 Playwright 启动有头 Chromium 通过校验后批量下载开放获取 PDF。

#### 使用方法

```bash
CHROME_PATH=~/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome \
  uv run --with playwright scripts/download_acm_papers.py <proceedings_doi> <output_dir>
```

#### 示例

```bash
# 下载 ATC 2026 论文（proceedings DOI 10.1145/3828523）
CHROME_PATH=~/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome \
  uv run --with playwright scripts/download_acm_papers.py 10.1145/3828523 papers/atc-2026
```

#### 特性

- 遍历 proceedings 目录的所有 session（`?tocHeading=headingN`，目录懒加载），自动过滤 session summary podcast
- 复用持久化浏览器 profile（默认 `/tmp/acm-profile`），Cloudflare 校验只需过一次
- 跳过已存在的有效 PDF（断点续传），校验 `%PDF` 文件头与大小
- 输出文件名：`{proceedings_id}.{doi_suffix}.pdf`（如 `3828523.3857038.pdf`）

#### 环境变量

- `CHROME_PATH`：Chromium 可执行文件路径（默认用 Playwright 自带的）
- `ACM_PROFILE`：持久化 profile 目录（默认 `/tmp/acm-profile`）

## 注意事项

1. 请遵守 USENIX / ACM 的使用条款
2. 论文版权归作者所有
3. 下载的论文仅供个人学习研究使用
