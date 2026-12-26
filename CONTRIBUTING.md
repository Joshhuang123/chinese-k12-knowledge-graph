# 参与与纠错

这个项目把**「公开认错账本」**当护城河（全部记在 [`known-issues.md`](known-issues.md)）。
一线老师、家长、同学发现数据问题，欢迎直接报 —— **能改的改，不能改的写清为什么**。

## 1. 报一个问题（不用会写代码）

1. 先搜一下 [`known-issues.md`](known-issues.md) 和 [已有 issue](https://github.com/Joshhuang123/chinese-k12-knowledge-graph/issues)，看是不是已经记过；
2. 开一个 [数据纠错 issue](https://github.com/Joshhuang123/chinese-k12-knowledge-graph/issues/new?template=data-correction.yml)，
   写清 **哪一类 / 哪个版本 / 哪个知识点（名称或 id） / 现在显示什么 / 应该是什么 / 依据**；
3. **依据最重要**：教材书名、出版社、版次、页码、书上原话（有照片/截图更好）。
   没有依据的「我觉得不对」也能提，但会停在「待核实」。

你报的每一条都会被核实后决定：改数据 · 记入 `known-issues.md` · 或写清为什么不改。

## 2. 想直接改（会一点命令行的）

### 准备

```bash
git clone https://github.com/Joshhuang123/chinese-k12-knowledge-graph.git
cd chinese-k12-knowledge-graph
python3 src/fetch_assets.py --all    # 拉回 video/ 与 data/pages/（已移出 main，约 95 MB）
./fetch.sh                           # 拉上游 K12-KGraph 原件（SHA-256 校验）
python3 src/normalize.py             # → data/normalized/graph.json
```

需要 Python 3.10+、Node（仅浏览器测试要 `puppeteer-core` + Chrome，见下文）。
**零第三方依赖**：主链只用 Python 标准库。

### 改哪里 —— 改「来源」，不要手改生成物

| 想改什么 | 改哪里（输入） | 重新生成 |
|---|---|---|
| 学习页内容（定义 / 公式 / 图注 / 原话 / 题） | 上游 `data/concept-vision*.jsonl`、`data/learn-cards.jsonl` 等 | `python3 src/build_learn_site.py --only sh`（rjb/kx 同理） |
| 题库 | `src/build_learn_questions.py` | `python3 src/build_learn_questions.py` |
| 上海站页面 / 质量页 | `src/build_shanghai.py` / `src/build_shanghai_quality.py` | `./build-shanghai.sh` |
| 主站页面 / 质量页 | `src/build_viz.py` / `src/build_quality.py` | `python3 src/build_viz.py` 等 |
| LaTeX → 纯文本转换 | `src/latex_plain.py`（含自检 `python3 src/latex_plain.py`） | 重跑对应的 `build_*.py` |
| Agent 查询层 / MCP | `src/kg_query.py` | —— |
| Agent 评测题 | `src/build_agent_eval.py` → `eval/agent-qa.jsonl` | 跑 `eval_agent.py` / `eval_mcp.py` 验收 |

⚠️ 生成的 HTML / `data/learn-*.js` / `data/*.json` 也是入库文件，但**别直接手改**——
下次构建会被覆盖，而且校验对不上。改生成脚本或输入，再重跑。

### 本地验证（提交前跑一遍）

```bash
python3 src/check_shanghai.py          # 上海站数据（节点 / 先修 / 题库）
python3 src/check_kx.py                # 小学科学站
python3 src/check_lesson_scripts.py    # 讲解稿体检
python3 src/check_learn_site.py        # 学习页数据层
python3 src/check_page_text.py         # 页面文本：LaTeX 残留 / 裸 Markdown / 死链
python3 src/health_check.py            # 上线体检（数据层 + 构建层 + 判别力）
python3 src/kg_query.py selftest       # Agent 查询层（CLI + MCP）
python3 src/eval_agent.py              # 问答级 golden 24 题（应 24/24）
python3 src/eval_mcp.py                # MCP 工具级 34 条用例（应 34/34）
python3 src/latex_plain.py             # LaTeX 转换自检
```

改了页面 / 交互，还要跑浏览器端到端测试（需 Chrome + `puppeteer-core`）：

```bash
mkdir -p /tmp/kg-test && npm i --prefix /tmp/kg-test puppeteer-core
export NODE_PATH=/tmp/kg-test/node_modules
export CHROME="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"   # Linux 用 /usr/bin/google-chrome
node src/test_learn_site.mjs
node src/test_shanghai_site.mjs
node src/test_shanghai_books.mjs
node src/test_data_browser.mjs
node src/test_diagnose.mjs
```

### 改完提 PR

- 写清：**改了什么 · 依据是什么（教材页/上游数据/issue 号） · 跑了哪些检查**；
- 改了页面文案或测试项数时，注意 README 里有**测试项数断言**（`test_learn_site.mjs` 等会检查 README 数字），同步改；
- 改了学习数据（`data/learn-*.js` / 题库）要过 `eval_agent.py`（24 题）；改了 `kg_query` 要过 `eval_mcp.py`（34 条）；
- CI（`validate.yml`）会拉上游原件 + 重建 + 全套校验 + 浏览器测试，绿了再合。

### 几条硬约束

- **零第三方依赖**（主链）：不要为了一处方便引 npm/pip 包；
- **单文件、离线可用**：页面不加载任何外部 JS/CSS/字体（教材页图与视频除外，那是内容本身）；
- **上游原件一个字不改**：`data/raw/` 只读，校验报告在 `data/normalized/` 上跑；
- **数据要能说出来源**：教材原话 / 图谱定义 / 教材摘要要分开标，不许混；
- **许可**：上游 K12-KGraph 是 CC BY-NC-SA 4.0（署名 · 非商用 · 相同方式共享），
  引用/再分发时请保留署名，别把别人的数据说成自己的。
