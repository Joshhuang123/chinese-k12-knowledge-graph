#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
按站点和稳定节点 ID 生成题库。原句和图谱定义单独标注。
干扰项限同学科，优先同册，不足时跳过。

⚠️ 第一版做过，两处都是**设计缺陷**（不是实现 bug）：
  ① 选项重复 —— 同一本书同一概念被重复选中
  ② **题干泄露答案** —— 教材的定义句本来含概念名
     （「几个单项式的和叫做整式」），学生不看选项就知道是哪个
     ②的修法：**把概念名挖空**（「几个单项式的和叫做____」）
     —— 这一步同时解决了两个方向的泄露

两种题型
--------
**A. 定义配对（正→反）**
    「下面哪一句是教材给「X」下的定义？」
    1 句真定义（X 已挖空）+ 3 句别的概念的真定义（也挖空了各自的名字）

**B. 概念配对（反→正）**
    「教材里说『……』——说的是哪个概念？」
    用**提及句**（教材提到了这个概念但没给它下定义），概念名挖空

质量闸（不合就丢弃，宁缺毋滥）
----------------------------
  · 句子要**完整**（长度 12–120 字，括号配对）
  · **不能有 OCR 残骸**（连续点+页码、孤立公式残片、半截句）
  · 定义句**必须含该概念名**（不含就不是它的定义）
  · 题干和**每一个选项**都不能泄露答案
  · 四个选项**互不相同**

跑:  python3 src/build_learn_questions.py
输出: data/learn-questions.jsonl
"""
import collections
import json
import pathlib
import random
import re
import sys

BASE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "src"))

VERSIONS = [("sh", "沪教版/沪科版"), ("rjb", "人教版"), ("kx", "小学科学")]
OUT = BASE / "data" / "learn-questions.jsonl"

MIN_LEN = 12
MAX_LEN = 120
MASK = "＿＿"


def load(tag):
    txt = (BASE / "data" / f"learn-{tag}.js").read_text(encoding="utf-8")
    return json.loads(txt[txt.index("=") + 1:].rstrip().rstrip(";"))


def clean_quote(t: str) -> str:
    t = re.sub(r"\s+", " ", t or "").strip()
    t = re.sub(r"上海教育出版社|上海科学技术出版社|人民教育出版社", "", t).strip()
    return t


# 句子开头/结尾出现这些字 → 一定是**上一栏/上一页续接的半截句**
# （实测「时所放出的＿＿叫做该物质的燃烧炊」开头就是个「时」）
FRAG_HEAD = set("的和与及或则就也都更最不没很把被让使将对于从向到在为是有个只")
FRAG_TAIL = set("的和与及或则就也都更最不没很把被让使将对于从向到在为是有个只时")
# 定义标志 —— 「哪一句是定义」这种题，四个选项都该是定义句
DEF_VERB = ("叫做", "称为", "叫作", "是指", "就是", "我们把", "规定")
# ⚠️ 「被称为」**不算**定义标志 —— 那是**别的概念**的定义句，
#    不是这句自己在定义东西（实测「…曾经被称为『碳水化合物』」）。


def is_broken(t: str) -> bool:
    """OCR 残骸检测 —— 宁可漏，不要出一道废题。"""
    if not (MIN_LEN <= len(t) <= MAX_LEN):
        return True
    # 半截句：开头或结尾是虚词/介词
    if t[0] in FRAG_HEAD or t[-1] in FRAG_TAIL:
        return True
    # **截断**：句子没以句号/括号收尾，说明后面还有半句被 OCR 丢了
    # （实测「…保护生物多样性就是保护」—— 整句被切断）
    if not re.search(r"[。．)）\"”]$", t):
        return True
    # 句中夹单个大写字母（OCR 把汉字读坏了：「昌Ra」「炊，习惯」）
    if re.search(r"[一-鿿][A-Z]", t):
        return True
    # 开头是标点 → 上一句的尾巴接过来了（实测「(boiling).液体沸腾时的温度叫做…」）
    if t[0] in ").,，。、：:；;\"“":
        return True
    # 开头是题号 → 例题不是定义句（实测「(1)试从葡欧糖的分子组成解释…」）
    if re.match(r"^[（(]?\d+[）).、]", t):
        return True
    if re.search(r"\.{3,}\s*\d+", t):          # 目录残骸
        return True
    if t.count("（") != t.count("）") or t.count("(") != t.count(")"):
        return True
    # 公式残骸：出现 =、^、\、下标数字堆
    if re.search(r"\\[a-zA-Z]+|\\\\", t):
        return True
    if re.search(r"[=^]", t):
        return True
    # 半截句：以逗号/顿号/连词结尾
    if t[-1] in "，、,：:和与而且或则":
        return True
    # 明显的残句：出现「。.」后紧跟半个词（OCR 断字）
    if re.search(r"[一-鿿][.．][一-鿿]", t):
        return True
    # 题干腔（不是定义，是练习指令）
    if re.match(r"^(例|练习|习题|复习|思考与练习|小组讨论|探究)\s*[0-9一二三四五六七八九十]", t):
        return True
    if "下列" in t or "不正确的是" in t or "正确的是" in t:
        return True
    return False


def def_anchor(t: str, name: str) -> bool:
    """这个概念**是不是这句定义的宾语**？

    必须满足：定义动词后面紧跟概念名。
    「动能、重力势能和弹性势能统称为机械能。」✓
    「由两种元素组成的化合物中,其中一种元素是氧元素的叫做氧化物。」✓
    「如果两个数互素,那么它们的最大公因数就是1。」（概念名是「因数」，
      句中却是「最大公因数」——**定义的不是它**）✗

    ⚠️ 少了这一道，教材原话里 `def` 标记不准的句子会混进来 ——
    实测「因数」题的答案竟是「最大公＿＿就是1」。
    """
    for v in DEF_VERB:
        i = t.find(v)
        while i >= 0:
            if v == "称为" and i > 0 and t[i - 1] == "被":
                i = t.find(v, i + 1)
                continue
            rest = t[i + len(v):].lstrip()
            if rest.startswith(name):
                return True
            i = t.find(v, i + 1)
    return False


def is_def_shape(t: str) -> bool:
    """这句是不是**定义句的形态**？

    定义动词（叫做/称为/是指…）必须出现在后半段 ——
    动词在前面的是「××叫做××」的例句，不是定义句。
    「哪一句是定义」这种题，四个选项都必须是定义句才成立。
    """
    # 「被称为」不算（见 DEF_VERB 注释）
    pos = -1
    for v in DEF_VERB:
        # 同一个动词句里可能出现多次（「被称为…；称为…」）——
        # 只 find 一次的话，前面那个「被称为」会把后面真正的「称为」挡掉。
        i = t.find(v)
        while i >= 0:
            # 「被称为X」里的「称为」不算
            if v == "称为" and i > 0 and t[i - 1] == "被":
                i = t.find(v, i + 1)
                continue
            if pos < 0 or i < pos:
                pos = i
            break
    return pos >= 0 and pos >= len(t) * 0.45


def core_name(nm: str) -> str:
    """概念的核心词 —— 去掉修饰后缀。

    「三角形的外角」→ 「三角形」
    「一元二次方程的一般形式」→ 「一元二次方程」

    ⚠️ 放宽了名字，**定义动词的位置检查不能放宽** ——
    实测放宽后出现「pH 越小溶液酸性越强」被挖空、
    「DNA 上有指导生物发育的全部信息」被挖空这类废题。
    """
    m = re.match(r"^(.*?)的[^的]{1,8}$", nm or "")
    if m and len(m.group(1)) >= 2:
        return m.group(1)
    return nm


def mask_name(t: str, name: str) -> str:
    """把概念名挖空 —— 这是防泄露的关键一步。"""
    if not name or len(name) < 2:
        return t
    out = t.replace(name, MASK)
    # 概念名常带括号补充，先挖长的再挖短的
    m = re.match(r"^(.+?)[（(]", name)
    if m and len(m.group(1)) >= 2:
        out = out.replace(m.group(1), MASK)
    return out


def leaks(quote: str, concept: str) -> bool:
    """题干/定义句里有没有泄露概念名。"""
    return bool(concept) and len(concept) >= 2 and concept in quote


def build(tag):
    D = load(tag)
    nodes = D["nodes"]
    by_id = {n["id"]: n for n in nodes}
    if len(by_id) != len(nodes):
        raise ValueError("节点 ID 重复")

    defs, mentions = {}, {}
    graph_ids = set()      # 定义来自「图谱定义」而不是「教材原话」的概念
    for n in nodes:
        for r in (n.get("rd") or []):
            t = clean_quote(r["t"])
            if is_broken(t):
                continue
            if r.get("def"):
                # 定义句必须**含该概念名**，否则不是它的定义
                if not leaks(t, n["n"]):
                    continue
                # 还要有**定义标志**（叫做/称为/是指…）——
                # 「哪一句是定义」这种题，四个选项都该是定义句才成立。
                if not any(v in t for v in DEF_VERB):
                    continue
                # 定义动词必须在**后半段** —— 动词在前面的句子多半是
                # 「××叫做××」的例句，不是定义句。
                # （「代公民,应当理解每种生物都有存在的价值,保护生物多样性就是保护」
                #  就没有定义动词，属于例句，挖空后不是定义句形态）
                if not is_def_shape(t):
                    continue
                # **这个概念必须就是这句定义的宾语**（定义动词后面紧跟它）
                if not def_anchor(t, n["n"]):
                    continue
                # 挖空后**只能有一个空** —— 挖掉多个说明句子里有别的概念，
                # 那种题填回去也不知道填哪个
                if mask_name(t, n["n"]).count(MASK) != 1:
                    continue
                if n["id"] not in defs:
                    defs[n["id"]] = t
            else:
                if leaks(t, n["n"]):
                    continue
                if n["id"] not in mentions:
                    mentions[n["id"]] = t

    # ── 图谱定义（第二个来源）────────────────────────────────
    # 教材原话层大量句子是**截断的**（OCR 从页面切出来的段落不完整，
    # 实测沪教 732 条定义句被「没以句号收尾」挡掉）。
    # 图谱定义是上游写的完整句，干净得多 —— 但它**不是教材原话**，
    # 所以题目来源必须标「图谱定义」，不能混进「教材定义句」。
    for n in nodes:
        d = n.get("d")
        if not d or n["id"] in defs:
            continue
        c = core_name(n["n"])
        if c not in d or not def_anchor(d, c):
            continue
        if mask_name(d, c).count(MASK) != 1:
            continue
        if is_broken(d):
            continue
        defs[n["id"]] = d
        graph_ids.add(n["id"])

    pool_def = sorted(defs.items())
    pool_men = sorted(mentions.items())

    # ── 题型 C：学习内容摘要配对（小学科学）──────────────────
    # kx 没有「教材原话层」（rd 为空 → 上面两个池子都是 0）。
    # 小学科学的教材页 OCR 第一句摘要在 `d` 里
    # （「观察蚂蚁，认识触角、眼、足等外形特征」）——
    # 用它出「描述 → 概念」的配对题，这是 kx 目前唯一的题源。
    desc_pool = []
    if tag == "kx":
        for n in nodes:
            dd = (n.get("d") or "").strip()
            if not (8 <= len(dd) <= 120):
                continue
            if re.search(r"\\[A-Za-z]+|\\\\", dd):
                continue
            nm = n["n"]
            masked = mask_name(dd, nm)
            # mask_name 对单字概念名不挖（阈值 len≥2）—— 这里手工挖掉一次
            if masked == dd and len(nm) < 2 and dd.count(nm) == 1:
                masked = dd.replace(nm, MASK)
            if masked.count(MASK) > 1:
                continue
            if masked == dd and nm in dd:
                continue
            # 摘要里提到了别的概念名 → 会误导，跳过
            if any(x["n"] != nm and len(x["n"]) >= 2 and x["n"] in dd for x in nodes):
                continue
            desc_pool.append((n["id"], dd, masked))
    desc_pool.sort()

    if len(pool_def) < 8 and not desc_pool:
        return [], 0, 0, 0, 0

    rng = random.Random(20261027)
    out = []
    stats = collections.Counter()

    def distractors(target, text, k=3):
        same, others = [], []
        for uid, quote in pool_def:
            other = by_id[uid]
            if other['s'] != target['s'] or other['n'] == target['n']:
                continue
            if quote == text or leaks(quote, target['n']) or leaks(text, other['n']):
                continue
            (same if other['b']==target['b'] else others).append((other['n'],quote))
        rng.shuffle(same)
        rng.shuffle(others)
        result = []
        for name, quote in same+others:
            if all(name!=old and quote!=q for old,q in result):
                result.append((name, quote))
            if len(result)==k:
                break
        return result

    # ── 题型 A：定义配对（正→反）──
    for uid, q in pool_def:
        n = by_id[uid]
        nm = n["n"]
        ds = distractors(n, q, 3)
        if len(ds) < 3:
            stats["A 干扰项不够"] += 1
            continue
        masked_t = mask_name(q, nm)
        opts = [masked_t] + [mask_name(dq, dnm) for dnm, dq in ds]
        if len(set(opts)) != 4:
            stats["A 选项重复"] += 1
            continue
        # 挖空后题干不能泄露（挖空本身不泄露，但要确认没有第二处出现）
        if leaks(masked_t, nm) or any(leaks(o, nm) for o in opts[1:]):
            stats["A 泄露答案"] += 1
            continue
        order = list(range(4))
        rng.shuffle(order)
        letters = "ABCD"
        out.append({
            "id": f"{tag}_a_{len(out)}",
            "type": "choice",
            "edition": tag, "nodeId": uid,
            "concept": nm,
            "grade": n.get("g"),
            "book": n.get("b", ""),
            "stem": f"哪一句解释了「{nm}」？（{MASK} 表示被隐去的概念）",
            "options": [opts[i] for i in order],
            "answer": letters[order.index(0)],
            "explanation": (f"教材原话：「{q}」" if uid not in graph_ids
                            else f"图谱定义：「{q}」"),
            "from": "图谱定义" if uid in graph_ids else "教材定义句",
        })
        stats["A 定义配对"] += 1

    # ── 题型 B：概念配对（反→正）──
    for uid, q in pool_men:
        n = by_id[uid]
        nm = n["n"]
        masked_q = mask_name(q, nm)
        if masked_q.count(MASK) != 1:
            continue
        key = (n.get("b"), n.get("s"))
        cands = [x["n"] for x in nodes
                 if (x.get("b"), x.get("s")) == key and x["n"] != nm]
        if len(cands) < 3:
            cands = [x["n"] for x in nodes if x.get("s") == n.get("s") and x["n"] != nm]
        rng.shuffle(cands)
        picked = []
        for c in cands:
            if c and len(c) >= 2 and c in masked_q:
                continue
            if c in picked:
                continue
            picked.append(c)
            if len(picked) >= 3:
                break
        if len(picked) < 3:
            stats["B 干扰项不够"] += 1
            continue
        opts = [nm] + picked
        if len(set(opts)) != 4:
            stats["B 选项重复"] += 1
            continue
        order = list(range(4))
        rng.shuffle(order)
        letters = "ABCD"
        out.append({
            "id": f"{tag}_b_{len(out)}",
            "type": "choice",
            "edition": tag, "nodeId": uid,
            "concept": nm,
            "grade": n.get("g"),
            "book": n.get("b", ""),
            "stem": f"教材里有这样一句话：「{masked_q}」——说的是哪个概念？（{MASK} 是教材里被挖掉的部分）",
            "options": [opts[i] for i in order],
            "answer": letters[order.index(0)],
            "explanation": f"这句在教材里说的是「{nm}」。",
            "from": "教材提及句",
        })
        stats["B 概念配对"] += 1

    # ── 题型 C：学习内容摘要配对（小学科学）──
    for uid, dd, masked in desc_pool:
        n = by_id[uid]
        nm = n["n"]
        # 干扰项：同年级优先，其次全站；不能是题干里出现过的词（会误选）
        same, others = [], []
        for x in nodes:
            if x["id"] == uid or len(x["n"]) < 2:
                continue
            other_nm = x["n"]
            if other_nm in dd or other_nm == nm or nm in other_nm:
                continue
            (same if x.get("g") == n.get("g") else others).append(other_nm)
        rng.shuffle(same)
        rng.shuffle(others)
        picked = []
        for c in same + others:
            if c in picked:
                continue
            picked.append(c)
            if len(picked) >= 3:
                break
        if len(picked) < 3:
            stats["C 干扰项不够"] += 1
            continue
        opts = [nm] + picked
        if len(set(opts)) != 4:
            stats["C 选项重复"] += 1
            continue
        order = list(range(4))
        rng.shuffle(order)
        letters = "ABCD"
        hint = f"（{MASK} 处隐去了概念名）" if masked != dd else ""
        out.append({
            "id": f"{tag}_c_{len(out)}",
            "type": "choice",
            "edition": tag, "nodeId": uid,
            "concept": nm,
            "grade": n.get("g"),
            "book": n.get("b", ""),
            "stem": f"教材里这样描述一项学习内容：「{masked}」——它说的是哪个概念？{hint}",
            "options": [opts[i] for i in order],
            "answer": letters[order.index(0)],
            "explanation": f"教材原话：「{dd}」",
            "from": "教材摘要",
        })
        stats["C 概念配对"] += 1

    return out, len(pool_def), len(pool_men), len(pool_def) + len(pool_men), len(desc_pool)


def main() -> int:
    allq = []
    for tag, label in VERSIONS:
        qs, nd, nm_, _, ndesc = build(tag)
        extra = f" · 摘要 {ndesc}" if ndesc else ""
        print(f"[{tag}] {label}：可用定义句 {nd} · 提及句 {nm_}{extra} → {len(qs)} 道题")
        allq += qs

    OUT.write_text("".join(json.dumps(q, ensure_ascii=False) + "\n" for q in allq), encoding="utf-8")
    OUT.with_suffix(".js").write_text(
        "window.LEARN_QUESTIONS=" + json.dumps(allq, ensure_ascii=False, separators=(",",":")) + ";\n",
        encoding="utf-8")
    print(f"\n{len(allq)} 道题 → {OUT.relative_to(BASE)}")
    for k, v in sorted(collections.Counter((q["edition"], q["from"]) for q in allq).items()):
        print(f"  {k[0]:4s} {k[1]:8s} {v:5d}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
