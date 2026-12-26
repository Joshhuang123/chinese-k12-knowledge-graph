#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
拉回已移出 main 的静态资源：**人教教材原页图 `data/pages/`** 与 **讲解视频 `video/`**。

为什么移出 main（2026-12-26 仓库瘦身）
--------------------------------------
`video/` 142 MB + `data/pages/` 86.5 MB + 构建中间产物 `src/lesson_video/work/`
曾经都躺在 main 的 git 里，clone 一次 700 MB，CI 也要跟着下。
这些是**纯静态资源**，站点运行需要它们，开发时按需拉回即可：

* 线上（GitHub Pages）从 `gh-pages` 分支发 —— 视频 7,628 个文件 + 页图 1,197 张都在那儿
* 本地 / CI 用**这个脚本**从线上原路径拉回（可重复跑，已存在且非空就跳过）

manifest 从 main 里仍在的两个索引现读（不额外维护清单）：
  · `data/page-images-rjb.js`  → 1,197 个 `data/pages/…/*.webp`（与 main 里的原图逐字节一致）
  · `data/learn-videos.json`   → 43 条视频的 mp4 + 封面 jpg（86 个文件）
    ⚠️ gh-pages 上的 video 是**线上压缩版**（每条 mp4 约 170–210 KB / 封面 7–100 KB，
    跟线上播放的是同一份）；main 历史里原来的原始成片是 2–4 MB/条 ——
    本地校验 / 测试用压缩版就够，要原始画质从 git 历史里取。

用法：
    python3 src/fetch_assets.py --all        # 页图 + 视频（约 95 MB：页图 86.5 + 线上压缩视频 8.4）
    python3 src/fetch_assets.py --pages      # 只拉页图（约 86 MB）
    python3 src/fetch_assets.py --video      # 只拉视频（约 8 MB，gh-pages 上的线上压缩版）
    python3 src/fetch_assets.py --all --dry-run      # 只看要下什么，不联网
    python3 src/fetch_assets.py --all --base <url>   # 换源（默认 GitHub Pages）
零依赖（urllib 标准库），默认 12 线程并发；失败自动回退 raw.githubusercontent.com 的 gh-pages。
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import pathlib
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = pathlib.Path(__file__).resolve().parent.parent
DEFAULT_BASE = "https://joshhuang123.github.io/chinese-k12-knowledge-graph"
RAW_BASE = "https://raw.githubusercontent.com/Joshhuang123/chinese-k12-knowledge-graph/gh-pages"


def page_paths():
    """从 page-images-rjb.js（页面真正加载的那份索引）读出全部页图相对路径。"""
    p = BASE / "data" / "page-images-rjb.js"
    if not p.exists():
        p = BASE / "data" / "page-images-rjb.json"
    txt = p.read_text(encoding="utf-8")
    if p.suffix == ".js":
        txt = txt.split("=", 1)[1].strip().rstrip(";")
    idx = json.loads(txt)
    out = set()
    for m in idx.values():
        if isinstance(m, dict):
            for rel in m.values():
                if isinstance(rel, str) and rel:
                    out.add(rel)
    return sorted(out)


def video_paths():
    p = BASE / "data" / "learn-videos.json"
    if not p.exists():
        return []
    v = json.loads(p.read_text(encoding="utf-8"))
    out = set()
    for e in v.values():
        if not isinstance(e, dict):
            continue
        for k in ("mp4", "poster"):
            rel = e.get(k)
            if isinstance(rel, str) and rel:
                out.add(rel)
    return sorted(out)


def _get(url: str, timeout: int = 40) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "kg-fetch-assets/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _fetch_one(rel: str, bases, dst_root: pathlib.Path, force: bool):
    dst = dst_root / rel
    if dst.exists() and dst.stat().st_size > 0 and not force:
        return ("skip", rel, dst.stat().st_size)
    dst.parent.mkdir(parents=True, exist_ok=True)
    quoted = urllib.parse.quote(rel, safe="/")
    err = None
    for base in bases:
        for attempt in (1, 2):
            try:
                data = _get(f"{base.rstrip('/')}/{quoted}")
                if not data:
                    raise ValueError("空响应")
                tmp = dst.with_name(dst.name + ".part")
                tmp.write_bytes(data)
                tmp.replace(dst)
                return ("fetch", rel, len(data))
            except Exception as e:  # noqa: BLE001
                err = e
                time.sleep(0.3 * attempt)
    return ("fail", rel, str(err))


def main() -> int:
    ap = argparse.ArgumentParser(description="拉回已移出 main 的静态资源（页图 / 视频）")
    ap.add_argument("--all", action="store_true", help="页图 + 视频")
    ap.add_argument("--pages", action="store_true", help="只拉 data/pages/（人教原页图）")
    ap.add_argument("--video", action="store_true", help="只拉 video/（讲解视频 + 封面）")
    ap.add_argument("--base", default=DEFAULT_BASE, help="来源站点基址")
    ap.add_argument("--jobs", type=int, default=12, help="并发数（默认 12）")
    ap.add_argument("--force", action="store_true", help="已存在也重下")
    ap.add_argument("--dry-run", action="store_true", help="只列清单，不下载")
    a = ap.parse_args()

    want_pages = a.all or a.pages
    want_video = a.all or a.video
    if not (want_pages or want_video):
        ap.print_help()
        return 2

    rels = []
    if want_pages:
        rels += page_paths()
    if want_video:
        rels += video_paths()
    rels = sorted(set(rels))
    todo = [r for r in rels if a.force or not (BASE / r).exists()
            or (BASE / r).stat().st_size == 0]
    print(f"清单 {len(rels)} 个文件 · 需要拉取 {len(todo)} 个 "
          f"（{'页图' if want_pages else ''}{'+' if want_pages and want_video else ''}"
          f"{'视频' if want_video else ''}）")
    if a.dry_run:
        for r in todo[:20]:
            print("  ", r)
        if len(todo) > 20:
            print(f"   … 其余 {len(todo) - 20} 个")
        return 0
    if not todo:
        print("✓ 资源都在本地，不用拉（--force 可强制重下）")
        return 0

    bases = [a.base, RAW_BASE]
    t0 = time.time()
    fetched = skipped = failed = 0
    got_bytes = 0
    fails = []
    with cf.ThreadPoolExecutor(max_workers=max(1, a.jobs)) as ex:
        futs = {ex.submit(_fetch_one, rel, bases, BASE, a.force): rel for rel in todo}
        for fut in cf.as_completed(futs):
            kind, rel, info = fut.result()
            if kind == "fetch":
                fetched += 1
                got_bytes += info
            elif kind == "skip":
                skipped += 1
            else:
                failed += 1
                fails.append((rel, info))
            done = fetched + skipped + failed
            if done % 100 == 0 or done == len(todo):
                print(f"  …… {done}/{len(todo)}（成功 {fetched} · 失败 {failed}）", flush=True)
    print(f"\n拉取完成：成功 {fetched} · 已是本地跳过 {skipped} · 失败 {failed} · "
          f"{got_bytes / 1048576:.1f} MB · {time.time() - t0:.1f}s")
    if fails:
        print("失败：")
        for rel, e in fails[:10]:
            print(f"  ✗ {rel}: {e}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
