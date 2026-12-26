#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Agent 离线评测：拿 `eval/agent-qa.jsonl`（golden 24 题）考 `kg_query`。

* 题目 / 标准答案 / 出处都在 `eval/agent-qa.jsonl`（由 `src/build_agent_eval.py` 从数据层独立算出）
* 这里**只用 kg_query 的工具函数作答**，逐条对答案；答不出/答错/该拒答没拒答都算错
* 零依赖、零模型调用、不花钱 —— 可进 CI；换别的 Agent 来答也用同一份题

跑法：python3 src/eval_agent.py [--json]
退出码：全过 0，有错 1
"""
from __future__ import annotations

import argparse
import collections
import json
import pathlib
import sys

BASE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "src"))
import kg_query as K  # noqa: E402

GOLDEN = BASE / "eval" / "agent-qa.jsonl"


def observe(it):
    """用 kg_query 的工具函数回答一道题，返回可比对的值。"""
    t, v, a = it["type"], it.get("version"), it.get("args") or {}
    if t == "definition":
        return K.card(v, a["concept"])["definition"]
    if t == "formulas":
        return K.card(v, a["concept"])["formulas"]
    if t == "prereq_direct":
        return sorted(p["name"] for p in K.prereq_closure(v, a["concept"], depth=1)["prereqs"])
    if t == "closure_count":
        return K.prereq_closure(v, a["concept"])["count"]
    if t == "location":
        loc = K.card(v, a["concept"])["location"]
        obs = {"edition": loc.get("edition"), "vol": loc.get("vol")}
        if "section" in it["expected"]:
            s0 = (loc.get("sections") or [{}])[0]
            obs["section"] = s0.get("section")
            obs["page"] = s0.get("page")
        return obs
    if t == "question_answer":
        qs = K.questions(v, a["nodeId"], limit=500)
        q = next((x for x in qs if x.get("id") == a["qid"]), None)
        if not q:
            return None
        ai = "ABCD".index(q["answer"])
        return q["options"][ai]
    if t == "stats":
        return K.stats(v)[a["field"]]
    if t == "version_compare":
        out = {}
        for vv in ("sh", "rjb"):
            loc = K.card(vv, a["concept"])["location"]
            out[vv] = {"edition": loc.get("edition"), "vol": loc.get("vol")}
        return out
    if t == "empty_prereq":
        return [p["name"] for p in K.prereq_closure(v, a["concept"], depth=1)["prereqs"]]
    if t == "refuse":
        try:
            K.card(v, a["concept"])
            return "NOT_REFUSED"
        except KeyError:
            return "refused"
    raise ValueError(f"未知题型：{t}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true", help="输出 JSON 报告")
    a = ap.parse_args()

    if not GOLDEN.exists():
        print("没有 eval/agent-qa.jsonl —— 先跑 python3 src/build_agent_eval.py")
        return 1
    items = [json.loads(l) for l in GOLDEN.read_text(encoding="utf-8").splitlines() if l.strip()]

    results = []
    for it in items:
        try:
            got = observe(it)
            err = None
        except Exception as e:  # noqa: BLE001
            got, err = None, f"{type(e).__name__}: {e}"
        okk = (err is None and got == it["expected"])
        results.append({"id": it["id"], "type": it["type"], "version": it.get("version"),
                        "ok": okk, "got": got, "expected": it["expected"], "error": err,
                        "question": it["question"], "provenance": it.get("provenance", "")})

    passed = sum(1 for r in results if r["ok"])
    by_type = collections.defaultdict(lambda: [0, 0])
    for r in results:
        by_type[r["type"]][0] += 1
        if r["ok"]:
            by_type[r["type"]][1] += 1
    with_prov = sum(1 for it in items if it.get("provenance"))

    if a.json:
        print(json.dumps({"total": len(results), "passed": passed,
                          "accuracy": round(passed / max(len(results), 1), 4),
                          "by_type": {k: {"n": v[0], "ok": v[1]} for k, v in by_type.items()},
                          "with_provenance": with_prov, "results": results},
                         ensure_ascii=False, indent=1))
    else:
        for r in results:
            mark = "✓" if r["ok"] else "✗"
            print(f"  {mark} {r['id']} [{r['type']}] {r['question']}")
            if not r["ok"]:
                print(f"      期望: {str(r['expected'])[:100]}")
                print(f"      实际: {str(r['got'])[:100]} {r['error'] or ''}")
        print(f"\n通过 {passed} / {len(results)}（准确率 {passed / max(len(results), 1):.1%}）"
              f" · 带出处 {with_prov}/{len(items)}")
        for k, (n, okn) in sorted(by_type.items()):
            print(f"  {k:16s} {okn}/{n}")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
