# AGENTS.md —— 给 AI coding agent 的仓库说明

> 面向在本仓库工作的 AI agent（Claude Code / Codex / MCode / …）。
> 人类请先看 [README.md](README.md)，采购/纠错看 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 一句话

中文 K12 知识图谱：**上游 K12-KGraph（北大，CC BY-NC-SA）+ 教材事实层（人教/沪教/沪科/小学科学）
→ 静态站点（三个图谱站 + 学习页 + 前置诊断 + 数据一览/质量页）+ 零依赖 Agent 查询层（CLI / MCP）**。
全部离线、零第三方依赖、单文件可双击打开。

## 硬约束（改任何东西之前先读）

1. **主链零第三方依赖**：Python 标准库 + 原生 JS/CSS；别为方便引 npm/pip 包。
   （`puppeteer-core` 只用于浏览器测试，装去 `/tmp/kg-test`，不进仓库。）
2. **页面不引外部资源**（JS/CSS/字体/图片外链）；教材页图（沪教走平台外链）与视频是唯一例外，那是内容本身。
3. **`data/raw/` 是上游原件，只读**；上游有 2 个先修环 + 6 个空名节点是**在册已知问题**，
   `validate.py` 预期 exit 1 —— 只放行这些 code，出现别的硬错误要中止。
4. **别手改生成物**：`index.html` / `shanghai.html` / `kx.html` / `data/learn-*.js` / `data.html` /
   `quality.html` 等由 `src/build_*.py` 生成。要改就改生成脚本或输入数据再重跑。
5. **数据要标来源**：教材原话 / 图谱定义 / 教材摘要 / 模型转述不能混（`from` 字段、`provenance`）。
6. **许可**：上游 CC BY-NC-SA 4.0，保留署名；教材 PDF / 政府原件不入库（`data/pdf-cache/`、`data/gov/`）。
7. **测试项数写死在 README**：`test_learn_site.mjs`(111) / `test_search_browser.mjs`(105) /
   `test_shanghai_site.mjs`(45) 会在运行时断言 README 里的对应数字；加/删测试要同步改 README，否则测试红。
8. **CI 用 Python 3.11**（本地可能是 3.14）：f-string 里嵌套同种引号在 3.11 是 `SyntaxError`
   （这次 `eval_mcp.py` 踩过）。改完 Python 可跑：
   `python3 -c "import ast;ast.parse(open('src/x.py').read(),feature_version=(3,11))"`。

## 环境准备（新 clone 后）

```bash
python3 src/fetch_assets.py --all   # video/ + data/pages/ 已移出 main → 从 gh-pages 线上原路径拉回（~95 MB）
./fetch.sh && python3 src/normalize.py   # 上游原件（SHA-256 校验）→ data/normalized/graph.json
```

- `data/pdf-cache/` 不入库；没有它 `build_learn_site.py`（rjb 分支）会退化页图选择（见「坑」）。
- 浏览器测试：`npm i --prefix /tmp/kg-test puppeteer-core`，`NODE_PATH=/tmp/kg-test/node_modules`，
  `CHROME=...`（macOS `/Applications/Google Chrome.app/Contents/MacOS/Google Chrome` / Linux `/usr/bin/google-chrome`）。

## 常用命令

| 做什么 | 命令 |
|---|---|
| 主链一条龙（fetch→normalize→validate→build_viz→learn_cards→catalog→data→quality→health） | `./build.sh`（`--force` 重拉原件） |
| 上海链（图谱 + 上海站 + 学习页 sh + 题库 + 选书 + 质量页 + 校验） | `./build-shanghai.sh` |
| 上线体检（106 项） | `python3 src/health_check.py` |
| 页面文本体检（LaTeX 残留 / 裸 Markdown / 死链） | `python3 src/check_page_text.py` |
| 上海 / 小学科学 / 学习页 / 讲解稿 数据校验 | `python3 src/check_shanghai.py` · `check_kx.py` · `check_learn_site.py` · `check_lesson_scripts.py` |
| LaTeX 自检 | `python3 src/latex_plain.py` |
| Agent 查询层自检（CLI + MCP） | `python3 src/kg_query.py selftest` |
| Agent 评测（问答 24 题 / MCP 34 条） | `python3 src/eval_agent.py` · `python3 src/eval_mcp.py` |
| Agent 查询 CLI / MCP server | `python3 src/kg_query.py search "二次函数" --version sh` · `python3 src/kg_query.py mcp` |
| 浏览器测试 | `node src/test_learn_site.mjs` / `test_search_browser.mjs` / `test_shanghai_site.mjs` / `test_shanghai_books.mjs` / `test_data_browser.mjs` / `test_diagnose.mjs` / `test_regressions.mjs` |

## 目录速查

- `src/` —— 所有构建/校验脚本。重点：
  - 数据构建：`normalize.py` · `build_viz.py`（主站）· `build_shanghai.py` · `build_kx.py` ·
    `build_learn_site.py` · `build_learn_questions.py` · `build_learn_cards.py` · `build_datasets_catalog.py` ·
    `build_data_browser.py` · `build_quality.py` · `build_shanghai_quality.py` · `build_agent_eval.py`
  - 转换：`latex_plain.py`（LaTeX→纯文本，自检很全，改它先跑 `python3 src/latex_plain.py`）
  - 校验：`check_*.py` / `health_check.py` / `test_*.mjs`
  - Agent：`kg_query.py`（只读 CLI + stdio MCP，4 工具）· `eval_agent.py` · `eval_mcp.py`
  - 资产：`fetch_assets.py`
- `data/` —— 入库的成品数据（`learn-{sh,rjb,kx}.js`、`learn-questions.*`、`DATASETS.json`、`*.jsonl` …）；
  `data/raw/`、`data/normalized/`、`data/pdf-cache/`、`data/pages/`、`video/` 等不进 main（gitignore / 外部）。
- 页面（仓库根）：`index.html` / `shanghai.html` / `kx.html`（三个图谱站）· `learn.html`（学习页）·
  `diagnose.html`（前置诊断）· `data.html` · `quality.html` · `shanghai-quality.html` · `shanghai-books.html` · `angles.html`
- 文档：`README.md`（主文档）· `known-issues.md`（公开认错账本）· `docs/agent-data.md`（数据/接口/评测）·
  `docs/需求清单.md` · `docs/shanghai-difficulty.md` 等
- 评测：`eval/agent-qa.jsonl`（24 题 golden）· `eval/mcp-baseline.json`（34 条 MCP 工具基线）

## 流水线（改完什么时候重跑什么）

- 改 `src/latex_plain.py` → 重跑 `build_shanghai.py` + `build_learn_site.py`（+ 主站 `build_viz.py`）+ `check_page_text.py`
- 改 `src/build_learn_questions.py` → `python3 src/build_learn_questions.py` → `check_kx.py`（有 kx 题断言）
- 改学习页 / 上海站 → `./build-shanghai.sh` 或对应 `build_*.py` → 跑 `check_*` + 相关浏览器测试
- 改 `src/kg_query.py` → `kg_query.py selftest` + `eval_agent.py` + `eval_mcp.py`
- 改 `data/*`（入库数据）→ `build_datasets_catalog.py` + `build_data_browser.py`（DATASETS/data.html 现算）
- 任何对站点的改动 → `python3 src/check_page_text.py` 必跑（LaTeX 残留 / 裸 Markdown / 死链）
- CI：`.github/workflows/validate.yml`（push 到 src/data/viz/build*.sh 触发；跑 fetch_assets → 上游 → 重建 → 全套校验 → 浏览器测试）

## 坑（前人踩过的，别再踩）

- **`build_learn_site.py` 的 rjb 全量重建依赖 `data/pdf-cache/`**（不入库）：没有 PDF 文本时
  `pick_rjb_page` 会退回 `vis.pages[0]`，636 个节点的 `loc.scan` 会选错（226 个指向不存在的页图）。
  修 rjb 学习页数据后要核对 `check_learn_site.py`「页图文件都在磁盘上」；或只跑 `--only sh`。
- **加测试/删测试要改 README** 的项数断言（见上「硬约束 7」）。
- **CI Python 3.11** 不认 f-string 嵌套同种引号 —— 用 `ast.parse(feature_version=(3,11))` 自查。
- `git clone` 默认会把 `gh-pages` 分支的线上资源（~780 MB）也拉下来；只想干活用
  `git clone --single-branch --branch main`（约 60 MB）并 `fetch_assets.py --all`。
- 本机 `rm` 是 MCode shim？与本仓库无关，但**别把 `data/pages` / `video/` 重新 `git add` 进 main**（已 gitignore）。
