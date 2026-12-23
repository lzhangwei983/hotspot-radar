import concurrent.futures
import hashlib
import json
import re
import urllib.request


def make_item_id(source, title, url):
    raw = f"{source}|{title.strip().lower()[:120]}|{url.strip()}"
    return hashlib.sha1(raw.encode("utf-8", "ignore")).hexdigest()[:16]


def http_get_text(url, user_agent, timeout=15):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": user_agent,
            "Accept": "text/html,application/xhtml+xml,application/json,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", "ignore")


def _extract_sopilot_objects(raw_text):
    items = []
    seen_ids = set()
    pattern = re.compile(
        r'\{"id":"(\d{10,25})","lang":"([^"]*)","rank":(\d+),"text":"(.*?)","heatScore":([0-9.]+),"mediaUrls":(\[[^\]]*\]),"sourceUrl":"([^"]+)"(.*?)\}',
        re.S,
    )
    for m in pattern.finditer(raw_text):
        tid = m.group(1)
        if tid in seen_ids:
            continue
        seen_ids.add(tid)
        text = m.group(4).replace("\\n", " ").strip()
        text = re.sub(r"\s+", " ", text)
        heat = float(m.group(5))
        try:
            media_urls = json.loads(m.group(6))
        except Exception:
            media_urls = []
        source_url = m.group(7)
        tail = m.group(8)

        author_m = re.search(r'"authorName":"([^"]*)"', tail)
        screen_m = re.search(r'"screenName":"([^"]*)"', tail)
        views_m = re.search(r'"viewsCount":(\d+)', tail)
        likes_m = re.search(r'"likesCount":(\d+)', tail)
        vel_m = re.search(r'"velocityScore":([0-9.]+)', tail)
        ts_m = re.search(r'"tweetCreatedAt":"([^"]*)"', tail)

        author = author_m.group(1) if author_m else ""
        screen = screen_m.group(1) if screen_m else ""
        views = int(views_m.group(1)) if views_m else 0
        likes = int(likes_m.group(1)) if likes_m else 0
        vel = float(vel_m.group(1)) if vel_m else 0.0
        created_at = ts_m.group(1) if ts_m else ""

        items.append(
            {
                "id": f"sopilot_{tid}",
                "source": "sopilot",
                "board": "SoPilot X",
                "rank": int(m.group(3)),
                "title": text[:160],
                "summary": text,
                "url": source_url,
                "author": f"{author} (@{screen})" if screen else author,
                "published_at": created_at,
                "media_urls": media_urls,
                "metrics": {
                    "views": views,
                    "likes": likes,
                    "heat": heat,
                    "velocity": vel,
                },
            }
        )
    return items


def fetch_sopilot(cfg, user_agent, timeout):
    if not cfg.get("enabled", True):
        return [], None
    try:
        html = http_get_text(cfg["url"], user_agent, timeout)
        chunks = re.findall(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)', html)
        full = "".join(chunks).replace('\\"', '"').replace("\\\\n", " ")
        items = _extract_sopilot_objects(full)
        if not items:
            raw_texts = re.findall(r'"text":"([^"]{20,280})"', full)
            seen = set()
            rank = 1
            for txt in raw_texts:
                clean = re.sub(r"\s+", " ", txt.replace("\\n", " ")).strip()
                if clean[:35] in seen or clean.startswith("http") or clean.startswith("/"):
                    continue
                seen.add(clean[:35])
                items.append(
                    {
                        "id": make_item_id("sopilot", clean, ""),
                        "source": "sopilot",
                        "board": "SoPilot X",
                        "rank": rank,
                        "title": clean[:160],
                        "summary": clean,
                        "url": cfg["url"],
                        "author": "",
                        "published_at": "",
                        "media_urls": [],
                        "metrics": {},
                    }
                )
                rank += 1
        items.sort(key=lambda x: x.get("rank", 999))
        return items[: cfg.get("max_items", 40)], None
    except Exception as exc:
        return [], f"sopilot: {exc}"


def fetch_aihot(cfg, user_agent, timeout):
    if not cfg.get("enabled", True):
        return [], None
    skip_exact = set(cfg.get("skip_titles", []))
    urls = [cfg["url"]]
    if cfg.get("fallback_url"):
        urls.append(cfg["fallback_url"])

    last_err = None
    for target_url in urls:
        try:
            html = http_get_text(target_url, user_agent, timeout)
            items = []
            seen = set()
            rank = 1
            anchor_pattern = re.compile(
                r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', re.S | re.I
            )
            link_map = {}
            for href, inner in anchor_pattern.findall(html):
                txt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", inner)).strip()
                if len(txt) >= 8 and txt not in link_map:
                    if href.startswith("/"):
                        href = target_url.rstrip("/") + href
                    link_map[txt] = href

            for raw_h in re.findall(r"<h[1-4][^>]*>(.*?)</h[1-4]>", html, re.S | re.I):
                clean = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", raw_h)).strip()
                if not clean or len(clean) < 8 or clean in skip_exact:
                    continue
                if re.fullmatch(r"[\d\s\-/]+", clean):
                    continue
                if clean in seen:
                    continue
                item_url = link_map.get(clean, "")
                if not item_url and len(clean) <= 12:
                    continue
                seen.add(clean)
                if not item_url:
                    item_url = target_url
                items.append(
                    {
                        "id": make_item_id("aihot", clean, item_url),
                        "source": "aihot",
                        "board": "AIHOT",
                        "rank": rank,
                        "title": clean[:180],
                        "summary": clean,
                        "url": item_url,
                        "author": "",
                        "published_at": "",
                        "media_urls": [],
                        "metrics": {},
                    }
                )
                rank += 1
                if len(items) >= cfg.get("max_items", 30):
                    break
            if items:
                return items, None
        except Exception as exc:
            last_err = f"aihot({target_url}): {exc}"
    return [], last_err or "aihot: no items parsed"


def fetch_newsnow_board(api_base, board_cfg, user_agent, timeout):
    bid = board_cfg["id"]
    label = board_cfg.get("label", bid)
    limit = board_cfg.get("limit", 15)
    try:
        raw = http_get_text(f"{api_base}{bid}", user_agent, timeout)
        data = json.loads(raw)
        rows = data.get("items", [])[:limit]
        items = []
        for idx, row in enumerate(rows, 1):
            title = str(row.get("title", "")).strip()
            if not title:
                continue
            url = str(row.get("url") or row.get("mobileUrl") or "").strip()
            items.append(
                {
                    "id": make_item_id(f"newsnow_{bid}", title, url),
                    "source": f"newsnow:{bid}",
                    "board": label,
                    "rank": idx,
                    "title": title[:180],
                    "summary": title,
                    "url": url,
                    "author": "",
                    "published_at": "",
                    "media_urls": [],
                    "metrics": {},
                }
            )
        return items, None
    except Exception as exc:
        return [], f"newsnow:{bid}: {exc}"


def fetch_all_sources(sources_cfg):
    ua = sources_cfg.get("user_agent", "Mozilla/5.0")
    timeout = int(sources_cfg.get("http_timeout_sec", 15))
    src_map = sources_cfg.get("sources", {})

    all_items = []
    errors = []
    tasks = []

    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
        if src_map.get("sopilot", {}).get("enabled", True):
            tasks.append(pool.submit(fetch_sopilot, src_map["sopilot"], ua, timeout))
        if src_map.get("aihot", {}).get("enabled", True):
            tasks.append(pool.submit(fetch_aihot, src_map["aihot"], ua, timeout))
        nn_cfg = src_map.get("newsnow", {})
        if nn_cfg.get("enabled", True):
            api_base = nn_cfg["api_base"]
            for board in nn_cfg.get("boards", []):
                tasks.append(
                    pool.submit(fetch_newsnow_board, api_base, board, ua, timeout)
                )

        for fut in concurrent.futures.as_completed(tasks):
            items, err = fut.result()
            if items:
                all_items.extend(items)
            if err:
                errors.append(err)

    return all_items, errors
