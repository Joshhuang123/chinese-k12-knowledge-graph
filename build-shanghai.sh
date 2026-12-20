#!/usr/bin/env bash
# 主站的已裁决边、教材识别结果和区选用快照是输入，无须重新下载教材。
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -f data/normalized/graph.json ]; then
    if [ ! -f data/raw/global_KG/edges.json ]; then ./fetch.sh; fi
    python3 src/normalize.py
fi
python3 src/shanghai_graph.py
python3 src/build_shanghai.py
python3 src/build_learn_site.py --only sh
python3 src/build_learn_questions.py
python3 src/build_shanghai_books.py
python3 src/build_shanghai_quality.py
python3 src/check_shanghai.py
