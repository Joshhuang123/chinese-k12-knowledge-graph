#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
kg_query 的 **MCP 工具级评测**：起真 stdio MCP 子进程，按 JSON-RPC 走一遍
initialize → tools/list → 逐个 tools/call，跑 **34 条用例**并落一份基线：

    eval/mcp-baseline.json

和 `src/eval_agent.py`（24 道问答级 golden 题，直接调函数）是两层：
  · `eval_agent.py`   测「答案对不对」（24 题含 4 道拒答）
  · `eval_mcp.py`     测「4 个 MCP 工具的协议/契约对不对」：
        kg_search（7）· kg_card（8）· kg_prereq_closure（7）· kg_questions（8）
        + 协议握手/schema（3）+ 未知工具兜底（1）
    每条含：正常用例 · 边界（limit/depth/include_prereqs/默认版本）· 错误兜底（isError，不崩）

零依赖、零模型调用、可进 CI。
跑法：python3 src/eval_mcp.py [--out eval/mcp-baseline.json] [--quiet]
退出码：全过 0，有失败 1
"""
from __future__ import annotations

import argparse
import collections
import datetime
import json
import pathlib
import queue
import subprocess
import sys
import threading
import time

BASE = pathlib.Path(__file__).resolve().parent.parent
DEFAULT_OUT = BASE / "eval" / "mcp-baseline.json"
SERVER = BASE / "src" / "kg_query.py"
VERSIONS_OK = ("sh", "rjb", "kx")
LETTERS = "ABCD"


class MCP:
    """极简 stdio MCP 客户端（一行一条 JSON-RPC；只收 id 匹配的响应）。"""

    def __init__(self):
        self.p = subprocess.Popen(
            [sys.executable, str(SERVER), "mcp"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, bufsize=1, cwd=str(BASE),
        )
        self.q: queue.Queue = queue.Queue()
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()
        self.next_id = 0

    def _read(self):
        try:
            for line in self.p.stdout:
                line = line.strip()
                if not line:
                    continue
                try:
                    self.q.put(json.loads(line))
                except Exception:
                    continue
        except Exception:
            pass

    def request(self, method, params=None, timeout=30):
        self.next_id += 1
        rid = self.next_id
        msg = {"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}}
        self.p.stdin.write(json.dumps(msg, ensure_ascii=False) + "\n")
        self.p.stdin.flush()
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                got = self.q.get(timeout=max(0.05, deadline - time.time()))
            except queue.Empty:
                break
            if got.get("id") == rid:
                return got
        raise TimeoutError(f"MCP 请求超时：{method}")

    def call_tool(self, name, arguments):
        """返回 (obj_or_None, is_error, text)。"""
        raw = self.request("tools/call", {"name": name, "arguments": arguments})
        res = raw.get("result")
        if res is None:                       # JSON-RPC 层错误
            return None, True, json.dumps(raw.get("error"), ensure_ascii=False)
        is_err = bool(res.get("isError"))
        content = res.get("content") or [{}]
        text = content[0].get("text", "")
        try:
            obj = json.loads(text)
        except Exception:
            obj = None
        return obj, is_err, text

    def close(self):
        try:
            self.p.stdin.close()
        except Exception:
            pass
        try:
            self.p.terminate()
            self.p.wait(timeout=5)
        except Exception:
            try:
                self.p.kill()
            except Exception:
                pass


def run_cases(mcp: MCP):
    """返回 [(id, tool, name, ok, detail, ms)]。"""
    out = []

    def record(cid, tool, name, fn):
        t0 = time.time()
        try:
            ok, detail = fn()
        except Exception as e:  # noqa: BLE001
            ok, detail = False, f"{type(e).__name__}: {e}"
        out.append((cid, tool, name, bool(ok), str(detail), round((time.time() - t0) * 1000, 1)))

    def card(v, concept):
        return mcp.call_tool("kg_card", {"version": v, "concept": concept})

    # ── 协议层（3）───────────────────────────────────────────
    init = mcp.request("initialize", {})
    tl = mcp.request("tools/list", {})
    tools = (tl.get("result") or {}).get("tools") or []
    tmap = {t.get("name"): t for t in tools}

    record("P01", "protocol", "initialize 握手",
           lambda: ((init.get("result") or {}).get("serverInfo", {}).get("name") == "k12-knowledge-graph"
                    and (init.get("result") or {}).get("protocolVersion") == "2024-11-05",
                    f"serverInfo={((init.get('result') or {}).get('serverInfo'))}"))
    record("P02", "protocol", "tools/list 恰好 4 个工具",
           lambda: (set(tmap) == {"kg_search", "kg_card", "kg_prereq_closure", "kg_questions"},
                    f"got={sorted(tmap)}"))
    def p03():
        bad = []
        for t, r in (("kg_search", "query"), ("kg_card", "concept"),
                     ("kg_prereq_closure", "concept"), ("kg_questions", "concept")):
            req = ((tmap.get(t) or {}).get("inputSchema") or {}).get("required")
            if req != [r]:
                bad.append((t, req))
        return (not bad, f"bad={bad}")
    record("P03", "protocol", "每个工具的 schema 都声明了必填参数", p03)

    # ── kg_search（7）────────────────────────────────────────
    def s01():
        o, e, t = mcp.call_tool("kg_search", {"query": "二次函数", "version": "sh"})
        names = [x["name"] for x in o or []]
        hit = next((x for x in o or [] if x["id"] == "math_9a_rjb_cpt16"), None)
        return (not e and hit is not None and set(hit) == {"id", "name", "grade", "book"}
                and "二次函数" in names, f"n={len(o or [])} hit={hit}")
    record("S01", "kg_search", "按名字搜到「二次函数」(sh)，字段齐全", s01)

    record("S02", "kg_search", "搜「浮力」(rjb) 命中 physics_8b_rjb_cpt51",
           lambda: (lambda r: (not r[1] and any(x["id"] == "physics_8b_rjb_cpt51" for x in r[0] or []),
                               f"ids={[x['id'] for x in (r[0] or [])][:4]}"))(
               mcp.call_tool("kg_search", {"query": "浮力", "version": "rjb"})))

    record("S03", "kg_search", "搜「月相」(kx) 命中 kx:s6-2b:月亮（册次带书名）",
           lambda: (lambda r: (not r[1] and any(x["id"] == "kx:s6-2b:月亮" and "月亮" in x.get("book", "")
                                                for x in r[0] or []), f"{r[0]}"))(
               mcp.call_tool("kg_search", {"query": "月相", "version": "kx"})))

    record("S04", "kg_search", "搜不存在的词 → 空列表且非错误（不许编）",
           lambda: (lambda r: (not r[1] and r[0] == [], f"got={r[0]} err={r[1]}"))(
               mcp.call_tool("kg_search", {"query": "量子纠缠奶茶", "version": "sh"})))

    record("S05", "kg_search", "limit=2 生效（搜「函数」sh）",
           lambda: (lambda r: (not r[1] and len(r[0] or []) == 2, f"len={len(r[0] or [])}"))(
               mcp.call_tool("kg_search", {"query": "函数", "version": "sh", "limit": 2})))

    record("S06", "kg_search", "不传 version 时默认 sh",
           lambda: (lambda r: (not r[1] and any(x["id"] == "math_9a_rjb_cpt16" for x in r[0] or []),
                               f"ids={[x['id'] for x in (r[0] or [])][:3]}"))(
               mcp.call_tool("kg_search", {"query": "二次函数"})))

    record("S07", "kg_search", "非法版本 → isError 兜底（不崩溃）",
           lambda: (lambda r: (r[1] is True, f"isError={r[1]} text={r[2][:50]}"))(
               mcp.call_tool("kg_search", {"query": "函数", "version": "bad"})))

    # ── kg_card（8）──────────────────────────────────────────
    def c01():
        o, e, t = card("sh", "math_9a_rjb_cpt16")
        loc = (o or {}).get("location") or {}
        sec = (loc.get("sections") or [{}])[0]
        ok = (not e and o["name"] == "二次函数"
              and o["definition"].startswith("形如 y = ax² + bx + c")
              and len(o["formulas"]) == 6 and o["prereqs"] == [{"id": "math_8b_rjb_cpt43", "name": "函数"}]
              and loc.get("edition") == "沪教版" and loc.get("vol") == "九上"
              and sec.get("section") == "27.1 二次函数的概念" and sec.get("page") == 2)
        return ok, f"name={o and o['name']} loc={loc.get('edition')}/{loc.get('vol')} sec={sec}"
    record("C01", "kg_card", "sh 二次函数：定义/公式/前置/教材位置（27.1 第 2 页）", c01)

    def c02():
        o, e, t = card("rjb", "浮力")
        loc = (o or {}).get("location") or {}
        return (not e and o["id"] == "physics_8b_rjb_cpt51" and loc.get("edition") == "人教版"
                and loc.get("vol") == "八下" and "液体" in o["definition"],
                f"id={o and o['id']} loc={loc.get('edition')}/{loc.get('vol')}")
    record("C02", "kg_card", "按名字取「浮力」(rjb)：id 解析对、人教版八下", c02)

    def c03():
        o, e, t = card("kx", "kx:s6-1a:我们怎样知道")
        return (not e and o["name"] == "用感官观察" and "感官" in o["definition"]
                and len(o.get("questions") or []) == 1
                and o["questions"][0]["nodeId"] == "kx:s6-1a:我们怎样知道",
                f"name={o and o['name']} q={len((o or {}).get('questions') or [])}")
    record("C03", "kg_card", "kx 用感官观察：定义/附带题目", c03)

    record("C04", "kg_card", "不存在的概念 → isError「找不到概念」（拒答不编造）",
           lambda: (lambda r: (r[1] is True and "找不到概念" in r[2], f"isError={r[1]} text={r[2][:50]}"))(
               mcp.call_tool("kg_card", {"version": "sh", "concept": "量子纠缠奶茶"})))

    def c05():
        o, e, t = card("sh", "math_9a_rjb_cpt16")
        need = {"version", "id", "name", "grade", "book", "definition", "formulas",
                "figures", "quotes", "location", "prereqs", "prereq_total",
                "successors", "successor_total", "questions"}
        return (not e and set(o or {}) == need, f"keys={sorted((o or {}).keys())}")
    record("C05", "kg_card", "返回结构 15 个字段齐全", c05)

    record("C06", "kg_card", "sh chemistry_xzxbx3_rjb_cpt329（ATP）→ 沪科版选必一",
           lambda: (lambda r: (not r[1] and r[0]["id"] == "chemistry_xzxbx3_rjb_cpt329"
                               and r[0]["location"]["edition"] == "沪科版"
                               and r[0]["location"]["vol"] == "选必一",
                               f"loc={(r[0] or {}).get('location', {}).get('edition')}/{(r[0] or {}).get('location', {}).get('vol')}"))(
               card("sh", "chemistry_xzxbx3_rjb_cpt329")))

    record("C07", "kg_card", "同一个 id 在 rjb → 选必三（版本边界）",
           lambda: (lambda r: (not r[1] and r[0]["location"]["vol"] == "选必三"
                               and r[0]["location"]["edition"] == "人教版",
                               f"loc={(r[0] or {}).get('location', {}).get('edition')}/{(r[0] or {}).get('location', {}).get('vol')}"))(
               card("rjb", "chemistry_xzxbx3_rjb_cpt329")))

    record("C08", "kg_card", "缺 concept 参数 → isError 兜底",
           lambda: (lambda r: (r[1] is True, f"isError={r[1]} text={r[2][:50]}"))(
               mcp.call_tool("kg_card", {"version": "sh"})))

    # ── kg_prereq_closure（7）────────────────────────────────
    record("R01", "kg_prereq_closure", "sh 二次函数 depth=1 → 只有「函数」depth=1",
           lambda: (lambda r: (not r[1] and r[0]["count"] == 1
                               and r[0]["prereqs"] == [{"id": "math_8b_rjb_cpt43", "name": "函数", "depth": 1}],
                               f"{r[0]}"))(
               mcp.call_tool("kg_prereq_closure", {"version": "sh", "concept": "math_9a_rjb_cpt16", "depth": 1})))

    def r02():
        o, e, t = mcp.call_tool("kg_prereq_closure", {"version": "rjb", "concept": "math_9a_rjb_cpt1"})
        names = sorted(p["name"] for p in (o or {}).get("prereqs") or [])
        ids = [p["id"] for p in (o or {}).get("prereqs") or []]
        want = sorted(["乘方", "一元一次方程", "整式方程", "一次函数", "建立数学模型"])
        return (not e and o["count"] == 5 and names == want and len(set(ids)) == len(ids)
                and all(isinstance(p["depth"], int) and p["depth"] >= 1 for p in o["prereqs"]),
                f"count={o and o['count']} names={names}")
    record("R02", "kg_prereq_closure", "rjb 一元二次方程：闭包 5 个前置（名字/深度/无重复）", r02)

    def r03():
        o, e, t = mcp.call_tool("kg_prereq_closure", {"version": "rjb", "concept": "math_9a_rjb_cpt1", "depth": 1})
        return (not e and o["count"] == 5 and all(p["depth"] == 1 for p in o["prereqs"]),
                f"count={o and o['count']} depths={sorted({p['depth'] for p in (o or {}).get('prereqs') or []})}")
    record("R03", "kg_prereq_closure", "rjb 一元二次方程 depth=1 → 5 个直接前置、深度全为 1", r03)

    def r04():
        o, e, t = mcp.call_tool("kg_prereq_closure", {"version": "kx", "concept": "kx:s6-2b:月亮"})
        names = {p["name"] for p in (o or {}).get("prereqs") or []}
        return (not e and o["count"] == 2 and names == {"太阳位置的变化", "太阳和月球"},
                f"count={o and o['count']} names={names}")
    record("R04", "kg_prereq_closure", "kx 月相 → 2 个前置", r04)

    def r05():
        o, e, t = mcp.call_tool("kg_prereq_closure", {"version": "kx", "concept": "kx:s6-1a:我们怎样知道"})
        return (not e and o["count"] == 0 and o["prereqs"] == [],
                f"count={o and o['count']} prereqs={o and o.get('prereqs')}")
    record("R05", "kg_prereq_closure", "kx 用感官观察 → count 0 / prereqs []（不编前置）", r05)

    record("R06", "kg_prereq_closure", "不存在的概念 → isError",
           lambda: (lambda r: (r[1] is True, f"isError={r[1]}"))(
               mcp.call_tool("kg_prereq_closure", {"version": "sh", "concept": "量子纠缠奶茶"})))

    record("R07", "kg_prereq_closure", "结构字段：target{id,name} / count / prereqs",
           lambda: (lambda r: (not r[1] and set(r[0]) == {"target", "count", "prereqs"}
                               and r[0]["target"] == {"id": "math_9a_rjb_cpt16", "name": "二次函数"},
                               f"keys={sorted((r[0] or {}).keys())} target={(r[0] or {}).get('target')}"))(
               mcp.call_tool("kg_prereq_closure", {"version": "sh", "concept": "math_9a_rjb_cpt16", "depth": 1})))

    # ── kg_questions（8）────────────────────────────────────
    def q01():
        o, e, t = mcp.call_tool("kg_questions", {"version": "sh", "concept": "biology_7a_rjb_cpt17"})
        q = next((x for x in o or [] if x["id"] == "sh_a_0"), None)
        if not q:
            return False, f"n={len(o or [])} ids={[x['id'] for x in (o or [])][:3]}"
        return (not e and len(o) >= 1 and q["answer"] == "C"
                and q["options"][LETTERS.index(q["answer"])] == "环境中影响生物的生活和分布的因素叫做＿＿。",
                f"n={len(o)} q={q['id']} ans={q['answer']}")
    record("Q01", "kg_questions", "sh 生态因素：题目 sh_a_0 存在，答案字母与选项对得上", q01)

    record("Q02", "kg_questions", "kx 月相：kx_c_18，答案 D = 「月相」",
           lambda: (lambda r: (not r[1] and any(x["id"] == "kx_c_18" and x["answer"] == "D"
                                                and x["options"][3] == "月相" for x in r[0] or []),
                               f"{[(x['id'], x['answer']) for x in (r[0] or [])]}"))(
               mcp.call_tool("kg_questions", {"version": "kx", "concept": "kx:s6-2b:月亮"})))

    record("Q03", "kg_questions", "sh 二次函数 本身无题 → []（include_prereqs 默认 false）",
           lambda: (lambda r: (not r[1] and r[0] == [], f"got={r[0]}"))(
               mcp.call_tool("kg_questions", {"version": "sh", "concept": "math_9a_rjb_cpt16"})))

    def q04():
        o, e, t = mcp.call_tool("kg_questions", {"version": "sh", "concept": "math_9a_rjb_cpt1",
                                                  "include_prereqs": True})
        ids = sorted(x["id"] for x in o or [])
        nodes = {x["nodeId"] for x in o or []}
        return (not e and ids == ["sh_a_74", "sh_a_82"] and "math_9a_rjb_cpt1" not in nodes,
                f"ids={ids} nodes={nodes}")
    record("Q04", "kg_questions", "sh 一元二次方程 include_prereqs=true → 拿到前置的 2 道题", q04)

    record("Q05", "kg_questions", "limit=1 生效（include_prereqs=true）",
           lambda: (lambda r: (not r[1] and len(r[0] or []) == 1, f"len={len(r[0] or [])}"))(
               mcp.call_tool("kg_questions", {"version": "sh", "concept": "math_9a_rjb_cpt1",
                                              "include_prereqs": True, "limit": 1})))

    record("Q06", "kg_questions", "没题的概念 → [] 非错误（不硬出题）",
           lambda: (lambda r: (not r[1] and r[0] == [], f"got={r[0]}"))(
               mcp.call_tool("kg_questions", {"version": "rjb", "concept": "physics_8b_rjb_cpt51"})))

    record("Q07", "kg_questions", "不存在的概念 → isError",
           lambda: (lambda r: (r[1] is True, f"isError={r[1]}"))(
               mcp.call_tool("kg_questions", {"version": "sh", "concept": "量子纠缠奶茶"})))

    def q08():
        o, e, t = mcp.call_tool("kg_questions", {"version": "sh", "concept": "biology_7a_rjb_cpt17"})
        q = (o or [{}])[0]
        need = {"id", "type", "edition", "nodeId", "concept", "stem", "options", "answer",
                "explanation", "from"}
        return (not e and need <= set(q) and len(q.get("options") or []) == 4,
                f"missing={sorted(need - set(q))}")
    record("Q08", "kg_questions", "题目结构字段齐全（含 options 4 项/answer/explanation/from）", q08)

    # ── 兜底（1）────────────────────────────────────────────
    record("E01", "dispatch", "未知工具名 → isError（不崩溃）",
           lambda: (lambda r: (r[1] is True, f"isError={r[1]} text={r[2][:60]}"))(
               mcp.call_tool("kg_unknown_tool", {})))

    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()

    t0 = time.time()
    mcp = MCP()
    try:
        rows = run_cases(mcp)
    finally:
        mcp.close()

    passed = sum(1 for r in rows if r[3])
    by_tool = collections.OrderedDict()
    for cid, tool, name, ok, detail, ms in rows:
        s = by_tool.setdefault(tool, [0, 0])
        s[0] += 1
        if ok:
            s[1] += 1

    if not a.quiet:
        for cid, tool, name, ok, detail, ms in rows:
            print(f"  {'✓' if ok else '✗'} {cid} [{tool}] {name}")
            if not ok:
                print(f"      {detail[:160]}")
    print(f"\nMCP 工具级评测：通过 {passed} / {len(rows)}（{time.time() - t0:.1f}s）")
    for tool, (n, okn) in by_tool.items():
        print(f"  {tool:18s} {okn}/{n}")

    report = {
        "generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "server": "src/kg_query.py mcp（stdio JSON-RPC 2024-11-05）",
        "summary": {"total": len(rows), "passed": passed,
                    "accuracy": round(passed / max(len(rows), 1), 4),
                    "by_tool": {k: {"n": v[0], "ok": v[1]} for k, v in by_tool.items()}},
        "cases": [{"id": cid, "tool": tool, "name": name, "ok": ok, "detail": detail,
                   "ms": ms} for cid, tool, name, ok, detail, ms in rows],
    }
    out = pathlib.Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"基线 → {out.relative_to(BASE) if str(out).startswith(str(BASE)) else out}")
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
