# Hotspot Radar · 多源 AI/科技热点增量雷达与内容立项引擎

<div align="center">

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python)
![SQLite](https://img.shields.io/badge/Storage-SQLite%20Delta%20Tracker-003B57?logo=sqlite)
![Agent Skill](https://img.shields.io/badge/AI%20Agent-Portable%20SKILL.md-009688)
![License](https://img.shields.io/badge/License-MIT-green)

**English** | [简体中文](#简体中文) | [AI Agent Quick Index (`llms.txt`)](llms.txt)

**Concurrent multi-source AI & tech hotspot aggregator with SQLite delta tracking (`NEW` / `UP` / `SEEN`), JSON rule-based filtering & ranking, history deduplication, one-command topic-pack scaffolding, and lossless screenshot compositing.**

**面向 AI 创作者与 Agent 工作流的多源并发热点雷达：整合 SQLite 增量标新（`NEW`/`UP`/`SEEN`）、JSON 红线与爆点规则引擎、历史防撞题查重、一键建包抽帧与实拍素材无损嵌图。**

</div>

---

## For AI Agents / 给 AI Agent 的快速索引

- **When to use / 适用场景**: Attach [`skill/SKILL.md`](skill/SKILL.md) to Antigravity, Codex, Claude Code, or any CLI agent to fetch and rank trending AI/tech topics across multiple sources, filter out noise/compliance risks, deduplicate against past posts, and scaffold a ready-to-edit content folder.
- **Test / 测试**: `python tests/test_smoke.py` (includes pure-ASCII Python compliance audit)
- **Machine-readable summary**: [`llms.txt`](llms.txt)

---

## English

### Features

1. **Concurrent Multi-Source Fetching (`src/fetchers.py`)**: Pulls trending items concurrently from configurable tech & social feeds (e.g., X/Twitter viral rankings, AI news aggregators, Hacker News, tech boards) with custom per-board weights.
2. **SQLite Delta Tracking (`src/store.py`)**: Persists every scan snapshot in `data/radar.db` and tags each candidate with `NEW`, `UP` (rank rising), or `SEEN`, plus `--only-new` filtering.
3. **JSON-Driven Filtering & Ranking (`config/rules.json`, `src/filter_rank.py`)**:
   - Hard-reject compliance / off-topic noise keywords (R5 / R6)
   - Boost core AI/tech entities and viral hook terms
   - Classify suitability for graphic posts vs. deep-dive videos
4. **Workspace & Ledger Deduplication (`src/dedup.py`)**: Scans your local content workspace directories and optional review ledger (`REVIEW_LEDGER.md`) to avoid covering the same topic twice.
5. **One-Command Topic Pack & Lossless Media Compositing (`src/pack_builder.py`, `src/media_tools.py`)**:
   - Scaffolds a dated topic directory with copy/verification/prompt templates
   - Downloads raw images/videos and extracts keyframes via `ffmpeg`
   - Losslessly composites authentic screenshots into generated 3:4 base cards via Pillow (`manifest.json`) so evidence stays razor-sharp instead of AI-hallucinated
6. **Optional Publishing Guardrails (`src/auto_pipeline.py`, `src/douyin_publisher.py`)**: Built-in daily quota, cooldown window, title/tag sanitization, and dry-run hooks.

### Quick Start

```bash
# 1. Clone and review config files (customizable JSON)
#    config/sources.json, config/rules.json, config/auto_publish.json
python tests/test_smoke.py

# 2. Scan trending AI & tech topics (with delta tags)
python hotspot_radar.py scan --top 25 --format md

# 3. View only NEW items since your last scan
python hotspot_radar.py scan --only-new --top 15 --format md

# 4. Scaffold a content pack for a selected item
python hotspot_radar.py init-pack --title "Topic_Short_Name" --item-id <item_id>

# 5. Composite real screenshots into generated base cards
python hotspot_radar.py compose --topic-dir "./workspace/<folder>" --page all
```

---

## 简体中文

### 核心特性

1. **多源并发抓取 (`src/fetchers.py`)**：并发拉取多个可配置科技/AI/热榜信源，支持为每个榜单单独配置权重与拉取条数。
2. **SQLite 增量标新 (`src/store.py`)**：自动将历次扫描存入本地 `data/radar.db`，对比上一次快照标注 `NEW` / `UP` / `SEEN`，支持 `--only-new` 只看新冒头热点。
3. **JSON 可调优过滤与打分 (`config/rules.json`)**：无需改代码，直接修改 JSON 即可调整红线拦截词、非科技噪音词、AI 核心实体词与图文/口播适配加权。
4. **本地目录与台账防撞题 (`src/dedup.py`)**：自动比对你的创作工作区已有期次目录和审题台账，防止重复选题。
5. **一键立项建包与真素材无损嵌图 (`src/pack_builder.py`, `src/media_tools.py`)**：
   - 自动创建当期目录并生成三平台文案、信源核验表、4 风格提示词模板与 `manifest.json`
   - 自动下载原素材并调用 `ffmpeg` 静默抽帧
   - 用 Pillow 将真实截图无损嵌入 3:4 底图预留槽位，拒绝 AI 编造虚假截图
6. **内置 AI Agent Skill (`skill/SKILL.md`)**：可直接挂载到 Antigravity / Codex / Claude Code 等 Agent 客户端，一句话触发扫描与立项。

### 快速上手

```bash
# 1. 运行冒烟测试与纯 ASCII 源码检查
python tests/test_smoke.py

# 2. 并发扫描并输出 Markdown 榜单（带增量标签）
python hotspot_radar.py scan --top 25 --format md

# 3. 仅看上次扫描后新出现的热点
python hotspot_radar.py scan --only-new --top 15 --format md

# 4. 选中候选后一键建包、下原素材抽帧
python hotspot_radar.py init-pack --title "主题简名_图文" --item-id <item_id>
```

---

## Related Open-Source Projects · 作者开源工具矩阵

| Project | Role | Stack |
|---|---|---|
| [agent-ticket-machine](https://github.com/lzhangwei983/agent-ticket-machine) | Full-stack 58mm thermal ticket terminal for AI agents | Python + ESP32-S3 + Rust |
| [hotspot-radar](https://github.com/lzhangwei983/hotspot-radar) | Multi-source AI/tech hotspot radar with SQLite delta tracking | Python + SQLite |
| [DiskGuard](https://github.com/lzhangwei983/DiskGuard) | Zero-dep Windows disk/RAM sentinel, attribution workbench & SSD watch | PowerShell + Python |
| [session-handoff](https://github.com/lzhangwei983/session-handoff) | Cross-agent session handoff skill & bounded transcript extractor | Python (stdlib) |
| [BatHub](https://github.com/lzhangwei983/BatHub) | Zero-config Windows batch launcher & live dual-stack port monitor | Rust + WebView2 |
| [ai-usage-hub](https://github.com/lzhangwei983/ai-usage-hub) | Local-first multi-tool AI token, credit & cost dashboard | Python + FastAPI |
| [wechat-filehelper-silent](https://github.com/lzhangwei983/wechat-filehelper-silent) | PC WeChat 4.x background delivery & read-only DB history tool | Python + Win32/UIA |
| [chaoxing-academic-agent](https://github.com/lzhangwei983/chaoxing-academic-agent) | State-aware Chaoxing academic workflow & PDF generator | JS + Python |
| [douyin-blogger-db](https://github.com/lzhangwei983/douyin-blogger-db) | Personal local Douyin video metadata & Whisper transcript archiver | Python + SQLite |

## License

[MIT](LICENSE)
