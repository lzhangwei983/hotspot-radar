import argparse
import json
import os
import sys

from src.auto_pipeline import install_daily_schedule, run_auto_pipeline
from src.config_loader import DATA_DIR, ensure_data_dir, load_auto_publish_config, load_rules_config, load_sources_config
from src.dedup import check_duplicate, load_existing_history
from src.douyin_publisher import publish_douyin_note
from src.fetchers import fetch_all_sources
from src.filter_rank import filter_and_rank
from src.gpt_generator import generate_cards_with_gpt
from src.media_tools import compose_topic_dir
from src.pack_builder import init_topic_pack
from src.store import annotate_deltas, get_conn, get_previous_scan_map, get_status, save_scan


DB_PATH = os.path.join(DATA_DIR, "radar.db")


def _configure_stdio():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def _render_markdown(items, prev_meta, scan_meta, rejected, errors, top_n):
    lines = []
    lines.append("# Hotspot Radar Snapshot")
    lines.append(
        f"- Scan ID: `{scan_meta.get('scan_id')}` | Scanned At (UTC): `{scan_meta.get('scanned_at')}`"
    )
    if prev_meta:
        lines.append(
            f"- Compared Against Previous Scan: `#{prev_meta['scan_id']}` (`{prev_meta['scanned_at']}`)"
        )
    else:
        lines.append("- Baseline Scan (first snapshot in local SQLite store)")

    lines.append(
        f"- Filtered Out: R5={len(rejected['R5'])}, R6={len(rejected['R6'])}, Non-Tech={len(rejected['NON_TECH'])}"
    )
    if errors:
        lines.append(f"- Source Warnings ({len(errors)}): " + "; ".join(errors[:5]))
    lines.append("")
    lines.append("| # | Delta | Score | Fit | Dedup | Board(s) | Title | Media / Source |")
    lines.append("| :---: | :---: | :---: | :---: | :---: | :--- | :--- | :--- |")

    shown = items[:top_n]
    for idx, it in enumerate(shown, 1):
        boards = ", ".join(it.get("resonance_boards") or [it.get("board", "")])
        title_clean = it["title"].replace("|", "/").replace("\n", " ")[:95]
        dedup_tag = it.get("dedup_status", "FRESH")
        if it.get("dedup_match"):
            dedup_tag = f"{dedup_tag}"
        media_cnt = len(it.get("media_urls") or [])
        media_info = f"media:{media_cnt}" if media_cnt else "text"
        url = it.get("url", "")
        link_cell = f"`{it['id']}` ({media_info}) {url}"
        lines.append(
            f"| {idx} | {it.get('delta', 'NEW')} | {it.get('score', 0)} | {it.get('fit_tag', '')} | {dedup_tag} | {boards} | {title_clean} | {link_cell} |"
        )

    lines.append("")
    lines.append("## Detailed Media & Author Metadata (Top 15)")
    for idx, it in enumerate(shown[:15], 1):
        lines.append(f"### {idx}. [{it.get('delta')}] {it['title']}")
        lines.append(f"- Item ID: `{it['id']}` | Board: `{it['board']}` | Score: `{it['score']}` | Fit: `{it['fit_tag']}`")
        if it.get("author"):
            lines.append(f"- Author: {it['author']} | Published: {it.get('published_at', '')}")
        if it.get("metrics"):
            lines.append(f"- Metrics: `{json.dumps(it['metrics'], ensure_ascii=False)}`")
        if it.get("dedup_match"):
            lines.append(f"- Dedup Match ({it['dedup_status']}): `{it['dedup_match']}`")
        lines.append(f"- Source URL: {it.get('url', '')}")
        if it.get("media_urls"):
            for mu in it["media_urls"]:
                lines.append(f"  - Media URL: {mu}")
    return "\n".join(lines)


def cmd_scan(args):
    ensure_data_dir()
    sources_cfg = load_sources_config()
    rules_cfg = load_rules_config()

    raw_items, errors = fetch_all_sources(sources_cfg)
    history = load_existing_history(
        sources_cfg.get("workspace_root", ""),
        sources_cfg.get("ledger_path", ""),
        rules_cfg.get("dedup_stopwords", []),
    )
    kept, rejected = filter_and_rank(raw_items, sources_cfg, rules_cfg, history, check_duplicate)

    conn = get_conn(DB_PATH)
    prev_meta, prev_index = get_previous_scan_map(conn)
    annotate_deltas(kept, prev_index)

    if args.no_save:
        scan_meta = {"scan_id": "dry-run", "scanned_at": "unsaved"}
    else:
        scan_id, scanned_at = save_scan(conn, len(raw_items), kept, errors)
        scan_meta = {"scan_id": scan_id, "scanned_at": scanned_at}
    conn.close()

    display_items = kept
    if not args.include_done:
        display_items = [x for x in kept if x.get("dedup_status") != "WORKSPACE"]
    if args.only_new:
        display_items = [x for x in display_items if x.get("delta") in ("NEW", "SURGING")]

    if args.format == "json":
        payload = {
            "scan": scan_meta,
            "previous": prev_meta,
            "raw_count": len(raw_items),
            "kept_count": len(kept),
            "rejected_counts": {k: len(v) for k, v in rejected.items()},
            "errors": errors,
            "items": display_items[: args.top],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(_render_markdown(display_items, prev_meta, scan_meta, rejected, errors, args.top))


def cmd_status(_args):
    ensure_data_dir()
    conn = get_conn(DB_PATH)
    rows = get_status(conn)
    conn.close()
    print(json.dumps({"db_path": DB_PATH, "recent_scans": rows}, ensure_ascii=False, indent=2))


def cmd_init_pack(args):
    ensure_data_dir()
    sources_cfg = load_sources_config()
    media_urls = list(args.media_url or [])
    source_records = []

    if args.item_id:
        conn = get_conn(DB_PATH)
        for iid in args.item_id:
            row = conn.execute(
                "SELECT payload_json FROM scan_items WHERE item_id = ? ORDER BY id DESC LIMIT 1",
                (iid,),
            ).fetchone()
            if row:
                data = json.loads(row["payload_json"])
                source_records.append(data)
                for mu in data.get("media_urls") or []:
                    media_urls.append(mu)
        conn.close()

    for su in args.source_url or []:
        source_records.append({"board": "Manual", "title": args.title, "url": su})

    res = init_topic_pack(
        workspace_root=sources_cfg["workspace_root"],
        mascot_ref_path=sources_cfg["mascot_ref_path"],
        title=args.title,
        media_urls=media_urls,
        source_records=source_records,
        user_agent=sources_cfg.get("user_agent", "Mozilla/5.0"),
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))


def cmd_compose(args):
    res = compose_topic_dir(args.topic_dir, page=args.page)
    print(json.dumps(res, ensure_ascii=False, indent=2))


def cmd_gen_gpt(args):
    auto_cfg = load_auto_publish_config()
    sources_cfg = load_sources_config()
    brief_path = os.path.join(args.topic_dir, "auto_brief.json")
    if os.path.isfile(brief_path):
        with open(brief_path, "r", encoding="utf-8") as fh:
            brief = json.load(fh)
    else:
        brief = {
            "title": args.title or os.path.basename(args.topic_dir),
            "extra_verified_facts": args.facts or "",
        }
    if args.facts:
        brief["extra_verified_facts"] = args.facts
    res = generate_cards_with_gpt(
        topic_dir=args.topic_dir,
        brief=brief,
        auto_cfg=auto_cfg,
        mascot_ref_path=sources_cfg.get("mascot_ref_path", ""),
        dry_run=args.dry_run,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))


def cmd_publish_douyin(args):
    auto_cfg = load_auto_publish_config()
    res = publish_douyin_note(
        topic_dir=args.topic_dir,
        auto_cfg=auto_cfg,
        account=args.account,
        title=args.title,
        note=args.note,
        tags=args.tags,
        bgm=args.bgm,
        schedule=args.schedule,
        headless=args.headless,
        dry_run=args.dry_run,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))


def cmd_auto_run(args):
    res = run_auto_pipeline(
        count=args.count,
        item_id=args.item_id,
        account=args.account,
        dry_run=args.dry_run,
        skip_publish=args.skip_publish,
        force_quota=args.force_quota,
        extra_facts=args.facts or "",
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))


def cmd_install_schedule(args):
    res = install_daily_schedule(
        interval_minutes=args.every_minutes or None,
        account=args.account,
        dry_run=args.dry_run,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))


def main():
    _configure_stdio()
    parser = argparse.ArgumentParser(description="Hotspot Radar CLI for multi-source AI/tech trend monitoring.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_scan = sub.add_parser("scan", help="Fetch all fixed hotspot sources, filter, dedup, and diff.")
    p_scan.add_argument("--top", type=int, default=20, help="Number of top candidates to output.")
    p_scan.add_argument("--format", choices=("md", "json"), default="md")
    p_scan.add_argument("--include-done", action="store_true", help="Include topics already in workspace.")
    p_scan.add_argument("--only-new", action="store_true", help="Only show NEW or SURGING items vs last scan.")
    p_scan.add_argument("--no-save", action="store_true", help="Do not persist this scan to SQLite.")
    p_scan.set_defaults(func=cmd_scan)

    p_stat = sub.add_parser("status", help="Show recent radar snapshots.")
    p_stat.set_defaults(func=cmd_status)

    p_init = sub.add_parser("init-pack", help="Create a topic directory and download/extract media.")
    p_init.add_argument("--title", required=True, help="Short topic title for folder naming.")
    p_init.add_argument("--item-id", action="append", help="Item ID(s) from scan output to import.")
    p_init.add_argument("--media-url", action="append", help="Direct image/video URL(s) to download.")
    p_init.add_argument("--source-url", action="append", help="Reference article/post URL(s).")
    p_init.set_defaults(func=cmd_init_pack)

    p_comp = sub.add_parser("compose", help="Composite real screenshots into generated 3:4 base posters.")
    p_comp.add_argument("--topic-dir", required=True, help="Target topic folder path.")
    p_comp.add_argument("--page", default="all", help="01/02/03/04 or all.")
    p_comp.set_defaults(func=cmd_compose)

    p_gpt = sub.add_parser("gen-gpt", help="Generate freestyle 3:4 cards via Codex gpt-6.3-astra.")
    p_gpt.add_argument("--topic-dir", required=True, help="Target topic folder path.")
    p_gpt.add_argument("--title", default="", help="Optional topic title override.")
    p_gpt.add_argument("--facts", default="", help="Optional extra verified facts text.")
    p_gpt.add_argument("--dry-run", action="store_true", help="Write prompt and show command without executing.")
    p_gpt.set_defaults(func=cmd_gen_gpt)

    p_pub = sub.add_parser("publish-douyin", help="Publish generated cards to Douyin graphic account via sau.")
    p_pub.add_argument("--topic-dir", required=True, help="Target topic folder path.")
    p_pub.add_argument("--account", default=None, help="Douyin account alias (default from auto_publish.json).")
    p_pub.add_argument("--title", default=None, help="Title override (max 20 chars, zero emoji).")
    p_pub.add_argument("--note", default=None, help="Body copy override.")
    p_pub.add_argument("--tags", default=None, help="Comma-separated tags (hard-capped at 5).")
    p_pub.add_argument("--bgm", default=None, help="Optional BGM name.")
    p_pub.add_argument("--schedule", default=None, help="Optional schedule time YYYY-MM-DD HH:MM.")
    p_pub.add_argument("--headless", action="store_true", default=None, help="Force headless browser.")
    p_pub.add_argument("--dry-run", action="store_true", help="Validate payload and print command only.")
    p_pub.set_defaults(func=cmd_publish_douyin)

    p_auto = sub.add_parser("auto-run", help="End-to-end scan -> GPT-6.3 Astra freestyle cards -> Douyin publish.")
    p_auto.add_argument("--count", type=int, default=1, help="Number of posts to produce in this run.")
    p_auto.add_argument("--item-id", default=None, help="Optional specific radar item_id to run.")
    p_auto.add_argument("--account", default=None, help="Douyin account alias (default: hotspot).")
    p_auto.add_argument("--facts", default="", help="Optional verified facts to attach to the brief.")
    p_auto.add_argument("--skip-publish", action="store_true", help="Generate cards only without publishing.")
    p_auto.add_argument("--force-quota", action="store_true", help="Bypass daily 2-post quota check.")
    p_auto.add_argument("--dry-run", action="store_true", help="Prepare brief/prompt and preview commands only.")
    p_auto.set_defaults(func=cmd_auto_run)

    p_sched = sub.add_parser("install-schedule", help="Install silent periodic radar watcher (2/day, >=2h gap).")
    p_sched.add_argument("--every-minutes", type=int, default=0, help="Polling interval in minutes (default 60).")
    p_sched.add_argument("--account", default=None, help="Douyin account alias.")
    p_sched.add_argument("--dry-run", action="store_true", help="Preview schtasks command without registering.")
    p_sched.set_defaults(func=cmd_install_schedule)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
