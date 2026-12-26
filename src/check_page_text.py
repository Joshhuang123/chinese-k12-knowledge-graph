#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
页面文本体检：**LaTeX 残留 / 裸露 Markdown / 死链**（2026-12-26 外部审查补）。

为什么要这一道
--------------
仓库里的检查脚本查的是**数据层**（节点数、边数、题库、讲解稿……），
但「页面看起来对不对」一直是靠人眼。外部审查实测出三类漏网的：

  · `data/learn-sh.js` 里有 84 条公式、3 道例题残留原始 LaTeX
    （`\\rightleftharpoons`、`\\chemfig`、`\\Updownarrow`……）；
    `shanghai.html` 的 vision payload 里也有 120 处。
  · `quality.html` / `shanghai-quality.html` 的正文里裸露出 `**粗体**` 星号。
  · 页面里指向本地文件的链接（href/src）断掉没人发现。

判据（都是「用户能看见的源码」才算）：
  ① 可见正文 + 嵌入的 JSON payload 里不能出现 `\\命令名`；
  ② 可见正文（去掉 script/style/pre/code/注释）不能出现 `**…**`
     —— `<pre>` 里的 JSON 样例是**数据**，不算正文；
  ③ 本地 href/src 指向的文件必须存在。

跑法：python3 src/check_page_text.py
"""
from __future__ import annotations

import html
import json
import pathlib
import re
import sys

BASE = pathlib.Path(__file__).resolve().parent.parent

PAGES = [
    "index.html", "shanghai.html", "kx.html", "learn.html", "data.html",
    "quality.html", "shanghai-quality.html", "shanghai-books.html", "angles.html",
    "diagnose.html",
]
LEARN_JS = ["data/learn-rjb.js", "data/learn-sh.js", "data/learn-kx.js"]

TEX_CMD = re.compile(r"\\[A-Za-z]{2,}")
BARE_MD = re.compile(r"\*\*[^*<\n]{1,60}\*\*")


def visible_text(t: str) -> str:
    """去掉注释 / script / style / pre / code 后的正文。"""
    t = re.sub(r"<!--[\s\S]*?-->", "", t)
    t = re.sub(r"<script[\s\S]*?</script>", "", t, flags=re.I)
    t = re.sub(r"<style[\s\S]*?</style>", "", t, flags=re.I)
    t = re.sub(r"<pre[\s\S]*?</pre>", "", t, flags=re.I)
    t = re.sub(r"<code[\s\S]*?</code>", "", t, flags=re.I)
    return html.unescape(re.sub(r"<[^>]+>", " ", t))


def walk_strings(o):
    if isinstance(o, dict):
        for v in o.values():
            yield from walk_strings(v)
    elif isinstance(o, list):
        for v in o:
            yield from walk_strings(v)
    elif isinstance(o, str):
        yield o


def json_payloads(t: str):
    """页面里嵌的 application/json 脚本块（图谱 payload / 数据目录等）。"""
    for m in re.finditer(r'<script[^>]*application/json[^>]*>([\s\S]*?)</script>', t):
        raw = m.group(1).strip()
        if not raw:
            continue
        try:
            yield json.loads(raw)
        except Exception:
            continue


def main() -> int:
    problems = []
    n_pages = 0
    for fn in PAGES:
        p = BASE / fn
        if not p.exists():
            problems.append(f"缺页面：{fn}")
            continue
        n_pages += 1
        t = p.read_text(encoding="utf-8", errors="ignore")
        body = visible_text(t)
        for m in BARE_MD.finditer(body):
            problems.append(f"{fn} 正文裸露 Markdown：{m.group(0)[:40]}")
        for m in TEX_CMD.finditer(body):
            problems.append(f"{fn} 正文残留 LaTeX：{m.group(0)}")
        for d in json_payloads(t):
            for s in walk_strings(d):
                mm = TEX_CMD.search(s)
                if mm:
                    problems.append(f"{fn} payload 残留 LaTeX：{mm.group(0)}  {s[:50]}")
                    break
        # 本地链接（跳过外链 / data: / JS 模板占位）
        for url in re.findall(r'(?:href|src)\s*=\s*["\']([^"\'#]+)', t):
            if url.startswith(("http://", "https://", "data:", "javascript:",
                               "mailto:", "blob:", "{", "+", "$", "'", '"')):
                continue
            if any(c in url for c in ("<", ">", "\\", "${")):
                continue
            clean = url.split("?")[0].split("#")[0]
            if not clean:
                continue
            if not (p.parent / clean).resolve().exists():
                problems.append(f"{fn} 死链：{url}")

    for fn in LEARN_JS:
        p = BASE / fn
        if not p.exists():
            problems.append(f"缺数据文件：{fn}")
            continue
        txt = p.read_text(encoding="utf-8")
        try:
            blob = json.loads(txt.split("=", 1)[1].strip().rstrip(";"))
        except Exception as e:
            problems.append(f"{fn} 解析失败：{e}")
            continue
        for n in blob.get("nodes", []):
            texts = [n.get("d") or ""] + list(n.get("f") or []) + list(n.get("pr") or [])
            for fg in (n.get("fg") or []):
                texts += [v for v in fg.values() if isinstance(v, str)]
            for s in texts:
                m = TEX_CMD.search(s or "")
                if m:
                    problems.append(f"{fn} [{n.get('n')}] 残留 LaTeX：{m.group(0)}  {s[:50]}")
                    break

    if problems:
        print(f"✗ 页面文本体检发现 {len(problems)} 条问题：")
        for x in problems[:40]:
            print("  -", x)
        if len(problems) > 40:
            print(f"  … 其余 {len(problems) - 40} 条省略")
        return 1
    print(f"✓ 页面文本体检通过（{n_pages} 个页面 + {len(LEARN_JS)} 个学习数据文件："
          f"无 LaTeX 残留、无裸露 Markdown、无死链）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
