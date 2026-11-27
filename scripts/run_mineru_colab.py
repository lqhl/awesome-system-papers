#!/usr/bin/env python3
"""
使用 Google Colab GPU 运行 MinerU (pipeline 后端)，批量将 PDF 解析为 Markdown + 图片。

特性：
- 自动跳过本地已存在 `{output_dir}/{stem}/{stem}.md` 的 PDF（天然支持断点续跑）
- 支持三种输入模式：
  1. 单篇 PDF：    uv run scripts/run_mineru_colab.py papers/ai-infra/foo.pdf markdowns/ai-infra
  2. 单个目录：    uv run scripts/run_mineru_colab.py papers/osdi-2024 markdowns/osdi-2024 --gpu L4 -m txt
  3. 全仓补齐：    uv run scripts/run_mineru_colab.py --all --gpu L4 -m txt
- 分块上传与拉回：每完成一个 chunk 立即 rsync 回本地，断线不丢进度
- 成本防呆：try/finally 自动执行 `colab stop` 销毁远端 GPU 实例，杜绝闲置计费
"""

from __future__ import annotations

import argparse
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path

REMOTE_WORKER_SCRIPT = r'''#!/usr/bin/env python3
"""Colab 端执行脚本：调用 mineru pipeline 并整理输出为 {stem}/{stem}.md + images/。"""
import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path


def run_batch(input_dir: Path, output_dir: Path, method: str, formula: bool, table: bool, device: str) -> int:
    raw_dir = output_dir.parent / "raw_out"
    if raw_dir.exists():
        shutil.rmtree(raw_dir)
    raw_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    pdfs = sorted(p for p in input_dir.glob("*.pdf") if p.is_file())
    if not pdfs:
        print("[worker] No PDFs in input_dir", flush=True)
        return 0

    cmd = [
        "mineru",
        "-p", str(input_dir),
        "-o", str(raw_dir),
        "-b", "pipeline",
        "-m", method,
        "-d", device,
        "-f", str(formula).lower(),
        "-t", str(table).lower(),
    ]
    print(f"[worker] Running ({len(pdfs)} PDFs): {' '.join(cmd)}", flush=True)
    t0 = time.time()
    proc = subprocess.run(cmd, check=False)
    elapsed = time.time() - t0
    print(f"[worker] mineru exited {proc.returncode} in {elapsed:.1f}s", flush=True)

    ok = 0
    failed = []
    for pdf in pdfs:
        stem = pdf.stem
        # MinerU outputs to raw_dir/{stem}/{method}/{stem}.md (or auto/txt/ocr)
        cand_dirs = [raw_dir / stem / method, raw_dir / stem / "auto", raw_dir / stem / "txt", raw_dir / stem / "ocr"]
        src_dir = next((d for d in cand_dirs if (d / f"{stem}.md").is_file()), None)
        if src_dir is None:
            failed.append(stem)
            continue

        dst_dir = output_dir / stem
        if dst_dir.exists():
            shutil.rmtree(dst_dir)
        dst_dir.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src_dir / f"{stem}.md"), str(dst_dir / f"{stem}.md"))
        src_images = src_dir / "images"
        if src_images.is_dir():
            shutil.move(str(src_images), str(dst_dir / "images"))
        ok += 1

    shutil.rmtree(raw_dir, ignore_errors=True)
    print(f"[worker] Done: ok={ok}, failed={len(failed)}", flush=True)
    if failed:
        print(f"[worker] Failed stems: {', '.join(failed)}", flush=True)
    return 0 if ok > 0 or not failed else 1


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--input-dir", type=Path, required=True)
    p.add_argument("--output-dir", type=Path, required=True)
    p.add_argument("--method", default="txt")
    p.add_argument("--formula", type=lambda s: s.lower() == "true", default=True)
    p.add_argument("--table", type=lambda s: s.lower() == "true", default=True)
    p.add_argument("--device", default="cuda")
    args = p.parse_args()
    return run_batch(args.input_dir, args.output_dir, args.method, args.formula, args.table, args.device)


if __name__ == "__main__":
    sys.exit(main())
'''


def run_cmd(
    cmd: list[str],
    *,
    check: bool = True,
    capture: bool = False,
    retries: int = 1,
    backoff: float = 5.0,
) -> subprocess.CompletedProcess[str]:
    last_res: subprocess.CompletedProcess[str] | None = None
    for attempt in range(1, retries + 1):
        if capture:
            res = subprocess.run(cmd, check=False, text=True, capture_output=True)
        else:
            res = subprocess.run(cmd, check=False, text=True)
        last_res = res
        if res.returncode == 0 or attempt == retries:
            break
        wait = backoff * attempt
        print(f"[retry {attempt}/{retries - 1}] 命令退出码 {res.returncode}，{wait:.0f}s 后重试...", flush=True)
        time.sleep(wait)
    assert last_res is not None
    if check and last_res.returncode != 0:
        raise subprocess.CalledProcessError(last_res.returncode, cmd, last_res.stdout, last_res.stderr)
    return last_res


def colab_ssh(
    session: str,
    remote_cmd: str,
    *,
    check: bool = True,
    retries: int = 4,
) -> subprocess.CompletedProcess[str]:
    res = run_cmd(
        ["colab", "ssh", "-s", session, "--", "bash", "-lc", remote_cmd],
        check=check,
        retries=retries,
        backoff=6.0,
    )
    # Give Colab's SSH proxy a moment to release the slot before the next SSH/rsync call
    time.sleep(2.0)
    return res


def collect_pending(args: argparse.Namespace) -> list[tuple[Path, Path]]:
    """返回待解析列表 [(pdf_path, target_output_dir), ...]"""
    pairs: list[tuple[Path, Path]] = []
    if args.all:
        papers_root = Path("papers")
        md_root = Path("markdowns")
        for sub in sorted(p for p in papers_root.iterdir() if p.is_dir()):
            out_dir = md_root / sub.name
            for pdf in sorted(sub.glob("*.pdf")):
                if not (out_dir / pdf.stem / f"{pdf.stem}.md").is_file():
                    pairs.append((pdf, out_dir))
    else:
        if args.input_path is None or args.output_dir is None:
            raise SystemExit("错误：请指定 <input_path> <output_dir>，或使用 --all")
        inp = args.input_path
        out_dir = args.output_dir
        if inp.is_file():
            if not (out_dir / inp.stem / f"{inp.stem}.md").is_file():
                pairs.append((inp, out_dir))
        elif inp.is_dir():
            for pdf in sorted(inp.glob("*.pdf")):
                if not (out_dir / pdf.stem / f"{pdf.stem}.md").is_file():
                    pairs.append((pdf, out_dir))
        else:
            raise SystemExit(f"错误：找不到输入路径 {inp}")
    return pairs


def ensure_session(session: str, gpu: str, reuse: bool) -> bool:
    """确保 Colab session 运行。返回 True 表示本次新建了 session。"""
    if reuse:
        res = run_cmd(["colab", "status", "-s", session], check=False, capture=True)
        if res.returncode == 0:
            print(f"[colab] 复用已有 session: {session}", flush=True)
            return False
    print(f"[colab] 创建 GPU session: {session} (--gpu {gpu}) ...", flush=True)
    run_cmd(["colab", "new", "-s", session, "--gpu", gpu])
    return True


def setup_remote_env(session: str) -> None:
    """在 Colab 端安装 mineru 并上传 worker 脚本。"""
    print("[colab] 检查 GPU 并安装 MinerU (首次约 1–2 分钟)...", flush=True)
    setup_cmd = (
        "set -e; "
        "nvidia-smi --query-gpu=name,memory.total --format=csv,noheader; "
        "if ! command -v mineru >/dev/null 2>&1 || ! mineru --version 2>&1 | grep -q ' 3\\.'; then "
        "  pip install -q -U 'mineru[pipeline]<4'; "
        "fi; "
        "mineru --version || true; "
        "mkdir -p /content/work/in /content/work/out"
    )
    colab_ssh(session, setup_cmd)

    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as f:
        f.write(REMOTE_WORKER_SCRIPT)
        tmp_path = f.name
    try:
        run_cmd(["colab", "upload", "-s", session, tmp_path, "/content/mineru_worker.py"])
    finally:
        os.unlink(tmp_path)


def process_chunks(
    session: str,
    pending: list[tuple[Path, Path]],
    *,
    chunk_size: int,
    method: str,
    formula: bool,
    table: bool,
) -> tuple[int, int]:
    # 按输出目录分组，保证同目录集中处理与回传
    by_dir: dict[Path, list[Path]] = defaultdict(list)
    for pdf, out_dir in pending:
        by_dir[out_dir].append(pdf)

    total = len(pending)
    done_total = 0
    fail_total = 0
    t_start = time.time()

    for out_dir, pdfs in sorted(by_dir.items()):
        out_dir.mkdir(parents=True, exist_ok=True)
        for offset in range(0, len(pdfs), chunk_size):
            chunk = pdfs[offset : offset + chunk_size]
            chunk_label = f"{out_dir.name} [{offset + 1}..{offset + len(chunk)}/{len(pdfs)}]"
            print(f"\n=== 处理批次 {chunk_label} (总计 {done_total + fail_total}/{total}) ===", flush=True)

            # 1. 清空远端工作目录
            colab_ssh(session, "rm -rf /content/work/in/* /content/work/out/* /content/work/raw_out")

            # 2. 上传当前 chunk 的 PDF（先建立临时符号链接目录方便单次 rsync）
            with tempfile.TemporaryDirectory(prefix="mineru_stage_") as stage_dir:
                stage = Path(stage_dir)
                for pdf in chunk:
                    os.symlink(pdf.resolve(), stage / pdf.name)
                run_cmd(
                    [
                        "rsync", "-azL", "--info=stats1",
                        f"{stage}/",
                        f"colab-{session}:/content/work/in/",
                    ],
                    retries=5,
                    backoff=6.0,
                )
                time.sleep(2.0)

            # 3. 远端运行 MinerU GPU 解析
            worker_cmd = (
                f"python3 /content/mineru_worker.py "
                f"--input-dir /content/work/in "
                f"--output-dir /content/work/out "
                f"--method {shlex.quote(method)} "
                f"--formula {str(formula).lower()} "
                f"--table {str(table).lower()} "
                f"--device cuda"
            )
            colab_ssh(session, worker_cmd, check=False, retries=2)

            # 4. 拉回解析结果到本地 markdowns/<dir>/
            run_cmd(
                [
                    "rsync", "-az", "--info=stats1",
                    f"colab-{session}:/content/work/out/",
                    f"{out_dir}/",
                ],
                retries=5,
                backoff=6.0,
            )
            time.sleep(2.0)

            # 5. 核对本地产出
            chunk_ok = 0
            chunk_fail = []
            for pdf in chunk:
                if (out_dir / pdf.stem / f"{pdf.stem}.md").is_file():
                    chunk_ok += 1
                else:
                    chunk_fail.append(pdf.stem)
            done_total += chunk_ok
            fail_total += len(chunk_fail)

            elapsed = time.time() - t_start
            processed = done_total + fail_total
            avg = elapsed / processed if processed else 0
            eta = int(avg * (total - processed))
            print(
                f"[进度] 本批 ok={chunk_ok} fail={len(chunk_fail)} | "
                f"累计 done={done_total} fail={fail_total}/{total} | "
                f"均速 {avg:.1f}s/篇, 预计剩余 {eta // 60}m{eta % 60}s",
                flush=True,
            )
            if chunk_fail:
                print(f"[警告] 本批未产出 markdown: {', '.join(chunk_fail)}", flush=True)

    return done_total, fail_total


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("input_path", nargs="?", type=Path, help="单个 PDF 文件或含 PDF 的目录")
    parser.add_argument("output_dir", nargs="?", type=Path, help="输出目录，如 markdowns/osdi-2024")
    parser.add_argument("--all", action="store_true", help="扫描 papers/ 下所有目录，补齐全部未解析 PDF")
    parser.add_argument("--gpu", default="L4", choices=["T4", "L4", "A100", "H100"], help="Colab GPU 类型，默认 L4")
    parser.add_argument("-s", "--session", default="mineru", help="Colab session 名称，默认 mineru")
    parser.add_argument("-m", "--method", choices=["auto", "txt", "ocr"], default="txt", help="正文抽取方式，LaTeX 论文推荐 txt")
    parser.add_argument("--chunk-size", type=int, default=25, help="每批上传/解析/拉回的 PDF 数量，默认 25")
    parser.add_argument("--formula", action=argparse.BooleanOptionalAction, default=True, help="是否启用公式解析，GPU 上默认开启")
    parser.add_argument("--table", action=argparse.BooleanOptionalAction, default=True, help="是否启用表格解析，GPU 上默认开启")
    parser.add_argument("--reuse-session", action="store_true", help="若 session 已运行则直接复用")
    parser.add_argument("--keep-session", action="store_true", help="结束后保留 session 不关机（调试用，注意计费）")
    parser.add_argument("--dry-run", action="store_true", help="只列出待解析数量，不启动 Colab")
    args = parser.parse_args()

    if shutil.which("colab") is None:
        print("错误：未找到 colab CLI，请先安装 google-colab-cli", file=sys.stderr)
        return 2
    if shutil.which("rsync") is None:
        print("错误：未找到 rsync", file=sys.stderr)
        return 2

    pending = collect_pending(args)
    if not pending:
        print("所有目标 PDF 均已解析，无需启动 Colab。")
        return 0

    by_dir_counts: dict[str, int] = defaultdict(int)
    for _, out_dir in pending:
        by_dir_counts[str(out_dir)] += 1
    print(f"待解析 PDF 共 {len(pending)} 篇：")
    for d, cnt in sorted(by_dir_counts.items()):
        print(f"  - {d}: {cnt} 篇")

    if args.dry_run:
        return 0

    ensure_session(args.session, args.gpu, args.reuse_session)
    try:
        setup_remote_env(args.session)
        done, fail = process_chunks(
            args.session,
            pending,
            chunk_size=args.chunk_size,
            method=args.method,
            formula=args.formula,
            table=args.table,
        )
        print(f"\n全部完成：done={done}, fail={fail}")
        return 0 if fail == 0 else 1
    finally:
        if not args.keep_session:
            print(f"[colab] 正在关闭 session {args.session} ...", flush=True)
            run_cmd(["colab", "stop", "-s", args.session], check=False)
            run_cmd(["colab", "sessions"], check=False)


if __name__ == "__main__":
    sys.exit(main())
