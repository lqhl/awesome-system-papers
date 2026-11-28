#!/usr/bin/env python3
"""
下载 ACM Digital Library 会议论文 PDF 的脚本（如 SIGOPS ATC / SOSP）。

ACM DL 有 Cloudflare 反爬，直接 curl 会 403。脚本用 Playwright 启动真实浏览器
（带持久化 profile，可复用已通过的 Cloudflare 验证）抓 proceedings 目录，再逐篇下载
开放获取的 PDF。

使用方法:
    uv run --with playwright scripts/download_acm_papers.py <proceedings_doi> <output_dir>

示例:
    uv run --with playwright scripts/download_acm_papers.py 10.1145/3828523 papers/atc-2026

环境变量:
    CHROME_PATH   指定 Chromium 可执行文件（默认用 Playwright 自带的）
    ACM_PROFILE   Playwright 持久化 profile 目录（默认 /tmp/acm-profile）
"""

import os
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

MIN_PDF_SIZE = 50000
PROFILE_DIR = os.environ.get("ACM_PROFILE", "/tmp/acm-profile")


def launch(p):
    kwargs = dict(
        headless=False,  # 有头模式才能通过 Cloudflare 校验
        ignore_default_args=["--enable-automation"],
        args=["--disable-blink-features=AutomationControlled", "--no-sandbox"],
        locale="en-US",
    )
    if os.environ.get("CHROME_PATH"):
        kwargs["executable_path"] = os.environ["CHROME_PATH"]
    ctx = p.chromium.launch_persistent_context(PROFILE_DIR, **kwargs)
    ctx.add_init_script(
        "Object.defineProperty(navigator,'webdriver',{get:()=>undefined});"
        "Object.defineProperty(navigator,'languages',{get:()=>['en-US','en']});"
    )
    return ctx


def wait_ready(page):
    """等待 Cloudflare 校验页面过去。"""
    for _ in range(12):
        time.sleep(3)
        if "Just a moment" not in page.title():
            return True
    return False


def collect_papers(page, proceedings_doi: str) -> list:
    """遍历 proceedings 目录的每个 session，收集论文标题、DOI、作者。"""
    page.goto(
        f"https://dl.acm.org/doi/proceedings/{proceedings_doi}",
        wait_until="domcontentloaded",
        timeout=90000,
    )
    wait_ready(page)
    headings = page.eval_on_selector_all(
        'a[id^="heading"]', "els => els.map(e => e.getAttribute('href'))"
    )
    print(f"Found {len(headings)} sessions")

    papers, seen = [], set()
    for href in headings:
        page.goto("https://dl.acm.org" + href, wait_until="domcontentloaded", timeout=90000)
        wait_ready(page)
        items = page.evaluate(
            """() => [...document.querySelectorAll('.issue-item')].map(r => ({
                 title: r.querySelector('.issue-item__title a')?.innerText.trim(),
                 href: r.querySelector('.issue-item__title a')?.getAttribute('href'),
                 authors: [...r.querySelectorAll('.loa')].map(x => x.innerText.trim()).join('; '),
               }))"""
        )
        for it in items:
            m = re.search(r"/doi/(10\.\d{4,}/[^/?#]+)", it["href"] or "")
            if not m or not m.group(1).startswith(proceedings_doi):
                continue  # 跳过 session summary podcast 等非论文条目
            doi = m.group(1)
            if doi in seen:
                continue
            seen.add(doi)
            papers.append({"title": it["title"], "doi": doi, "authors": it["authors"]})
        print(f"  {href.split('=')[-1]}: {len(items)} entries, {len(papers)} papers so far")
    return papers


def download(ctx, page, paper: dict, output_dir: Path) -> bool:
    filename = output_dir / (paper["doi"].split("/", 1)[1] + ".pdf")
    if filename.exists() and filename.stat().st_size > MIN_PDF_SIZE:
        print(f"[SKIP] {filename.name}")
        return True

    resp = ctx.request.get(
        f"https://dl.acm.org/doi/pdf/{paper['doi']}?download=true", timeout=120000
    )
    data = resp.body()
    if resp.status != 200 or not data.startswith(b"%PDF") or len(data) < MIN_PDF_SIZE:
        print(f"[FAILED] {filename.name} ({resp.status}, {len(data)} bytes)")
        return False

    filename.write_bytes(data)
    print(f"[OK] {filename.name} ({len(data)//1024}KB) {paper['title'][:60]}")
    return True


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)

    # 允许传 "10.1145/3828523" 或完整的 proceedings URL
    proceedings_doi = sys.argv[1].rstrip("/").split("proceedings/")[-1]
    output_dir = Path(sys.argv[2])
    output_dir.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        ctx = launch(p)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        papers = collect_papers(page, proceedings_doi)
        print("-" * 60)
        print(f"Downloading {len(papers)} papers to {output_dir}")

        ok = 0
        failed = []
        for i, paper in enumerate(papers, 1):
            print(f"[{i}/{len(papers)}] ", end="")
            if download(ctx, page, paper, output_dir):
                ok += 1
            else:
                failed.append(paper)
            time.sleep(0.3)
        ctx.close()

    print("-" * 60)
    print(f"Success: {ok}/{len(papers)}")
    if failed:
        print("Failed:")
        for f in failed:
            print(f"  - {f['doi']}  {f['title']}")


if __name__ == "__main__":
    main()
