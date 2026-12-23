---
name: hotspot-radar
description: Multi-source AI & tech hotspot scraping, SQLite delta comparison, rule-based filtering, and one-command topic pack scaffolding for content creators.
---

# Hotspot Radar · AI Agent Skill

Use this skill when the user asks to fetch the latest trending AI/tech topics, compare deltas against previous scans, or scaffold a verified content pack with real media frames and lossless compositing.

## Commands

```bash
# 1. Scan all configured sources with SQLite delta tags (NEW / UP / SEEN)
python hotspot_radar.py scan --top 25 --format md

# 2. Show only newly appeared topics since the last scan
python hotspot_radar.py scan --only-new --top 15 --format md

# 3. Scaffold a topic pack (downloads raw media, extracts video keyframes, writes templates)
python hotspot_radar.py init-pack --title "<short_topic_name>" --item-id <item_id>

# 4. Losslessly composite real screenshots into generated base cards
python hotspot_radar.py compose --topic-dir "<topic_dir>" --page all
```
