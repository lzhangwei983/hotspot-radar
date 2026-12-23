import datetime
import json
import os
import re
import subprocess
import sys

from src.config_loader import DATA_DIR, PROJECT_ROOT, ensure_data_dir, load_auto_publish_config, load_rules_config, load_sources_config
from src.dedup import check_duplicate, load_existing_history
from src.douyin_publisher import check_account_logged_in, publish_douyin_note
from src.fetchers import fetch_all_sources
from src.filter_rank import filter_and_rank
from src.gpt_generator import generate_cards_with_gpt
from src.pack_builder import init_topic_pack
from src.store import annotate_deltas, get_conn, get_previous_scan_map, save_scan

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
HISTORY_PATH = os.path.join(DATA_DIR, "published_history.json")
DB_PATH = os.path.join(DATA_DIR, "radar.db")


def load_published_history():
    if not os.path.isfile(HISTORY_PATH):
        return []
    try:
        with open(HISTORY_PATH, "r", encoding="utf-8") as fh:
            data = json.load(fh)
            return data if isinstance(data, list) else []
    except Exception:
        return []


def save_published_record(record):
    ensure_data_dir()
    items = load_published_history()
    items.append(record)
    with open(HISTORY_PATH, "w", encoding="utf-8") as fh:
        json.dump(items, fh, ensure_ascii=False, indent=2)


def count_published_today(account, history=None, now=None):
    now_dt = now or datetime.datetime.now()
    today = now_dt.strftime("%Y-%m-%d")
    records = load_published_history() if history is None else history
    cnt = 0
    for rec in records:
        if rec.get("account") == account and str(rec.get("published_at", "")).startswith(today) and rec.get("published_ok"):
            cnt += 1
    return cnt


def get_last_publish_time(account, history=None):
    records = load_published_history() if history is None else history
    latest = None
    for rec in records:
        if rec.get("account") != account or not rec.get("published_ok"):
            continue
        ts_raw = rec.get("published_at", "")
        if not ts_raw:
            continue
        try:
            dt = datetime.datetime.fromisoformat(ts_raw)
        except Exception:
            continue
        if latest is None or dt > latest:
            latest = dt
    return latest


def check_publish_guards(account, auto_cfg, history=None, now=None):
    now_dt = now or datetime.datetime.now()
    records = load_published_history() if history is None else history
    daily_limit = int(auto_cfg.get("daily_posts", 2))
    done_today = count_published_today(account, history=records, now=now_dt)
    if done_today >= daily_limit:
        return False, f"Daily quota reached ({done_today}/{daily_limit}) for account '{account}'."

    min_hours = float(auto_cfg.get("min_interval_hours", 2.0))
    last_dt = get_last_publish_time(account, history=records)
    if last_dt is not None and min_hours > 0:
        elapsed_sec = (now_dt - last_dt).total_seconds()
        need_sec = min_hours * 3600.0
        if elapsed_sec < need_sec:
            remain_min = max(1, int((need_sec - elapsed_sec + 59) // 60))
            return (
                False,
                f"Cooldown active for '{account}': last post at {last_dt.isoformat(timespec='seconds')}, wait ~{remain_min} more min (min {min_hours}h).",
            )

    h_start = int(auto_cfg.get("active_hour_start", 0))
    h_end = int(auto_cfg.get("active_hour_end", 23))
    if not (h_start <= now_dt.hour <= h_end):
        return False, f"Outside active hours ({h_start:02d}:00-{h_end:02d}:59)."

    return True, "ok"


def _short_folder_title(raw_title):
    cleaned = re.sub(r"https?://\S+", "", str(raw_title or "")).strip()
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", cleaned)
    cleaned = re.sub(r"\s+", "_", cleaned).strip("_.")
    return (cleaned[:36] or "Hotspot_Post") + "_auto"


def _already_published(item, history):
    iid = item.get("id", "")
    url = item.get("url", "")
    title_key = str(item.get("title", "")).strip().lower()[:40]
    for rec in history:
        if not rec.get("published_ok"):
            continue
        if iid and rec.get("item_id") == iid:
            return True
        if url and rec.get("source_url") == url:
            return True
        if title_key and str(rec.get("raw_title", "")).strip().lower()[:40] == title_key:
            return True
    return False


def pick_candidates(count=1, item_id=None, min_score=48.0):
    ensure_data_dir()
    sources_cfg = load_sources_config()
    rules_cfg = load_rules_config()
    pub_hist = load_published_history()

    if item_id:
        conn = get_conn(DB_PATH)
        row = conn.execute(
            "SELECT payload_json FROM scan_items WHERE item_id = ? ORDER BY id DESC LIMIT 1",
            (item_id,),
        ).fetchone()
        conn.close()
        if not row:
            raise ValueError(f"Item ID not found in local radar DB: {item_id}")
        return [json.loads(row["payload_json"])]

    raw_items, errors = fetch_all_sources(sources_cfg)
    ws_hist = load_existing_history(
        sources_cfg.get("workspace_root", ""),
        sources_cfg.get("ledger_path", ""),
        rules_cfg.get("dedup_stopwords", []),
    )
    kept, _rejected = filter_and_rank(raw_items, sources_cfg, rules_cfg, ws_hist, check_duplicate)

    conn = get_conn(DB_PATH)
    _prev_meta, prev_index = get_previous_scan_map(conn)
    annotate_deltas(kept, prev_index)
    save_scan(conn, len(raw_items), kept, errors)
    conn.close()

    picked = []
    for it in kept:
        if it.get("dedup_status") == "WORKSPACE":
            continue
        if _already_published(it, pub_hist):
            continue
        if float(it.get("score", 0.0)) < float(min_score):
            continue
        picked.append(it)
        if len(picked) >= count:
            break
    return picked


def run_auto_pipeline(
    count=1,
    item_id=None,
    account=None,
    dry_run=False,
    skip_publish=False,
    force_quota=False,
    extra_facts="",
):
    auto_cfg = load_auto_publish_config()
    sources_cfg = load_sources_config()
    acct = account or auto_cfg.get("douyin_account", "hotspot")

    # Always enforce at most 1 post per wake-up so the >=2h interval guard holds between posts.
    effective_count = 1 if (not dry_run and not skip_publish and not force_quota) else count

    if not dry_run and not skip_publish and not force_quota:
        allowed, reason = check_publish_guards(acct, auto_cfg)
        if not allowed:
            return {"ok": True, "skipped": True, "reason": reason}

    if not dry_run and not skip_publish:
        logged_in, cookie_path = check_account_logged_in(auto_cfg, account=acct)
        if not logged_in:
            return {
                "ok": False,
                "error": f"Douyin account '{acct}' cookie not ready at {cookie_path}. Please run login_douyin_{acct}.bat first.",
            }

    candidates = pick_candidates(
        count=effective_count,
        item_id=item_id,
        min_score=float(auto_cfg.get("min_auto_score", 48.0)),
    )
    if not candidates:
        return {
            "ok": True,
            "skipped": True,
            "reason": "No explosive fresh hotspot above min_auto_score found in this scan.",
        }

    results = []
    for item in candidates:
        folder_title = _short_folder_title(item.get("title", "Hotspot"))
        pack = init_topic_pack(
            workspace_root=sources_cfg["workspace_root"],
            mascot_ref_path=sources_cfg["mascot_ref_path"],
            title=folder_title,
            media_urls=item.get("media_urls") or [],
            source_records=[item],
            user_agent=sources_cfg.get("user_agent", "Mozilla/5.0"),
        )
        topic_dir = pack["topic_dir"]
        brief = {
            "item_id": item.get("id"),
            "board": item.get("board"),
            "resonance_boards": item.get("resonance_boards") or [item.get("board")],
            "title": item.get("title"),
            "summary": item.get("summary", ""),
            "author": item.get("author", ""),
            "published_at": item.get("published_at", ""),
            "source_url": item.get("url", ""),
            "metrics": item.get("metrics") or {},
            "score": item.get("score"),
            "extra_verified_facts": extra_facts,
        }
        brief_path = os.path.join(topic_dir, "auto_brief.json")
        with open(brief_path, "w", encoding="utf-8") as fh:
            json.dump(brief, fh, ensure_ascii=False, indent=2)

        gen_res = generate_cards_with_gpt(
            topic_dir=topic_dir,
            brief=brief,
            auto_cfg=auto_cfg,
            mascot_ref_path=sources_cfg.get("mascot_ref_path", ""),
            dry_run=dry_run,
        )

        pub_res = None
        if gen_res.get("ok") and not skip_publish:
            if dry_run:
                pub_res = {
                    "ok": True,
                    "dry_run": True,
                    "account": acct,
                    "note": "Would publish generated cards via sau douyin upload-note.",
                }
            else:
                pub_res = publish_douyin_note(topic_dir=topic_dir, auto_cfg=auto_cfg, account=acct)

        record = {
            "published_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "account": acct,
            "item_id": item.get("id"),
            "raw_title": item.get("title"),
            "source_url": item.get("url"),
            "topic_dir": topic_dir,
            "model": auto_cfg.get("codex_model", "gpt-6.3-astra"),
            "gen_ok": bool(gen_res.get("ok")),
            "published_ok": bool(pub_res and pub_res.get("ok") and not dry_run),
        }
        if not dry_run:
            save_published_record(record)

        results.append(
            {
                "item_id": item.get("id"),
                "title": item.get("title"),
                "topic_dir": topic_dir,
                "gen": gen_res,
                "publish": pub_res,
            }
        )

    return {"ok": all(r["gen"].get("ok") for r in results), "account": acct, "results": results}


def _find_pythonw():
    exe_dir = os.path.dirname(sys.executable)
    pw = os.path.join(exe_dir, "pythonw.exe")
    return pw if os.path.isfile(pw) else sys.executable


def install_daily_schedule(interval_minutes=None, account=None, dry_run=False):
    auto_cfg = load_auto_publish_config()
    acct = account or auto_cfg.get("douyin_account", "hotspot")
    every_min = int(interval_minutes or auto_cfg.get("poll_interval_minutes", 60))
    pythonw = _find_pythonw()
    script_path = os.path.join(PROJECT_ROOT, "hotspot_radar.py")
    task_name = f"HotspotRadarAuto_{acct}_Watcher"
    tr_cmd = f'"{pythonw}" "{script_path}" auto-run --count 1 --account {acct}'

    cmd = [
        "schtasks",
        "/Create",
        "/F",
        "/SC",
        "MINUTE",
        "/MO",
        str(every_min),
        "/TN",
        task_name,
        "/TR",
        tr_cmd,
    ]
    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "account": acct,
            "task_name": task_name,
            "poll_interval_minutes": every_min,
            "daily_posts": int(auto_cfg.get("daily_posts", 2)),
            "min_interval_hours": float(auto_cfg.get("min_interval_hours", 2.0)),
            "cmd": cmd,
        }

    proc = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        creationflags=CREATE_NO_WINDOW,
        check=False,
    )
    out = (proc.stdout or b"").decode("gbk", errors="replace").strip()
    return {
        "ok": proc.returncode == 0,
        "account": acct,
        "task_name": task_name,
        "poll_interval_minutes": every_min,
        "daily_posts": int(auto_cfg.get("daily_posts", 2)),
        "min_interval_hours": float(auto_cfg.get("min_interval_hours", 2.0)),
        "output": out,
    }
