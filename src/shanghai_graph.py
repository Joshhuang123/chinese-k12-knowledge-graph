#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
构建**上海版图谱** —— 「上海的孩子学什么」独立站点要用的数据层。

节点集
------
**只收沪教版/沪科版教材页面上真实出现的概念**（`data/concept-vision-sh.jsonl`，
由 `src/vision_to_concepts_sh.py` 匹配出来，判据是教材自己的目录 + 页面命中集中度）。

先修边
------
**继承自人教版图谱 + 本项目的自建层**。
教材不会明写「这个要先学那个」；但概念之间的依赖跟教材版本无关 ——
沪教的学生学的也是「二次函数要先会一次函数」。

**自建层必须一起接进来**
------------------------
上游图谱里「二次函数」这条节点**一条前置都没有** ——
它的前置（函数、一次函数）全是本项目**自建层**补的
（`data/normalized/selfbuilt-edges.json`，13,461 条，其中 18 条是
「教材引入路径」—— 教材自己说明的前置，证据最硬）。
只接上游的话，「二次函数卡在哪」这个问题**根本没法回答**。

**先修闭包要补进来**
--------------------
人教图谱里，沪教概念自己的前置常常**不在沪教概念集合里** ——
沪教版叫「分式的运算」，人教版叫「分式运算」，两边是同一个东西。
只取交集的话，「卡在哪」面板会大面积空白。
所以把沪教概念的**先修闭包**也纳入节点集，
它们**标成灰色「前置补充」**，跟沪教教材里出现的概念分开显示。

年级 / 学段
------------
上海义务教育只收经区选用公示、国家平台和市级配套书目交叉核对的五四学制记录。
小学一至五，初中六至九。高中按公示年级排图，补订不改变常规坐标。

产出 data/shanghai-graph.json
"""
from __future__ import annotations

import collections
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from shanghai_scope import ACTIVE, OFFSETS, layout_grade, pages, compact
from build_learn_site import site_payload

BASE = pathlib.Path(__file__).resolve().parent.parent
TOC = BASE / "data" / "shanghai-toc.json"
CVIS = BASE / "data" / "concept-vision-sh.jsonl"
GRAPH = BASE / "data" / "normalized" / "graph.json"
OUT = BASE / "data" / "shanghai-graph.json"


STAGE_ZH = ["小学", "初中", "高中"]

# 教材的中文学科 → 图谱的英文学科。
# **「科学」没有对应的图谱学科** —— 上海的小学科学是物理+化学+生物的合流，
# 候选集在 vision_to_concepts_sh.py 里按这个思路取三个学科的全集。
SUBJ_EN = {"数学": "math", "物理": "physics", "化学": "chemistry",
           "生物": "biology", "科学": "science"}

# 册次码 → (年级层, 学期名)
# 义务教育：年级号就是年级层（1..9）
# 高中：**沿用上游图谱的约定**（bx1=10 / bx2=11 / bx3=12 / xzxbx1=11 /
# xzxbx2=12 / xzxbx3=12）—— 上海的人教前置补充节点也用这套刻度，
# 两边不能各用一套，否则同一个高度上混着两个年级。
VOL_HIGH = {
    "bx1": (10, "必修一"), "bx2": (11, "必修二"),
    "bx3": (12, "必修三"), "bx4": (12, "必修四"),
    "xzxbx1": (11, "选必一"), "xzxbx2": (12, "选必二"),
    "xzxbx3": (12, "选必三"),
}
VOL_CN = {f"{i}{v}": f"{c}{'上' if v == 'a' else '下'}"
          for i, c in enumerate("一二三四五六七八九", 1) for v in "ab"}
VOL_CN.update({f"{i}": f"{c}" for i, c in enumerate("一二三四五六七八九", 1)})
VOL_CN.update({k: v[1] for k, v in VOL_HIGH.items()})
# 高中册次的教学先后（必修一~四 → 选必一~三）
HIGH_ORDER = {k: i for i, k in enumerate(
    ["bx1", "bx2", "bx3", "bx4", "xzxbx1", "xzxbx2", "xzxbx3"])}


def book_subj(bookId: str) -> str:
    """bookId 里取中文学科：sh-{版别}-{学科}-{学制}-{册次}"""
    parts = (bookId or "").split("-")
    return parts[2] if len(parts) > 2 else ""


def grade_of_vol(vol: str, system: str):
    """册次码 → (年级层, 显示名, 学段)。

    **学段必须看学制** —— 上海五四学制六年级是初中。
    """
    if vol in VOL_HIGH:
        g, nm = VOL_HIGH[vol]
        return g, nm, 2
    m = re.match(r"^(\d)([ab]?)$", vol or "")
    if not m:
        return 0, vol or "", 0
    g = int(m.group(1))
    nm = VOL_CN.get(vol, vol)
    # 小学的年级上限：五四制 5 年（1-5），六三制 6 年（1-6）
    max_pri = 5 if system == "w" else 6
    stage = 0 if g <= max_pri else 1
    return g, nm, stage


def main() -> int:
    if not CVIS.exists():
        print(f"没有 {CVIS}，先跑 src/vision_to_concepts_sh.py")
        return 1
    toc = json.load(open(TOC, encoding="utf-8"))["books"] if TOC.exists() else {}
    toc = {bid:b for bid,b in toc.items() if bid in ACTIVE}
    if set(toc) != ACTIVE:
        raise ValueError("上海目录缺册")
    # **上游图谱要先读** —— 节点要带上它的定义和人教版册次。
    g = json.load(open(GRAPH, encoding="utf-8"))
    info = {n["id"]: n for n in g["nodes"]}
    print(f"有目录的书 {len(toc)} 本")

    # ── 1. 每本书的「页 → 节」映射 ────────────────────────────
    # 目录里每节有起始页，节的页范围 = [本页, 下一节起始页)
    page_section = {}
    book_units = {}
    for bid, b in toc.items():
        secs = []
        for c in b.get("chapters", []):
            cno = c.get("no", "")
            cname = c.get("name", "")
            got = 0
            for s in c.get("sections", []):
                pg = s.get("startPage")
                if pg is None:
                    pg = s.get("page")
                if pg is None:
                    continue
                secs.append({
                    "chapter": cno, "chapterName": cname,
                    "section": s.get("no", ""), "sectionName": s.get("name", ""),
                    "page": int(pg),
                })
                got += 1
            # **小学教材只有单元、没有小节** ——
            # 目录里那一章本身就是最小的编排单位，
            # 不把它当单元的话，数学那 9 本一本书都排不出顺序。
            if not got:
                pg = c.get("startPage")
                if pg is not None:
                    secs.append({
                        "chapter": cno, "chapterName": cname,
                        "section": "", "sectionName": cname,
                        "page": int(pg),
                    })
        secs.sort(key=lambda x: x["page"])
        book_units[bid] = secs
        n_pages = b.get("totalPages") or 0
        for i, s in enumerate(secs):
            if i + 1 < len(secs):
                end = secs[i + 1]["page"]
            elif n_pages:
                end = n_pages + 1
            else:
                end = s["page"] + 40
            for p in range(s["page"], min(end, s["page"] + 400)):
                page_section[(bid, p)] = s
    print(f"节链 {sum(len(v) for v in book_units.values())} 节 · "
          f"页→节映射 {len(page_section)} 页")

    # ── 2. 沪教版概念 ──────────────────────────────────────────
    recs = {}
    for line in CVIS.open(encoding="utf-8"):
        if not line.strip():
            continue
        c = json.loads(line)
        recs[c["id"]] = c
    print(f"沪教概念 {len(recs)} 个")

    # 单字「力」「圆」无法靠词频可靠识别。对照具体正文和目录，逐条锁定。
    reviewed = [
        ("math_7b_rjb_cpt65", "移项（不等式）", "sh-hj-数学-w-7b", 12, "不等式中的移项", "不等式及其性质"),
        ("physics_8b_rjb_cpt1", "力", "sh-hk-物理-w-8a", 125, "物体对物体的作用", "力"),
        ("physics_8b_rjb_cpt32", "受力面积", "sh-hk-物理-w-8b", 20, "受力面积相同", "压力与压强"),
        ("math_6a_rjb_cpt19", "圆", "sh-hj-数学-w-6b", 37, "圆上任意一点", "圆的周长与弧长"),
        ("math_9a_rjb_cpt41", "圆心", "sh-hj-数学-w-6b", 37, "该点即为圆心", "圆的周长与弧长"),
    ]
    for cid, name, bid, scan, marker, section in reviewed:
        if info[cid]["name"] != name or marker not in pages()[bid,scan]:
            raise ValueError("教材锚点不符：" + cid)
        unit, = [u for u in book_units[bid] if u["sectionName"] == section]
        book = toc[bid]
        row = recs.setdefault(cid, dict(id=cid, name=name, subject=info[cid]["subject"], books={}))
        # 不等式的移项不能借用六上解方程时的同名术语。
        if cid == "math_7b_rjb_cpt65":
            row["books"].clear()
        row["books"][bid] = dict(graphBook=book["graphBook"], edition=book["edition"],
                                  bookZh=book["title"], pages=[scan], tocHit=unit,
                                  evidence=["正文复核", "目录定位"])
    body = collections.defaultdict(dict)
    for (bid, scan), text in pages().items():
        body[bid][scan] = text
    nodes = {}
    for cid, c in recs.items():
        books = {}
        for bid, b in (c.get("books") or {}).items():
            if bid not in ACTIVE:
                continue
            # “一元一次方程”和“一元二次方程”只差一字。近似目录不能独立定册。
            evidence = b.get("evidence", [])
            literal = compact(c["name"])
            if set(evidence) <= {"目录近似", "同册"}:
                hits = [p for p,text in body[bid].items() if literal and literal in text]
                if not hits:
                    continue
                b = dict(b, pages=hits, evidence=["正文复核"])
            gvol = b.get("graphBook", "")
            system = "w" if "-w-" in bid else "s"
            grade, volnm, stage = grade_of_vol(gvol, system)
            if stage == 2:
                grade = layout_grade(bid, grade)
            secs = []
            # 目录给印刷页，正文给扫描序号。无可靠偏移只保留直接目录命中。
            for p in (b.get("pages") or []):
                s = page_section.get((bid, p + OFFSETS[bid])) if bid in OFFSETS else None
                if s and s not in secs:
                    secs.append(s)
            th = b.get("tocHit")
            if th:
                # 一个章名会在每一节前重复。优先匹配节名，不默认全章第一节。
                core = re.sub(r"[（(][^）)]*[）)]", "", literal) or literal
                choices = [u for u in book_units[bid] if core in compact(u["sectionName"])]
                if "目录定位" in evidence:
                    choices = [th]
                if choices:
                    best = min(choices, key=lambda u: (compact(u["sectionName"]) != core,
                                                        u not in secs, u["page"]))
                    secs = [best] + [u for u in secs if u != best]
            books[bid] = {
                "bookId": bid, "title": b.get("bookZh", ""),
                "edition": b.get("edition", ""), "system": system,
                "graphBook": gvol, "volName": volnm, "grade": grade,
                "stage": stage,
                "evidence": b.get("evidence", []),
                "pages": sorted(b.get("pages") or []),
                "sections": secs,
                # **公式/图/习题不在这儿存** ——
                # 它们在 data/concept-vision-sh.jsonl 里已经有了，
                # 这里再抄一份，图谱文件就白白大一倍（21 MB → 11 MB）。
                # 这一层只管「连接」：哪个概念在哪本书哪一节哪一页。
            }
        if not books:
            continue
        # 同学科内，明确的目录和人工核对优先于正文提及。
        # **先按学科筛** —— 小学科学和初中物理都在讲「浮力」，
        # 不筛的话一个物理概念可能被挂到科学书上，颜色也就串了。
        csubj = c.get("subject") or "math"
        same = [b for b in books if SUBJ_EN.get(book_subj(b), "") == csubj]
        pool = same or list(books)
        main_bid = min(pool, key=lambda b: (
            not bool(set(books[b]["evidence"]) & {"目录", "目录定位"}),
            books[b]["grade"],
            0 if books[b]["edition"] == "沪教版" else 1,
            books[b]["graphBook"], b))
        mb = books[main_bid]
        nodes[cid] = {
            "id": cid, "name": c["name"], "subject": c.get("subject") or "math",
            "bookSubject": book_subj(main_bid),
            "kind": "sh",
            # **上游自己的定义**（数据集里的定义，不是教材原话）——
            # 卡片上要有个「这概念是什么意思」的说明。
            "def": (((info.get(cid) or {}).get("props") or {}).get("definition") or "")[:200],
            # **人教版里的册次** —— 上海的孩子手上是沪教版，
            # 但参考书、习题册常按人教版编，得告诉他对照位置。
            "rjbBook": (info.get(cid) or {}).get("bookZh") or "",
            "grade": mb["grade"], "stage": mb["stage"],
            "mainBook": main_bid,
            "books": books,
            "bookTitles": [b["title"] for b in books.values()],
            "editions": sorted({b["edition"] for b in books.values()}),
            "sections": mb["sections"],
            "pages": sorted(mb["pages"]),
            "evidence": mb["evidence"],
        }
    print(f"入图概念 {len(nodes)} 个")

    # ── 3. 先修边（人教版图谱 + 自建层，限制在子集内）─────────
    # 主站已经裁决方向冲突、去重、剪环。必须在裁决后的边上取诱导子图。
    main_graph = site_payload(BASE / "index.html")
    keys = [n[5] for n in main_graph["nodes"]]
    adj = collections.defaultdict(set)
    for suc, pre, *_ in main_graph["edges"]:
        adj[keys[suc]].add(keys[pre])
    sb = json.loads((BASE/"data/normalized/selfbuilt-edges.json").read_text(encoding="utf-8"))
    self_nodes = {n["id"]: n for n in sb["nodes"]}

    # ── 4. 先修闭包（补进来，标成「前置补充」）─────────────────
    closure, q = set(), list(nodes)
    while q:
        x = q.pop()
        for p in adj.get(x, ()):
            if p in self_nodes and p not in closure:
                closure.add(p)
                q.append(p)
    added = 0
    # 无独立书号的旧版重定位记录不作上海教材依据。仅沿可达的自建节点扩展。
    for cid in sorted(closure):
        if cid in nodes:
            continue
        if cid in self_nodes:
            n = self_nodes[cid]
            # 自建节点不属于任何一册 —— 标自己的层，不标册次
            kind = "l0" if n.get("label") == "Ability" else "pre"
            dz = {"Ability": "能力底座", "derived": "自建概念",
                  "textbook": "教材缺口"}.get(n.get("source") or n.get("label"), "自建")
            nodes[cid] = {
                "id": cid, "name": n["name"],
                "subject": n.get("subject") or "math",
                "bookSubject": "", "kind": kind,
                "def": (n.get("definition") or "")[:200],
                "rjbBook": n.get("bookZh") or "",
                "grade": 0, "stage": 0, "mainBook": "", "books": {},
                "bookTitles": [], "editions": [],
                "sections": [], "pages": [], "evidence": [],
                "preNote": "本项目补的能力底座/自建概念（不在沪教版页面上）",
                "volName": dz, "dz": dz,
                "desc": n.get("definition") or "",
            }
            added += 1
            continue
    ids = set(nodes)
    if ids - set(keys):
        raise ValueError("上海节点与主站的 ID 不一致")
    edges = sorted([keys[pre],keys[suc],source]
                   for suc,pre,source,*_ in main_graph["edges"]
                   if keys[suc] in ids and keys[pre] in ids)
    isa = sorted([keys[a],keys[b]] for a,b in main_graph["isa"]
                 if keys[a] in ids and keys[b] in ids)

    # ── 5. 单元（节）链 ────────────────────────────────────────
    # **必须按教学顺序排，不能按 bookId 字典序排** ——
    # 字典序会把「必修四」排在「小学一年级」前面（s- 开头 vs w- 开头），
    # 于是「上一单元」会从「整式」（七上）跳到「中国的能源生产与消费」（必修四）。
    # **册序要按学段排** —— 小学(1~5) 必须在 初中(6~9) 前面，
    # 初中必须在 高中 前面。少了学段这一维，
    # 必修一（s- 开头）会排到小学一年级（w- 开头）前面。
    def order_key(bid):
        b = toc.get(bid) or {}
        gvol = b.get("graphBook", "") or ""
        system = "w" if "-w-" in bid else "s"
        if gvol.startswith("bx") or gvol.startswith("xzxbx"):
            return (2, HIGH_ORDER.get(gvol, 99), 0)
        m = re.match(r"^(\d)([ab]?)$", gvol)
        if not m:
            return (1, 99, 0)
        g = int(m.group(1))
        sem = 0 if m.group(2) in ("a", "") else 1
        max_pri = 5 if system == "w" else 6
        return (0 if g <= max_pri else 1, g, sem)

    units = []
    for bid in sorted(book_units, key=order_key):
        secs = book_units[bid]
        b = toc[bid]
        for i, s in enumerate(secs):
            gvol = b.get("graphBook", "")
            units.append({
                "bookId": bid, "edition": b.get("edition", ""),
                "bookTitle": b.get("title", ""),
                "graphBook": gvol,
                # **短标签** —— 完整书名在页面上截断成
                # 「（根据2022年版课程标准修订）义务」，谁也看不懂。
                "volName": VOL_HIGH.get(gvol, (0, VOL_CN.get(gvol, gvol)))[1],
                "subject": book_subj(bid),
                "index": i, **s,
            })

    OUT.write_text(json.dumps({
        "_source": "上海教材（沪教版/沪科版）页图 → 概念/节链/先修边",
        "_note": "节点集=沪教教材页面上出现的概念（目录+集中度判别）+ 它们的先修闭包；"
                 "先修边继承自人教版图谱（教材不写「这个要先学那个」）",
        "_gradeRule": "义务教育五四学制，小学1-5、初中6-9。高中按宝山区2026学年最早非补订年级排图。",
        "nodes": [nodes[k] for k in sorted(nodes, key=lambda k: (nodes[k]["name"],k))],
        "units": units, "edges": edges, "isa": isa,
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    n_sh = sum(1 for v in nodes.values() if v["kind"] == "sh")
    print(f"\n{n_sh} 沪教概念 + {len(nodes)-n_sh} 前置补充 = {len(nodes)} 节点 · "
          f"{len(units)} 单元 · {len(edges)} 边 → {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
