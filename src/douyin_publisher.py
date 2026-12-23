import json
import os
import re
import subprocess
import time
import urllib.request

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

_EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001F9FF"
    "\U0001FA00-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U0000FE00-\U0000FE0F"
    "]+",
    flags=re.UNICODE,
)


def sanitize_title(title, max_len=20):
    cleaned = _EMOJI_RE.sub("", str(title or "")).replace("\n", " ").strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip(" ,.;:!?-")
    return cleaned


def sanitize_tags(tags, max_tags=5):
    if isinstance(tags, str):
        raw_list = [t.strip() for t in re.split(r"[,#\s]+", tags) if t.strip()]
    else:
        raw_list = [str(t).strip().lstrip("#") for t in (tags or []) if str(t).strip()]
    deduped = []
    for t in raw_list:
        t_clean = _EMOJI_RE.sub("", t).strip()
        if t_clean and t_clean not in deduped:
            deduped.append(t_clean)
    return deduped[:max_tags]


def sanitize_note(note, max_len=1000):
    cleaned = _EMOJI_RE.sub("", str(note or "")).strip()
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len]
    return cleaned


def resolve_cookie_path(auto_cfg, account=None):
    acct = account or auto_cfg.get("douyin_account", "hotspot")
    cookie_dir = auto_cfg.get("sau_cookie_dir") or os.environ.get("SAU_COOKIE_DIR", "")
    return os.path.join(cookie_dir, f"douyin_{acct}.json")


def check_account_logged_in(auto_cfg, account=None, verify_remote=True):
    cookie_path = resolve_cookie_path(auto_cfg, account=account)
    exists = os.path.isfile(cookie_path) and os.path.getsize(cookie_path) > 50
    if not exists:
        return False, cookie_path
    if not verify_remote:
        return True, cookie_path
    try:
        data = json.load(open(cookie_path, "r", encoding="utf-8"))
        ck = "; ".join(
            f"{c['name']}={c['value']}"
            for c in data.get("cookies", [])
            if "douyin.com" in str(c.get("domain", ""))
        )
        if not ck:
            return False, cookie_path
        req = urllib.request.Request(
            "https://creator.douyin.com/web/api/media/user/info/",
            headers={"User-Agent": "Mozilla/5.0", "Cookie": ck},
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        raw = opener.open(req, timeout=8).read().decode("utf-8", "ignore")
        info = json.loads(raw)
        return int(info.get("status_code", -1)) == 0, cookie_path
    except Exception:
        return True, cookie_path


def find_publish_images(topic_dir):
    candidates = [
        os.path.join(topic_dir, "cards_gpt"),
        topic_dir,
    ]
    for folder in candidates:
        if not os.path.isdir(folder):
            continue
        imgs = [
            os.path.join(folder, f)
            for f in sorted(os.listdir(folder))
            if re.match(r"^0[1-9]_final\.(png|jpg|jpeg|webp)$", f.lower())
        ]
        if imgs:
            return imgs
    gpt_dir = os.path.join(topic_dir, "cards_gpt")
    if os.path.isdir(gpt_dir):
        imgs = [
            os.path.join(gpt_dir, f)
            for f in sorted(os.listdir(gpt_dir))
            if f.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))
        ]
        if imgs:
            return imgs
    return []


def publish_douyin_note(
    topic_dir,
    auto_cfg,
    account=None,
    title=None,
    note=None,
    tags=None,
    bgm=None,
    schedule=None,
    headless=None,
    dry_run=False,
):
    acct = account or auto_cfg.get("douyin_account", "hotspot")
    sau_exe = auto_cfg.get("sau_exe") or os.environ.get("SAU_EXE", "")
    if not os.path.isfile(sau_exe):
        raise FileNotFoundError(f"sau.exe not found: {sau_exe}")

    meta_path = os.path.join(topic_dir, "douyin_meta.json")
    meta = {}
    if os.path.isfile(meta_path):
        with open(meta_path, "r", encoding="utf-8") as fh:
            meta = json.load(fh)

    final_title = sanitize_title(
        title or meta.get("title") or os.path.basename(topic_dir),
        max_len=int(auto_cfg.get("max_title_len", 20)),
    )
    final_note = sanitize_note(note if note is not None else meta.get("note", ""))
    final_tags = sanitize_tags(
        tags if tags is not None else meta.get("tags", []),
        max_tags=int(auto_cfg.get("max_tags", 5)),
    )
    images = find_publish_images(topic_dir)
    if not images:
        raise FileNotFoundError(f"No final card images found in {topic_dir}")

    note_file = os.path.join(topic_dir, "douyin_note_payload.txt")
    with open(note_file, "w", encoding="utf-8") as fh:
        fh.write(final_note)

    logged_in, cookie_path = check_account_logged_in(auto_cfg, account=acct)

    cmd = [
        sau_exe,
        "douyin",
        "upload-note",
        "--account",
        acct,
        "--images",
        *images,
        "--title",
        final_title,
        "--notef",
        note_file,
    ]
    if final_tags:
        cmd.extend(["--tags", ",".join(final_tags)])
    use_bgm = bgm if bgm is not None else auto_cfg.get("default_bgm", "")
    if use_bgm:
        cmd.extend(["--bgm", use_bgm])
    if schedule:
        cmd.extend(["--schedule", schedule])

    use_headless = auto_cfg.get("headless_publish", False) if headless is None else bool(headless)
    cmd.append("--headless" if use_headless else "--headed")

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "account": acct,
            "cookie_ready": logged_in,
            "cookie_path": cookie_path,
            "title": final_title,
            "note": final_note,
            "tags": final_tags,
            "images": images,
            "cmd": cmd,
        }

    if not logged_in:
        return {
            "ok": False,
            "error": f"Account '{acct}' is not logged in. Run login_douyin_{acct}.bat first.",
            "cookie_path": cookie_path,
            "cmd": cmd,
        }

    t0 = time.time()
    pub_env = dict(os.environ)
    pub_env["SAU_DIRECT_MODE"] = "1"
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        pub_env.pop(key, None)
    proc = subprocess.run(
        cmd,
        cwd=os.path.dirname(os.path.dirname(os.path.dirname(sau_exe))),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=pub_env,
        creationflags=CREATE_NO_WINDOW if use_headless else 0,
        timeout=300,
        check=False,
    )
    elapsed = round(time.time() - t0, 1)
    output_log = (proc.stdout or b"").decode("utf-8", errors="replace")
    log_path = os.path.join(topic_dir, "douyin_publish.log")
    with open(log_path, "w", encoding="utf-8") as fh:
        fh.write(output_log)

    return {
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
        "elapsed_sec": elapsed,
        "account": acct,
        "title": final_title,
        "tags": final_tags,
        "images": images,
        "log_path": log_path,
        "log_tail": output_log[-1000:],
    }
