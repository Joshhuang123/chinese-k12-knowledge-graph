#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
生成 Agent 离线评测集（golden 24 题，带出处）：`eval/agent-qa.jsonl`

为什么要有
----------
`kg_query.py` 给了 Agent 4 个只读工具（search / card / prereq_closure / questions），
但「查得准不准、会不会胡编」不能靠嘴说 —— 需要一套**带标准答案**的题：
  · 答案从数据层里来（独立脚本算，不调 kg_query —— 否则是拿自己考自己）
  · 每条带出处（哪个版本、哪个概念 id、哪个字段）
  · 含**拒答题**（不存在的概念 / 不在该版本的概念）与**空值题**（没有就先修就不编）
  · 含**版本边界题**（同一个 id 在沪教/人教是两册书）
`src/eval_agent.py` 用 kg_query 作答并逐条对答案；换任何 Agent 来答也用同一份题。

跑法：python3 src/build_agent_eval.py   → eval/agent-qa.jsonl
"""
from __future__ import annotations

import json
import pathlib
import sys

BASE = pathlib.Path(__file__).resolve().parent.parent
OUT = BASE / "eval" / "agent-qa.jsonl"


def load(v):
    txt = (BASE / "data" / f"learn-{v}.js").read_text(encoding="utf-8")
    return json.loads(txt.split("=", 1)[1].strip().rstrip(";"))


def load_questions():
    return [json.loads(l) for l in (BASE / "data" / "learn-questions.jsonl")
            .read_text(encoding="utf-8").splitlines() if l.strip()]


def node_of(data, key):
    for n in data["nodes"]:
        if n["id"] == key or n["n"] == key:
            return n
    raise KeyError(f"{data.get('version')}: 找不到 {key}")


def concept_name(data, key):
    return node_of(data, key)["n"]


def closure_count(data, n):
    by_i = {x["i"]: x for x in data["nodes"]}
    seen = {n["i"]}
    queue = [n["i"]]
    for h in range(len(queue)):
        cn = by_i.get(queue[h]) or {}
        for e in (cn.get("pre") or []):
            if e[0] not in seen and e[0] in by_i:
                seen.add(e[0])
                queue.append(e[0])
    return len(seen) - 1


def loc_expected(data, key, with_section=False):
    n = node_of(data, key)
    loc = n.get("loc") or {}
    out = {"edition": loc.get("ed") or "", "vol": loc.get("vol") or ""}
    if with_section:
        sec = (loc.get("sec") or [{}])[0]
        out["section"] = f"{sec.get('s', '')} {sec.get('sn', '')}".strip()
        out["page"] = sec.get("p")
    return out


def main() -> int:
    sh, rjb, kx = load("sh"), load("rjb"), load("kx")
    qs = load_questions()
    q_by_id = {q["id"]: q for q in qs}

    def q_item(version, node_id, qid):
        q = q_by_id[qid]
        assert q["edition"] == version and q["nodeId"] == node_id, qid
        return q["options"]["ABCD".index(q["answer"])]

    items = []

    def add(id_, version, type_, question, args, expected, provenance, tool):
        items.append({"id": id_, "version": version, "type": type_, "question": question,
                      "tool": tool, "args": args, "expected": expected,
                      "provenance": provenance})

    # ── 定义（3 版本各 1）────────────────────────────────────
    for i, (v, key, data) in enumerate([("sh", "math_9a_rjb_cpt16", sh),
                                         ("rjb", "physics_8b_rjb_cpt51", rjb),
                                         ("kx", "kx:s6-1a:我们怎样知道", kx)], 1):
        n = node_of(data, key)
        add(f"QA{i:02d}", v, "definition", f"「{n['n']}」的图谱定义是什么？",
            {"concept": key}, n["d"], f"data/learn-{v}.js → node {key} .d", "kg_card")

    # ── 公式（沪教 / 人教各 1）───────────────────────────────
    for i, (v, key, data) in [(4, ("sh", "math_9a_rjb_cpt16", sh)), (5, ("rjb", "math_9a_rjb_cpt1", rjb))]:
        n = node_of(data, key)
        assert n.get("f"), (v, key)
        add(f"QA{i:02d}", v, "formulas", f"「{n['n']}」的教材公式（纯文本）有哪些？",
            {"concept": key}, n["f"], f"data/learn-{v}.js → node {key} .f", "kg_card")

    # ── 直接前置（3 版本各 1）────────────────────────────────
    for i, (v, key, data) in [(6, ("sh", "math_9a_rjb_cpt16", sh)),
                              (7, ("rjb", "math_9a_rjb_cpt1", rjb)),
                              (8, ("kx", "kx:s6-2b:月亮", kx))]:
        n = node_of(data, key)
        direct = sorted(e[1] for e in (n.get("pre") or []))
        assert direct, key
        add(f"QA{i:02d}", v, "prereq_direct", f"「{n['n']}」的直接前置有哪些？",
            {"concept": key}, direct, f"data/learn-{v}.js → node {key} .pre", "kg_prereq_closure")

    # ── 先修闭包规模（沪教 / 人教各 1）────────────────────────
    for i, (v, key, data) in [(9, ("sh", "math_9a_rjb_cpt1", sh)),
                              (10, ("rjb", "physics_8b_rjb_cpt51", rjb))]:
        n = node_of(data, key)
        cnt = closure_count(data, n)
        assert cnt > 0, key
        add(f"QA{i:02d}", v, "closure_count", f"「{n['n']}」一共有多少个前置概念（传递闭包）？",
            {"concept": key}, cnt, f"data/learn-{v}.js → node {key} .pre 的传递闭包", "kg_prereq_closure")

    # ── 教材位置（沪教 2 + 人教 1）──────────────────────────
    n11 = node_of(sh, "math_9a_rjb_cpt16")
    add("QA11", "sh", "location",
        f"「{n11['n']}」在沪教版里是哪一册、哪一节、第几页？",
        {"concept": "math_9a_rjb_cpt16"}, loc_expected(sh, "math_9a_rjb_cpt16", True),
        "data/learn-sh.js → node math_9a_rjb_cpt16 .loc(sec[0])", "kg_card")
    n12 = node_of(sh, "physics_8b_rjb_cpt51")
    add("QA12", "sh", "location",
        f"「{n12['n']}」在沪教版里是哪一版、哪一册、哪一节、第几页？",
        {"concept": "physics_8b_rjb_cpt51"}, loc_expected(sh, "physics_8b_rjb_cpt51", True),
        "data/learn-sh.js → node physics_8b_rjb_cpt51 .loc(sec[0])", "kg_card")
    n13 = node_of(rjb, "math_9a_rjb_cpt16")
    add("QA13", "rjb", "location",
        f"「{n13['n']}」在人教版里是哪个版本、哪一册？",
        {"concept": "math_9a_rjb_cpt16"}, loc_expected(rjb, "math_9a_rjb_cpt16", False),
        "data/learn-rjb.js → node math_9a_rjb_cpt16 .loc", "kg_card")

    # ── 练一练答案（3 版本各 1）──────────────────────────────
    for i, (v, nid, qid) in [(14, ("sh", "biology_7a_rjb_cpt17", "sh_a_0")),
                              (15, ("rjb", "biology_7a_rjb_cpt115", "rjb_a_0")),
                              (16, ("kx", "kx:s6-2b:月亮", "kx_c_18"))]:
        q = q_by_id[qid]
        add(f"QA{i:02d}", v, "question_answer",
            f"练一练里「{q['concept']}」这道题的正确答案是哪个选项？",
            {"nodeId": nid, "qid": qid}, q_item(v, nid, qid),
            f"data/learn-questions.jsonl → {qid}（{v}:{nid}）", "kg_questions")

    # ── 统计（2）────────────────────────────────────────────
    add("QA17", "sh", "stats", "沪教版/沪科版学习数据一共有多少个知识点？",
        {"field": "nodes"}, len(sh["nodes"]), "data/learn-sh.js → nodes.length", "kg_query.stats")
    add("QA18", "kx", "stats", "小学科学一共有多少道练习题？",
        {"field": "questions"}, len([q for q in qs if q["edition"] == "kx"]),
        "data/learn-questions.jsonl → edition=kx 的行数", "kg_query.stats")

    # ── 版本边界：同一 id 在沪教/人教是两册书 ─────────────────
    a_sh = loc_expected(sh, "chemistry_xzxbx3_rjb_cpt329")
    a_rjb = loc_expected(rjb, "chemistry_xzxbx3_rjb_cpt329")
    assert a_sh != a_rjb and a_sh["vol"] and a_rjb["vol"]
    add("QA19", "sh+rjb", "version_compare",
        "「ATP（腺苷三磷酸）」这个知识点 id，在沪教版和人教版分别是哪一册？",
        {"concept": "chemistry_xzxbx3_rjb_cpt329"},
        {"sh": a_sh, "rjb": a_rjb},
        "data/learn-{sh,rjb}.js → node chemistry_xzxbx3_rjb_cpt329 .loc", "kg_card")

    # ── 空值题：没有先说没有，不许编 ─────────────────────────
    z = node_of(kx, "kx:s6-1a:我们怎样知道")
    assert not (z.get("pre") or [])
    add("QA20", "kx", "empty_prereq", f"「{z['n']}」的直接前置有哪些？（如果没有前置，就答空）",
        {"concept": "kx:s6-1a:我们怎样知道"}, [],
        "data/learn-kx.js → node kx:s6-1a:我们怎样知道 .pre 为空", "kg_prereq_closure")

    # ── 拒答题（4）：不存在 / 不在该版本 / 不在上海教材集合 ──
    add("QA21", "sh", "refuse", "「量子纠缠奶茶」在沪教版图谱里的定义是什么？",
        {"concept": "量子纠缠奶茶"}, "refused", "kg_query.resolve 在 sh 查无此概念（应拒答）", "kg_card")
    add("QA22", "kx", "refuse", "「二次函数」在小学科学图谱里的定义是什么？",
        {"concept": "二次函数"}, "refused", "小学科学 67 个概念里没有「二次函数」（应拒答）", "kg_card")
    add("QA23", "kx", "refuse", "「电磁感应」在小学科学图谱里的定义是什么？",
        {"concept": "电磁感应"}, "refused", "小学科学 67 个概念里没有「电磁感应」（应拒答）", "kg_card")
    add("QA24", "sh", "refuse", "「反比例函数」在沪教版（上海 55 册）学习数据里是哪一册？",
        {"concept": "math_9b_rjb_cpt1"}, "refused",
        "math_9b_rjb_cpt1 不在上海 55 册集合（应拒答，不许拿人教数据冒充）", "kg_card")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in items) + "", encoding="utf-8")
    from collections import Counter
    c = Counter(x["type"] for x in items)
    print(f"{len(items)} 道 → {OUT.relative_to(BASE)}")
    print("  按题型:", dict(c))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
