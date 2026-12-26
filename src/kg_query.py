#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
给 agent 用的只读查询层：**零依赖 CLI + stdio MCP Server**。

读 `data/learn-{sh,rjb,kx}.js` + `data/learn-questions.js`（入库的静态数据层），
不碰网络、不写文件。同一个模块既能命令行用，也能当 MCP server 挂给 agent：

    python3 src/kg_query.py search "二次函数" --version sh
    python3 src/kg_query.py card  <概念id或名字> --version sh
    python3 src/kg_query.py prereq <概念id或名字> --version sh
    python3 src/kg_query.py questions <概念id或名字> --version sh
    python3 src/kg_query.py stats --version sh
    python3 src/kg_query.py mcp            # stdio MCP server（JSON-RPC）
    python3 src/kg_query.py selftest

MCP 工具：kg_search / kg_card / kg_prereq_closure / kg_questions
版本：sh（沪教版/沪科版）· rjb（人教版初中高中）· kx（小学科学）
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
from functools import lru_cache

BASE = pathlib.Path(__file__).resolve().parent.parent
DATA = BASE / "data"
VERSIONS = ("sh", "rjb", "kx")
VERSION_LABEL = {"sh": "沪教版/沪科版", "rjb": "人教版·初中高中", "kx": "小学科学"}


# ── 数据装载（与页面同一份静态数据）───────────────────────────
def _load_js(path: pathlib.Path):
    txt = path.read_text(encoding="utf-8")
    return json.loads(txt.split("=", 1)[1].strip().rstrip(";"))


@lru_cache(maxsize=None)
def load_version(version: str):
    if version not in VERSIONS:
        raise ValueError(f"未知版本：{version}（可选：{', '.join(VERSIONS)}）")
    return _load_js(DATA / f"learn-{version}.js")


@lru_cache(maxsize=1)
def load_questions():
    p = DATA / "learn-questions.js"
    if not p.exists():
        return []
    return _load_js(p)


@lru_cache(maxsize=None)
def _index(version: str):
    data = load_version(version)
    nodes = data["nodes"]
    by_i = {n["i"]: n for n in nodes}
    by_id = {n["id"]: n for n in nodes}
    by_name = {}
    for n in nodes:
        by_name.setdefault(n["n"], n)
    qs = [q for q in load_questions() if q.get("edition") == version]
    q_by_node = {}
    for q in qs:
        q_by_node.setdefault(q.get("nodeId"), []).append(q)
    return {"data": data, "nodes": nodes, "by_i": by_i, "by_id": by_id,
            "by_name": by_name, "q_by_node": q_by_node, "questions": qs}


def resolve(version: str, key: str):
    """概念 id 或名字 → 节点（找不到返回 None）。"""
    ix = _index(version)
    if key in ix["by_id"]:
        return ix["by_id"][key]
    if key in ix["by_name"]:
        return ix["by_name"][key]
    # 名字只写了核心词时，找唯一包含匹配
    hits = [n for n in ix["nodes"] if key and key in n["n"]]
    if len(hits) == 1:
        return hits[0]
    return None


def search(version: str, query: str, limit: int = 10):
    ix = _index(version)
    q = (query or "").strip()
    if not q:
        return []
    ql = q.lower()
    hits = [n for n in ix["nodes"] if q in n["n"] or ql in n["n"].lower()]
    return [{"id": n["id"], "name": n["n"], "grade": n.get("g"), "book": n.get("b", "")}
            for n in hits[:limit]]


def _loc_summary(n: dict) -> dict:
    loc = n.get("loc") or {}
    secs = loc.get("sec") or []
    return {
        "edition": loc.get("ed") or "",
        "vol": loc.get("vol") or "",
        "book": loc.get("bk") or "",
        # data/learn-*.js 里 loc.sec 的键是短的 c/cn/s/sn/p（build_learn_site 的存法），
        # 兼容长键 chapter/chapterName/section/sectionName/page
        "sections": [{"chapter": f"{s.get('c', s.get('chapter', ''))} {s.get('cn', s.get('chapterName', ''))}".strip(),
                      "section": f"{s.get('s', s.get('section', ''))} {s.get('sn', s.get('sectionName', ''))}".strip(),
                      "page": s.get("p", s.get("page"))} for s in secs[:4]],
    }


def card(version: str, key: str):
    ix = _index(version)
    n = resolve(version, key)
    if n is None:
        raise KeyError(f"找不到概念：{key}（版本 {version}）")
    by_i = ix["by_i"]

    def lite(entry):
        i, nm = entry[0], entry[1]
        node = by_i.get(i) or {}
        return {"id": node.get("id") or "", "name": nm}

    rd = [{"text": r.get("t", ""), "page": r.get("p"), "kind": r.get("k"),
           "definition": bool(r.get("def"))} for r in (n.get("rd") or [])]
    qs = ix["q_by_node"].get(n["id"], [])
    return {
        "version": version,
        "id": n["id"], "name": n["n"], "grade": n.get("g"), "book": n.get("b", ""),
        "definition": n.get("d", ""),
        "formulas": n.get("f") or [],
        "figures": n.get("fg") or [],
        "quotes": rd,
        "location": _loc_summary(n),
        "prereqs": [lite(e) for e in (n.get("pre") or [])],
        "prereq_total": n.get("preN") or len(n.get("pre") or []),
        "successors": [lite(e) for e in (n.get("suc") or [])],
        "successor_total": n.get("sucN") or len(n.get("suc") or []),
        "questions": qs,
    }


def prereq_closure(version: str, key: str, depth: int | None = None):
    """先修闭包：BFS（先修的深度 = 离目标的层数）。返回由近到远、每层内的顺序稳定。"""
    ix = _index(version)
    target = resolve(version, key)
    if target is None:
        raise KeyError(f"找不到概念：{key}（版本 {version}）")
    by_i = ix["by_i"]
    seen = {target["i"]: 0}
    order = []
    queue = [target["i"]]
    for h in range(len(queue)):
        ci = queue[h]
        d = seen[ci]
        if depth is not None and d >= depth:
            continue
        cn = by_i.get(ci) or {}
        for e in (cn.get("pre") or []):
            pi = e[0]
            if pi in seen or pi not in by_i:
                continue
            seen[pi] = d + 1
            order.append(pi)
            queue.append(pi)
    out = []
    for pi in sorted(order, key=lambda i: (seen[i], i)):
        nn = by_i[pi]
        out.append({"id": nn["id"], "name": nn["n"], "depth": seen[pi]})
    return {"target": {"id": target["id"], "name": target["n"]},
            "count": len(out), "prereqs": out}


def questions(version: str, key: str, include_prereqs: bool = False, limit: int = 20):
    ix = _index(version)
    n = resolve(version, key)
    if n is None:
        raise KeyError(f"找不到概念：{key}（版本 {version}）")
    out = []
    if include_prereqs:
        cl = prereq_closure(version, key)
        for p in cl["prereqs"]:
            for q in ix["q_by_node"].get(p["id"], []):
                out.append(q)
    for q in ix["q_by_node"].get(n["id"], []):
        out.append(q)
    return out[:limit]


def stats(version: str):
    ix = _index(version)
    nodes = ix["nodes"]
    return {
        "version": version, "label": VERSION_LABEL.get(version, version),
        "nodes": len(nodes),
        "with_definition": sum(1 for n in nodes if n.get("d")),
        "with_quotes": sum(1 for n in nodes if n.get("rd")),
        "questions": len(ix["questions"]),
        "question_concepts": len(ix["q_by_node"]),
    }


# ── MCP (stdio JSON-RPC) ───────────────────────────────────
TOOLS = [
    {
        "name": "kg_search",
        "description": "搜索中文 K12 知识图谱里的知识点（按名字包含匹配）。版本：sh 沪教版/沪科版，rjb 人教版初中高中，kx 小学科学。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "要搜的名字，如 二次函数 / 浮力"},
                "version": {"type": "string", "enum": list(VERSIONS), "default": "sh"},
                "limit": {"type": "integer", "default": 10},
            },
            "required": ["query"],
        },
    },
    {
        "name": "kg_card",
        "description": "取一个知识点的学习卡：定义 / 公式 / 教材原话（带页码）/ 教材位置 / 先修与后继 / 练习题（含答案与解析）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "concept": {"type": "string", "description": "概念 id 或名字"},
                "version": {"type": "string", "enum": list(VERSIONS), "default": "sh"},
            },
            "required": ["concept"],
        },
    },
    {
        "name": "kg_prereq_closure",
        "description": "按先修边做 BFS，返回一个知识点的全部前置概念（按深度从近到远，depth=1 是直接前置）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "concept": {"type": "string", "description": "概念 id 或名字"},
                "version": {"type": "string", "enum": list(VERSIONS), "default": "sh"},
                "depth": {"type": "integer", "description": "最多往下几层（不填 = 全部）"},
            },
            "required": ["concept"],
        },
    },
    {
        "name": "kg_questions",
        "description": "取一个知识点（可选包含它的前置）的练习题：题干、选项、答案、解析、来源。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "concept": {"type": "string", "description": "概念 id 或名字"},
                "version": {"type": "string", "enum": list(VERSIONS), "default": "sh"},
                "include_prereqs": {"type": "boolean", "default": False},
                "limit": {"type": "integer", "default": 20},
            },
            "required": ["concept"],
        },
    },
]


def _call_tool(name: str, args: dict):
    v = args.get("version") or "sh"
    if name == "kg_search":
        return search(v, args.get("query", ""), int(args.get("limit", 10)))
    if name == "kg_card":
        return card(v, args["concept"])
    if name == "kg_prereq_closure":
        depth = args.get("depth")
        return prereq_closure(v, args["concept"], int(depth) if depth is not None else None)
    if name == "kg_questions":
        return questions(v, args["concept"], bool(args.get("include_prereqs", False)),
                         int(args.get("limit", 20)))
    raise ValueError(f"未知工具：{name}")


def _reply(req_id, result=None, error=None):
    msg = {"jsonrpc": "2.0", "id": req_id}
    if error is not None:
        msg["error"] = {"code": -32000, "message": str(error)}
    else:
        msg["result"] = result
    sys.stdout.write(json.dumps(msg, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def serve_mcp():
    """stdio MCP：一行一条 JSON-RPC 消息。只实现 tools + initialize/ping。"""
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception:
            continue
        req_id = req.get("id")
        method = req.get("method")
        params = req.get("params") or {}
        if req_id is None:          # notification（如 notifications/initialized）—— 不回
            continue
        try:
            if method == "initialize":
                _reply(req_id, {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "k12-knowledge-graph", "version": "0.1.0"},
                })
            elif method == "ping":
                _reply(req_id, {})
            elif method == "tools/list":
                _reply(req_id, {"tools": TOOLS})
            elif method == "tools/call":
                name = params.get("name")
                args = params.get("arguments") or {}
                try:
                    data = _call_tool(name, args)
                    _reply(req_id, {"content": [{"type": "text",
                                                 "text": json.dumps(data, ensure_ascii=False)}],
                                    "isError": False})
                except Exception as e:
                    _reply(req_id, {"content": [{"type": "text", "text": f"错误：{e}"}],
                                    "isError": True})
            else:
                _reply(req_id, error=f"不支持的 method：{method}")
        except Exception as e:
            _reply(req_id, error=e)


# ── CLI ────────────────────────────────────────────────────
def _emit(obj, as_json: bool):
    print(json.dumps(obj, ensure_ascii=False, indent=1 if as_json else 0))


def selftest() -> int:
    """自检：核心查询 + MCP 握手/列工具/调用（不依赖网络）。"""
    import subprocess
    bad = 0

    def ck(cond, label):
        nonlocal bad
        print(("  ✓ " if cond else "  ✗ ") + label)
        if not cond:
            bad += 1

    for v in VERSIONS:
        st = stats(v)
        ck(st["nodes"] > 0 and st["questions"] > 0, f"[{v}] 有节点有题：{st['nodes']} 节点 / {st['questions']} 题")
    hits = search("sh", "二次函数")
    ck(any(h["name"] == "二次函数" for h in hits), "search 找得到「二次函数」")
    ck(search("sh", "zzzz不存在") == [], "search 搜不到返回空列表")
    sh = load_version("sh")
    some = next(n for n in sh["nodes"] if n.get("pre"))
    c = card("sh", some["id"])
    ck(c["name"] == some["n"] and isinstance(c["prereqs"], list), "card 按 id 取得到，含 prereqs")
    cl = prereq_closure("sh", some["id"])
    ck(cl["count"] >= 1 and cl["prereqs"][0]["depth"] == 1, "prereq_closure 返回 depth=1 的直接前置")
    qs = questions("sh", "math_9a_rjb_cpt1", include_prereqs=True)
    ck(len(qs) >= 1, f"questions 带 include_prereqs（{len(qs)} 道）")
    # MCP 握手：起一个子进程喂三条消息
    p = subprocess.run(
        [sys.executable, str(pathlib.Path(__file__)), "mcp"],
        input="\n".join([
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}),
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}),
            json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                        "params": {"name": "kg_search", "arguments": {"query": "浮力", "version": "sh"}}}),
        ]) + "\n",
        capture_output=True, text=True, timeout=30, cwd=str(BASE),
    )
    lines = [json.loads(x) for x in p.stdout.splitlines() if x.strip()]
    ck(len(lines) == 3 and lines[0]["result"]["serverInfo"]["name"] == "k12-knowledge-graph",
       "MCP initialize 握手")
    ck(len(lines[1]["result"]["tools"]) == 4
       and {t["name"] for t in lines[1]["result"]["tools"]} ==
       {"kg_search", "kg_card", "kg_prereq_closure", "kg_questions"}, "MCP tools/list 列出 4 个工具")
    ck(lines[2]["result"]["isError"] is False
       and "浮力" in lines[2]["result"]["content"][0]["text"], "MCP tools/call 能调到 kg_search")
    print("\n" + ("全部通过" if not bad else f"{bad} 条不对"))
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser(description="中文 K12 知识图谱 · 只读查询 CLI / MCP")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("search", "card", "prereq", "questions"):
        sp = sub.add_parser(name)
        sp.add_argument("query" if name == "search" else "concept")
        sp.add_argument("--version", "-v", choices=VERSIONS, default="sh")
        if name == "search":
            sp.add_argument("--limit", type=int, default=10)
        if name == "prereq":
            sp.add_argument("--depth", type=int, default=None)
        if name == "questions":
            sp.add_argument("--include-prereqs", action="store_true")
            sp.add_argument("--limit", type=int, default=20)
    st = sub.add_parser("stats")
    st.add_argument("--version", "-v", choices=VERSIONS, default="sh")
    sub.add_parser("mcp")
    sub.add_parser("selftest")
    a = ap.parse_args()

    if a.cmd == "mcp":
        serve_mcp()
        return 0
    if a.cmd == "selftest":
        return selftest()
    if a.cmd == "stats":
        print(json.dumps(stats(a.version), ensure_ascii=False, indent=1))
        return 0
    try:
        if a.cmd == "search":
            out = search(a.version, a.query, a.limit)
        elif a.cmd == "card":
            out = card(a.version, a.concept)
        elif a.cmd == "prereq":
            out = prereq_closure(a.version, a.concept, a.depth)
        else:
            out = questions(a.version, a.concept, a.include_prereqs, a.limit)
    except KeyError as e:
        print(str(e), file=sys.stderr)
        return 1
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
