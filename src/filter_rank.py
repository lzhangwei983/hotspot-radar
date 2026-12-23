import math
import re


def _contains_any(text_lower, keywords):
    hits = []
    for kw in keywords:
        k = kw.lower().strip()
        if k and k in text_lower:
            hits.append(kw)
    return hits


def _source_weight(source_id, sources_cfg):
    s_map = sources_cfg.get("sources", {})
    if source_id == "sopilot":
        return float(s_map.get("sopilot", {}).get("weight", 1.3))
    if source_id == "aihot":
        return float(s_map.get("aihot", {}).get("weight", 1.4))
    if source_id.startswith("newsnow:"):
        bid = source_id.split(":", 1)[1]
        for b in s_map.get("newsnow", {}).get("boards", []):
            if b.get("id") == bid:
                return float(b.get("weight", 1.0))
    return 1.0


def _topic_fingerprint(text):
    lower = text.lower()
    keys = re.findall(r"[a-z0-9][a-z0-9.\-]{2,}|[\u4e00-\u9fff]{2,4}", lower)
    return set(keys)


def filter_and_rank(items, sources_cfg, rules_cfg, history_records, dedup_fn):
    r5_kw = rules_cfg.get("r5_sensitive_keywords", [])
    r6_kw = rules_cfg.get("r6_non_tech_noise_keywords", [])
    tech_kw = rules_cfg.get("tech_ai_core_keywords", [])
    hook_kw = rules_cfg.get("viral_hook_boost_keywords", [])
    graphic_kw = rules_cfg.get("graphic_fit_keywords", [])
    video_kw = rules_cfg.get("video_fit_keywords", [])
    stopwords = rules_cfg.get("dedup_stopwords", [])

    kept = []
    rejected = {"R5": [], "R6": [], "NON_TECH": []}

    for item in items:
        combined = f"{item.get('title', '')} {item.get('summary', '')}"
        lower = combined.lower()

        r5_hits = _contains_any(lower, r5_kw)
        if r5_hits:
            rejected["R5"].append({"title": item["title"], "hits": r5_hits[:3], "board": item["board"]})
            continue

        r6_hits = _contains_any(lower, r6_kw)
        tech_hits = _contains_any(lower, tech_kw)
        if r6_hits and not tech_hits:
            rejected["R6"].append({"title": item["title"], "hits": r6_hits[:3], "board": item["board"]})
            continue

        is_tech_board = item["source"] in ("aihot", "newsnow:hackernews", "newsnow:ithome")
        if not tech_hits and not is_tech_board:
            rejected["NON_TECH"].append({"title": item["title"], "board": item["board"]})
            continue

        rank = max(1, int(item.get("rank", 15)))
        base_score = max(5.0, 28.0 - rank * 1.1)
        weight = _source_weight(item["source"], sources_cfg)
        hook_hits = _contains_any(lower, hook_kw)
        g_hits = _contains_any(lower, graphic_kw)
        v_hits = _contains_any(lower, video_kw)

        score = base_score * weight
        score += min(24.0, len(tech_hits) * 5.0)
        score += min(20.0, len(hook_hits) * 4.5)

        metrics = item.get("metrics") or {}
        if metrics.get("views"):
            score += min(15.0, math.log10(max(10, metrics["views"])) * 2.5)
        if item.get("media_urls"):
            score += 6.0

        dedup_status, dedup_match, dedup_sim = dedup_fn(combined, history_records, stopwords)
        if dedup_status == "WORKSPACE":
            score *= 0.45
        elif dedup_status == "LEDGER":
            score *= 0.70

        if len(g_hits) >= len(v_hits) + 1 or item.get("media_urls"):
            fit_tag = "GRAPHIC_FIRST"
        elif len(v_hits) >= len(g_hits) + 1:
            fit_tag = "VIDEO_FIRST"
        else:
            fit_tag = "GRAPHIC_OR_VIDEO"

        enriched = dict(item)
        enriched["score"] = round(score, 1)
        enriched["tech_hits"] = tech_hits[:6]
        enriched["hook_hits"] = hook_hits[:5]
        enriched["fit_tag"] = fit_tag
        enriched["dedup_status"] = dedup_status
        enriched["dedup_match"] = dedup_match
        enriched["dedup_sim"] = dedup_sim
        enriched["resonance_boards"] = [item["board"]]
        kept.append(enriched)

    # Cross-source resonance bonus
    fps = [_topic_fingerprint(x["title"]) for x in kept]
    for i, item in enumerate(kept):
        boards = {item["board"]}
        for j, other in enumerate(kept):
            if i == j or other["board"] == item["board"]:
                continue
            shared = fps[i].intersection(fps[j])
            strong = [t for t in shared if len(t) >= 3 or re.search(r"[a-z0-9]", t)]
            if len(strong) >= 2:
                boards.add(other["board"])
        if len(boards) > 1:
            item["resonance_boards"] = sorted(boards)
            item["score"] = round(item["score"] + (len(boards) - 1) * 10.0, 1)

    kept.sort(key=lambda x: (-x["score"], x.get("rank", 99)))
    return kept, rejected
