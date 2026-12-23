import datetime
import json
import os
import sqlite3


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS scans (
    scan_id INTEGER PRIMARY KEY AUTOINCREMENT,
    scanned_at TEXT NOT NULL,
    total_raw INTEGER NOT NULL,
    total_kept INTEGER NOT NULL,
    errors_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS scan_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    scan_id INTEGER NOT NULL,
    item_id TEXT NOT NULL,
    source TEXT NOT NULL,
    board TEXT NOT NULL,
    rank_pos INTEGER NOT NULL,
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    score REAL NOT NULL,
    dedup_status TEXT NOT NULL,
    fit_tag TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    FOREIGN KEY(scan_id) REFERENCES scans(scan_id)
);

CREATE INDEX IF NOT EXISTS idx_scan_items_scan ON scan_items(scan_id);
CREATE INDEX IF NOT EXISTS idx_scan_items_item ON scan_items(item_id);
"""


def get_conn(db_path):
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


def get_previous_scan_map(conn):
    row = conn.execute("SELECT scan_id, scanned_at FROM scans ORDER BY scan_id DESC LIMIT 1").fetchone()
    if not row:
        return None, {}
    prev_id = row["scan_id"]
    prev_at = row["scanned_at"]
    rows = conn.execute(
        "SELECT item_id, title, rank_pos, score FROM scan_items WHERE scan_id = ?",
        (prev_id,),
    ).fetchall()
    by_id = {}
    by_title = {}
    for r in rows:
        info = {"rank": r["rank_pos"], "score": r["score"], "title": r["title"]}
        by_id[r["item_id"]] = info
        by_title[r["title"].strip().lower()[:60]] = info
    return {"scan_id": prev_id, "scanned_at": prev_at}, {"by_id": by_id, "by_title": by_title}


def annotate_deltas(items, prev_index):
    by_id = prev_index.get("by_id", {})
    by_title = prev_index.get("by_title", {})
    for it in items:
        key_t = it["title"].strip().lower()[:60]
        prev = by_id.get(it["id"]) or by_title.get(key_t)
        if not prev:
            it["delta"] = "NEW"
            it["score"] = round(it["score"] + 6.0, 1)
        elif it["score"] >= prev["score"] + 8.0 or it.get("rank", 99) <= prev["rank"] - 3:
            it["delta"] = "SURGING"
        else:
            it["delta"] = "SEEN"
    items.sort(key=lambda x: (0 if x["delta"] == "NEW" else (1 if x["delta"] == "SURGING" else 2), -x["score"]))
    return items


def save_scan(conn, total_raw, kept_items, errors):
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
    cur = conn.execute(
        "INSERT INTO scans (scanned_at, total_raw, total_kept, errors_json) VALUES (?, ?, ?, ?)",
        (now_iso, total_raw, len(kept_items), json.dumps(errors, ensure_ascii=False)),
    )
    scan_id = cur.lastrowid
    for it in kept_items:
        conn.execute(
            """
            INSERT INTO scan_items
            (scan_id, item_id, source, board, rank_pos, title, url, score, dedup_status, fit_tag, payload_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                scan_id,
                it["id"],
                it["source"],
                it["board"],
                int(it.get("rank", 99)),
                it["title"],
                it.get("url", ""),
                float(it.get("score", 0.0)),
                it.get("dedup_status", "FRESH"),
                it.get("fit_tag", "GRAPHIC_OR_VIDEO"),
                json.dumps(it, ensure_ascii=False),
            ),
        )
    conn.commit()
    return scan_id, now_iso


def get_status(conn):
    rows = conn.execute(
        "SELECT scan_id, scanned_at, total_raw, total_kept FROM scans ORDER BY scan_id DESC LIMIT 5"
    ).fetchall()
    return [dict(r) for r in rows]
