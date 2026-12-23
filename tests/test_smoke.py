import datetime
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.auto_pipeline import check_publish_guards
from src.config_loader import load_auto_publish_config, load_rules_config, load_sources_config
from src.dedup import check_duplicate, load_existing_history
from src.douyin_publisher import sanitize_tags, sanitize_title
from src.filter_rank import filter_and_rank
from src.gpt_generator import build_freestyle_prompt
from src.store import annotate_deltas, get_conn, get_previous_scan_map, save_scan


def test_all_python_files_pure_ascii():
    bad = []
    for dirpath, _dirs, files in os.walk(ROOT):
        for fn in files:
            if not fn.endswith(".py"):
                continue
            full = os.path.join(dirpath, fn)
            data = open(full, "rb").read()
            non_ascii = [b for b in data if b >= 128]
            if non_ascii:
                bad.append((full, len(non_ascii)))
    assert not bad, f"Non-ASCII bytes found in Python files: {bad}"


def test_filter_and_store_delta():
    sources_cfg = load_sources_config()
    rules_cfg = load_rules_config()
    history = load_existing_history(
        sources_cfg["workspace_root"],
        sources_cfg["ledger_path"],
        rules_cfg["dedup_stopwords"],
    )
    sample = [
        {
            "id": "t1",
            "source": "aihot",
            "board": "AIHOT",
            "rank": 1,
            "title": "OpenAI GPT-7 breakthrough passes Lean proof verification",
            "summary": "OpenAI GPT-7 breakthrough passes Lean proof verification",
            "url": "https://example.com/1",
            "media_urls": ["https://example.com/a.jpg"],
            "metrics": {"views": 120000},
        },
        {
            "id": "t2",
            "source": "newsnow:weibo",
            "board": "Weibo",
            "rank": 1,
            "title": "NBA game highlights tonight",
            "summary": "NBA game highlights tonight",
            "url": "https://example.com/2",
            "media_urls": [],
            "metrics": {},
        },
    ]
    kept, rejected = filter_and_rank(sample, sources_cfg, rules_cfg, history, check_duplicate)
    assert len(kept) == 1 and kept[0]["id"] == "t1"
    assert len(rejected["R6"]) == 1

    with tempfile.TemporaryDirectory() as td:
        db = os.path.join(td, "test.db")
        conn = get_conn(db)
        prev_meta, prev_idx = get_previous_scan_map(conn)
        assert prev_meta is None
        annotate_deltas(kept, prev_idx)
        assert kept[0]["delta"] == "NEW"
        save_scan(conn, 2, kept, [])

        prev_meta2, prev_idx2 = get_previous_scan_map(conn)
        assert prev_meta2 is not None
        kept2 = [dict(kept[0])]
        annotate_deltas(kept2, prev_idx2)
        assert kept2[0]["delta"] == "SEEN"
        conn.close()


def test_auto_publish_helpers():
    cfg = load_auto_publish_config()
    assert cfg["douyin_account"] == "hotspot"
    assert cfg["codex_model"] == "gpt-6.3-astra"
    assert int(cfg["daily_posts"]) == 2
    assert int(cfg["max_tags"]) == 5

    t = sanitize_title("AI News Update With Very Long Title Over Twenty Chars", max_len=20)
    assert len(t) <= 20
    tags = sanitize_tags(["#AI", "Tech", "OpenAI", "Douyin", "News", "Extra6", "Extra7"], max_tags=5)
    assert len(tags) == 5
    assert tags[0] == "AI"

    with tempfile.TemporaryDirectory() as td:
        prompt = build_freestyle_prompt(td, {"title": "Test Topic", "score": 88}, cfg)
        assert "FULL CREATIVE FREEDOM" in prompt
        assert "01_final.png" in prompt
        assert "douyin_meta.json" in prompt

    t_now = datetime.datetime(2026, 12, 14, 15, 0, 0)
    ok_empty, _ = check_publish_guards("hotspot", cfg, history=[], now=t_now)
    assert ok_empty is True

    recent_hist = [{"account": "hotspot", "published_ok": True, "published_at": "2026-12-14T13:30:00"}]
    ok_cool, reason_cool = check_publish_guards("hotspot", cfg, history=recent_hist, now=t_now)
    assert ok_cool is False and "Cooldown" in reason_cool

    spaced_hist = [{"account": "hotspot", "published_ok": True, "published_at": "2026-12-14T12:30:00"}]
    ok_spaced, _ = check_publish_guards("hotspot", cfg, history=spaced_hist, now=t_now)
    assert ok_spaced is True

    full_hist = [
        {"account": "hotspot", "published_ok": True, "published_at": "2026-12-14T09:00:00"},
        {"account": "hotspot", "published_ok": True, "published_at": "2026-12-14T12:00:00"},
    ]
    ok_full, reason_full = check_publish_guards("hotspot", cfg, history=full_hist, now=t_now)
    assert ok_full is False and "Daily quota" in reason_full


if __name__ == "__main__":
    test_all_python_files_pure_ascii()
    test_filter_and_store_delta()
    test_auto_publish_helpers()
    print("ALL SMOKE TESTS & ASCII CHECK PASSED")
