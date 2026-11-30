#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["pyyaml"]
# ///
"""Structural linter for the LLM Wiki (`wiki/`).

Usage:
    uv run scripts/lint_wiki.py                  # full wiki check
    uv run scripts/lint_wiki.py --base HEAD~1    # also highlight issues in files changed since HEAD~1
    uv run scripts/lint_wiki.py --strict         # treat warnings (e.g. bolt-on sections) as errors
"""

from __future__ import annotations

import argparse
import glob
import os
import re
import subprocess
import sys
from collections import Counter, defaultdict

import yaml

REQ_FIELDS: dict[str, set[str]] = {
    "paper": {
        "type",
        "title",
        "full_title",
        "venue",
        "year",
        "source_pdf",
        "source_md",
        "tags",
        "updated",
    },
    "concept": {"type", "title", "aliases", "tags", "updated"},
    "entity": {"type", "title", "kind", "aliases", "tags", "updated"},
    "synthesis": {"type", "title", "kind", "tags", "updated"},
}

META_PAGES = {"index", "log"}
STALE_TOPIC_DIR_RE = re.compile(
    r"\b(?:papers|markdowns)/(?:ai-infra|agent-systems|finance|autoresearch|time-series)/"
)
BOLT_ON_RE = re.compile(
    r"^##\s+.*\b(OSDI|ATC|SOSP|NSDI|MLSys|EuroSys|ASPLOS|FAST|SIGCOMM)\s*20\d{2}\b",
    re.M,
)


def strip_code(text: str) -> str:
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    text = re.sub(r"`[^`]+`", "", text)
    return text


def extract_body_links(body: str) -> list[str]:
    clean = strip_code(body)
    links: list[str] = []
    for m in re.finditer(r"\[\[([^\]]+)\]\]", clean):
        raw = m.group(1)
        page = re.split(r"\\?\|", raw)[0].split("#")[0].strip()
        if page.endswith(".pdf") or page.endswith(".md"):
            continue
        links.append(page)
    return links


def get_added_links_since(base: str) -> dict[str, list[str]]:
    """Return {rel_path: [links on added lines since base]} including untracked wiki/*.md files."""
    added: dict[str, list[str]] = defaultdict(list)
    diff = subprocess.check_output(
        ["git", "diff", "-U0", base, "--", "wiki/"], text=True
    )
    cur_file: str | None = None
    buf: list[str] = []
    for line in diff.splitlines():
        if line.startswith("+++ b/"):
            if cur_file and buf:
                added[cur_file].extend(extract_body_links("\n".join(buf)))
            cur_file = line[6:].strip()
            buf = []
        elif line.startswith("+") and not line.startswith("+++"):
            buf.append(line[1:])
    if cur_file and buf:
        added[cur_file].extend(extract_body_links("\n".join(buf)))

    # Also include untracked wiki/*.md files
    untracked = subprocess.check_output(
        ["git", "ls-files", "--others", "--exclude-standard", "wiki/"], text=True
    )
    for rel in untracked.splitlines():
        rel = rel.strip()
        if rel.endswith(".md") and os.path.exists(rel):
            text = open(rel, encoding="utf-8").read()
            body = re.sub(r"^---\n.*?\n---\n", "", text, count=1, flags=re.S)
            added[rel].extend(extract_body_links(body))
    return added


def main() -> int:
    parser = argparse.ArgumentParser(description="Lint the LLM Wiki in wiki/")
    parser.add_argument(
        "--base",
        help="Only fail on dangling links inside files changed since this git ref (other checks still run full).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Fail on warnings (bolt-on venue sections, pre-existing dangling links, orphans).",
    )
    args = parser.parse_args()

    all_wiki = sorted(glob.glob("wiki/**/*.md", recursive=True))
    if not all_wiki:
        print("No markdown files found under wiki/", file=sys.stderr)
        return 1

    stems_list = [os.path.splitext(os.path.basename(f))[0] for f in all_wiki]
    stem_counts = Counter(stems_list)
    all_stems = {os.path.splitext(os.path.basename(f))[0]: f for f in all_wiki}

    raw_pdfs = {os.path.basename(p) for p in glob.glob("papers/**/*.pdf", recursive=True)}
    raw_mds = {os.path.basename(p) for p in glob.glob("markdowns/**/*.md", recursive=True)}

    added_links_by_file = get_added_links_since(args.base) if args.base else None

    errors: list[str] = []
    warnings: list[str] = []

    # 1. Duplicate stems
    for stem, cnt in stem_counts.items():
        if cnt > 1:
            errors.append(f"[duplicate-stem] '{stem}' appears {cnt} times")

    inlinks: dict[str, set[str]] = defaultdict(set)
    broken_by_file: dict[str, list[str]] = defaultdict(list)

    for path in all_wiki:
        rel = os.path.relpath(path, ".")
        stem = os.path.splitext(os.path.basename(path))[0]
        text = open(path, encoding="utf-8").read()

        # 2. Frontmatter
        fm = None
        body = text
        m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
        if m:
            fm_raw = m.group(1)
            body = text[m.end() :]
            for line in fm_raw.splitlines():
                if "[[" in line and not re.search(r'["\'].*\[\[.*\]\].*["\']', line):
                    errors.append(f"[unquoted-fm-link] {rel}: {line.strip()}")
            try:
                fm = yaml.safe_load(fm_raw)
            except Exception as exc:
                errors.append(f"[yaml-error] {rel}: {exc}")
        elif stem not in META_PAGES:
            errors.append(f"[missing-frontmatter] {rel}")

        if isinstance(fm, dict):
            page_type = fm.get("type")
            if page_type in REQ_FIELDS:
                missing = sorted(REQ_FIELDS[page_type] - set(fm.keys()))
                if missing:
                    errors.append(f"[missing-fields] {rel}: {missing}")
            if page_type == "paper":
                spdf = str(fm.get("source_pdf", ""))
                mpdf = re.search(r"\[\[([^\]]+)\]\]", spdf)
                pdf_name = mpdf.group(1) if mpdf else spdf
                if pdf_name and pdf_name not in raw_pdfs:
                    errors.append(f"[missing-source-pdf] {rel}: {spdf}")

                smd = str(fm.get("source_md", ""))
                mmd = re.search(r"\[\[([^\]]+)\]\]", smd)
                md_name = mmd.group(1) if mmd else os.path.basename(smd)
                if md_name and md_name not in raw_mds:
                    errors.append(f"[missing-source-md] {rel}: {smd}")

                if not re.search(r"^# .+", body, re.M):
                    errors.append(f"[missing-h1] {rel}")
                if "> **原题**" not in body[:800]:
                    warnings.append(f"[missing-orig-title] {rel}")

        # 3. Links & Graph
        is_nav_page = stem in META_PAGES or rel.startswith("wiki/catalog/")
        links = extract_body_links(body)
        for target in links:
            if target not in all_stems:
                broken_by_file[rel].append(target)
            elif not is_nav_page and target != stem:
                inlinks[target].add(stem)

        # 4. Line-level syntax checks
        body_clean = strip_code(body)
        for lineno, line in enumerate(body_clean.splitlines(), 1):
            # Unescaped | inside [[Page|Alias]] in tables
            if line.lstrip().startswith("|"):
                for lm in re.finditer(r"\[\[([^\]]+)\]\]", line):
                    inner = lm.group(1)
                    if "|" in inner and "\\|" not in inner:
                        errors.append(f"[unescaped-table-pipe] {rel}:{lineno}: {lm.group(0)}")

            # Paired single ~ (strikethrough hazard)
            if len(re.findall(r"~", line.replace("~~", ""))) >= 2:
                errors.append(f"[tilde-strikethrough] {rel}:{lineno}: {line.strip()[:80]}")

            # Unescaped currency $ trapping Chinese text in KaTeX math mode
            line_no_dd = re.sub(r"\$\$.*?\$\$", "", line).replace(r"\$", "")
            for dm in re.finditer(r"\$([^$\n]+)\$", line_no_dd):
                inner = dm.group(1)
                if re.search(r"[\u4e00-\u9fff]", inner) and r"\text{" not in inner:
                    errors.append(f"[katex-dollar-cn] {rel}:{lineno}: {dm.group(0)[:80]}")
                    break

        # 5. Structural drift: bolt-on venue sections in concepts/entities
        if rel.startswith(("wiki/concepts/", "wiki/entities/")):
            if BOLT_ON_RE.search(body):
                warnings.append(f"[bolt-on-venue-section] {rel}")

    # 6. Two-level index sync (wiki/index.md + wiki/catalog/*.md)
    index_path = "wiki/index.md"
    catalog_files = sorted(glob.glob("wiki/catalog/*.md"))
    if os.path.exists(index_path):
        index_links = set(extract_body_links(open(index_path, encoding="utf-8").read()))
        for extra in sorted(index_links - set(all_stems.keys())):
            errors.append(f"[index-dangling] {extra} in wiki/index.md does not exist")

        if catalog_files:
            # All catalog/, syntheses/, surveys/, and proposals/ pages must be reachable from wiki/index.md
            top_targets = {
                os.path.splitext(os.path.basename(f))[0]
                for f in (
                    catalog_files
                    + glob.glob("wiki/syntheses/*.md")
                    + glob.glob("wiki/surveys/*.md")
                    + glob.glob("wiki/proposals/*.md")
                )
            }
            for missing in sorted(top_targets - index_links):
                errors.append(f"[index-missing] {missing} not linked from wiki/index.md")

            # All papers/, concepts/, entities/ pages must be listed in wiki/catalog/*.md (and not duplicated)
            catalog_links: set[str] = set()
            paper_catalog_seen: dict[str, list[str]] = defaultdict(list)
            paper_stems = {
                os.path.splitext(os.path.basename(f))[0] for f in glob.glob("wiki/papers/*.md")
            }
            for cf in catalog_files:
                cf_rel = os.path.relpath(cf, ".")
                c_links = set(extract_body_links(open(cf, encoding="utf-8").read()))
                catalog_links |= c_links
                for p in sorted(c_links & paper_stems):
                    paper_catalog_seen[p].append(cf_rel)
                for extra in sorted(c_links - set(all_stems.keys())):
                    errors.append(f"[catalog-dangling] {extra} in {cf_rel} does not exist")
            for p, cfs in sorted(paper_catalog_seen.items()):
                if len(cfs) > 1:
                    errors.append(f"[catalog-duplicate] {p} listed in multiple catalogs: {cfs}")
            detail_targets = {
                os.path.splitext(os.path.basename(f))[0]
                for f in (
                    glob.glob("wiki/papers/*.md")
                    + glob.glob("wiki/concepts/*.md")
                    + glob.glob("wiki/entities/*.md")
                )
            }
            for missing in sorted(detail_targets - catalog_links):
                errors.append(f"[catalog-missing] {missing} not listed in wiki/catalog/*.md")

            # Stale retired raw topic directory paths in syntheses/ & surveys/
            for sf in glob.glob("wiki/syntheses/*.md") + glob.glob("wiki/surveys/*.md"):
                s_text = open(sf, encoding="utf-8").read()
                m_stale = STALE_TOPIC_DIR_RE.search(s_text)
                if m_stale:
                    errors.append(
                        f"[stale-raw-path] {os.path.relpath(sf, '.')}: found retired dir '{m_stale.group(0)}'"
                    )
        else:
            content_stems = {s for s in all_stems if s not in META_PAGES}
            for missing in sorted(content_stems - index_links):
                errors.append(f"[index-missing] {missing} not listed in wiki/index.md")

    # 7. Orphans (0 inlinks excluding index/log/catalog)
    for stem in sorted(all_stems):
        if stem in META_PAGES or os.path.relpath(all_stems[stem], ".").startswith("wiki/catalog/"):
            continue
        if len(inlinks[stem]) == 0:
            warnings.append(f"[orphan-page] {all_stems[stem]} has 0 inlinks")

    # 8. Classify broken links
    for rel, targets in sorted(broken_by_file.items()):
        uniq = sorted(set(targets))
        if added_links_by_file is not None:
            new_bad = sorted(
                {t for t in added_links_by_file.get(rel, []) if t not in all_stems}
            )
            old_bad = sorted(set(uniq) - set(new_bad))
            if new_bad:
                errors.append(
                    f"[new-dangling-link] {rel} -> {', '.join(new_bad[:8])}"
                    + (f" (+{len(new_bad) - 8} more)" if len(new_bad) > 8 else "")
                )
            if old_bad:
                warnings.append(
                    f"[dangling-link] {rel} -> {', '.join(old_bad[:8])}"
                    + (f" (+{len(old_bad) - 8} more)" if len(old_bad) > 8 else "")
                )
        else:
            msg = f"[dangling-link] {rel} -> {', '.join(uniq[:8])}" + (
                f" (+{len(uniq) - 8} more)" if len(uniq) > 8 else ""
            )
            if args.strict:
                errors.append(msg)
            else:
                warnings.append(msg)

    print(f"Scanned {len(all_wiki)} wiki pages: {len(errors)} error(s), {len(warnings)} warning(s).")
    if errors:
        print("\n=== ERRORS ===")
        for e in errors[:50]:
            print(" ", e)
        if len(errors) > 50:
            print(f"  ... and {len(errors) - 50} more errors")
    if warnings:
        print("\n=== WARNINGS (showing up to 30) ===")
        for w in warnings[:30]:
            print(" ", w)
        if len(warnings) > 30:
            print(f"  ... and {len(warnings) - 30} more warnings")

    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
