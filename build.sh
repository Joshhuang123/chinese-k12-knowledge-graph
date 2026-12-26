#!/usr/bin/env bash
#
# 一条命令从上游原件重建主链产物（2026-11-29 补，外部评审 P1）。
#
#   ./build.sh              # data/raw 已就绪时直接重建
#   ./build.sh --force      # 强制重新拉取上游原件（fetch.sh --force）
#
# 产出：index.html + viz/知识图谱3D.html · data/learn-cards.jsonl ·
#       data/DATASETS.json · data.html · quality.html ·
#       data/normalized/{graph,validation,prereq-conflicts}.json
#
# 顺序为什么是这样（每步的输入是上一步的产物，动过顺序的对不上账）：
#   fetch       原件入库前先验 SHA-256（fetch.sh 自带清单）
#   normalize   原件 → data/normalized/graph.json
#   validate    校验层。**预期 exit 1**：上游 3 个环在册（ISSUE-01/04，
#               已报 upstream issue #8）—— 下面只放行在册的两类环错误，
#               出现任何别的硬错误（悬空边/重复 id/自环）直接中止
#   build_viz   graph → index.html + viz/知识图谱3D.html + 环剪枝账本
#   learn_cards 学习卡要从 index.html 的 payload 读（构建顺序耦合点）
#   catalog     DATASETS.json（data.html 和 README 的数据表都跟它对账）
#   browser     data.html（吃 DATASETS.json）
#   quality     quality.html（吃环剪枝账本 prereq-conflicts.json）
#   health      上线体检，最后一道门（含判别力自检）。任何一步失败都不会走到这里
#
# 上海版 / kx 链不在本脚本里：沪教链的输入是页图 OCR 产物（已入库），
# 重跑入口见 README「怎么跑」的上海版小节。

set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

FORCE=0
[ "${1:-}" = "--force" ] && FORCE=1

step() { printf '\n\033[1m▶ %s\033[0m\n' "$*"; }

# 0) 静态资源（video/ + data/pages/）—— 2026-12-26 起移出 main，缺了就从线上拉回
#    （不拉的话 health_check 的 check_learn_site 会找不到 1,878 个页图文件）
if [ ! -d data/pages ] || [ ! -d video ]; then
    step "fetch_assets：拉回 video/ + data/pages/（已移出 main）"
    python3 src/fetch_assets.py --all
fi

# 1) 上游原件（CC BY-NC-SA，不入库，只下载+验哈希）
if [ ! -f data/raw/global_KG/edges.json ] || [ "$FORCE" = 1 ]; then
    step "fetch：拉取 K12-KGraph 原件（SHA-256 逐个校验）"
    ./fetch.sh
else
    step "fetch：data/raw 已就绪，跳过（--force 可强制重拉）"
fi

# 2) 归一化
step "normalize：原件 → 归一化图谱"
python3 src/normalize.py

# 3) 校验（在册的上游环问题放行，其余硬错误中止）
step "validate：DAG / 悬空边 / 重复 id / 自环"
set +e
python3 src/validate.py --json > /tmp/kg-validation.json
VRC=$?
set -e
python3 - <<'PY'
import json, sys
v = json.load(open("/tmp/kg-validation.json"))
known = {"PREREQ_CYCLE", "IS_A_CYCLE",   # 在册：ISSUE-01/04，上游 issue #8
         "EMPTY_NAME"}                    # 在册：ISSUE-03/08，6 个空名习题节点
bad = [e for e in v["errors"] if e["code"] not in known]
print(f"  上游已知问题 {len(v['errors']) - len(bad)} 条（在册，ISSUE-01/03/04）")
for e in bad[:10]:
    print(f"  ✗ 非预期硬错误：{e['code']}  {e['detail']}")
if bad:
    sys.exit(f"  中止：出现 {len(bad)} 条不在册的硬错误，先修再建")
print("  ✓ 校验完成（仅剩在册的上游环问题）")
PY
[ "$VRC" -le 1 ] || { echo "  validate.py 异常退出（rc=$VRC），中止"; exit "$VRC"; }

# 3.5) 教材标的难点 —— build_viz 的 hard 层输入（data/normalized/textbook-hard.json 不入库，
#      不先生成的话 payload 的 hard 是空的「卡在哪」面板就没教材难点；CI 同步这一步）
step "explore_difficulty：教材标的难点 → data/normalized/textbook-hard.json"
python3 src/explore_difficulty.py

# 4) 主可视化（含 prereq / is_a 环剪枝 + 记账）
step "build_viz：归一化图谱 → index.html / viz/知识图谱3D.html"
python3 src/build_viz.py

# 5) 学习卡（读 index.html 的 payload —— 必须在 build_viz 之后）
step "build_learn_cards：payload → data/learn-cards.jsonl"
python3 src/build_learn_cards.py

# 6) 数据清单（data.html 的输入，必须在前）
step "build_datasets_catalog：→ data/DATASETS.json"
python3 src/build_datasets_catalog.py

# 7) 数据一览页
step "build_data_browser：DATASETS.json → data.html"
python3 src/build_data_browser.py

# 8) 质量页 —— 全量重建需要 4 个中间产物，其中 def-check.json 需要教材 PDF
#    （只在配好 PDF 的机器上有）。缺任何一个就**跳过重建**并明说：
#    绝不拿半零的页（全部计数变 0）覆盖仓库里那份完整的 quality.html
#    —— 「静默降级」是 build_quality 实测会咬人的坑（2026-11-29 亲测）。
step "build_quality：检查中间产物"
for gen in full_stats flag_suspect ability_gaps; do
    python3 "src/$gen.py" || true
done
NEED=(data/normalized/full-stats.json data/normalized/suspect-edges.json
      data/normalized/ability-gaps.json data/normalized/def-check.json)
missing=()
for f in "${NEED[@]}"; do [ -f "$f" ] || missing+=("$f"); done
if [ ${#missing[@]} -eq 0 ]; then
    step "build_quality：→ quality.html"
    python3 src/build_quality.py
else
    echo "  ⚠️ 跳过 quality.html 重建：缺 ${missing[*]}"
    echo "     （缺 PDF 中间产物时重建会得到一片 0 的降级页 —— 仓库里的完整版保持不动）"
fi

# 9) 上线体检（数据层 / 构建层 / 判别力自检）
#    最后两道（学习页实测、画布密度）要 puppeteer-core + Chrome：
#      mkdir -p /tmp/kg-test && cd /tmp/kg-test && npm i puppeteer-core
#      NODE_PATH=/tmp/kg-test/node_modules ./build.sh
if [ -z "${NODE_PATH:-}" ] && [ -d /tmp/kg-test/node_modules ]; then
    export NODE_PATH=/tmp/kg-test/node_modules
fi
step "health_check：上线体检"
python3 src/health_check.py

step "全部完成 ✓"
