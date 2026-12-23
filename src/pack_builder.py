import datetime
import json
import os
import re

from src.config_loader import TEMPLATES_DIR
from src.media_tools import download_media, extract_keyframes


def _safe_dirname(title):
    cleaned = re.sub(r'[\\/:*?"<>|\r\n]+', "_", title).strip(" _.")
    return cleaned[:70] or "Hotspot_Topic"


def _read_template(name):
    path = os.path.join(TEMPLATES_DIR, name)
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def init_topic_pack(
    workspace_root,
    mascot_ref_path,
    title,
    media_urls=None,
    source_records=None,
    user_agent="Mozilla/5.0",
    suffix="graphic",
):
    date_tag = datetime.datetime.now().strftime("%Y%m%d")
    folder_name = f"{_safe_dirname(title)}_{date_tag}"
    topic_dir = os.path.join(workspace_root, folder_name)
    raw_dir = os.path.join(topic_dir, "assets", "raw")
    shot_dir = os.path.join(topic_dir, "assets", "screenshots")
    base_dir = os.path.join(topic_dir, "raw_bases")

    for d in (topic_dir, raw_dir, shot_dir, base_dir):
        os.makedirs(d, exist_ok=True)

    downloaded = []
    extracted_frames = []
    media_urls = list(dict.fromkeys(media_urls or []))
    for idx, url in enumerate(media_urls, 1):
        try:
            saved_path, size_bytes = download_media(
                url, raw_dir, f"media_{idx:02d}", user_agent=user_agent
            )
            downloaded.append({"url": url, "path": saved_path, "bytes": size_bytes})
            if saved_path.lower().endswith((".mp4", ".mov", ".webm")):
                dur, frames = extract_keyframes(saved_path, shot_dir, prefix=f"video_{idx:02d}_frame")
                extracted_frames.extend(frames)
        except Exception as exc:
            downloaded.append({"url": url, "error": str(exc)})

    source_lines = []
    for rec in source_records or []:
        source_lines.append(
            f"- [{rec.get('board', 'Source')}] {rec.get('title', '')} | {rec.get('url', '')}"
        )
    source_block = "\n".join(source_lines) if source_lines else "- (To be filled during verification)"

    repl = {
        "{{TOPIC_TITLE}}": title,
        "{{DATE}}": datetime.datetime.now().strftime("%Y-%m-%d"),
        "{{TOPIC_DIR}}": topic_dir,
        "{{MASCOT_REF}}": mascot_ref_path,
        "{{SOURCE_LIST}}": source_block,
    }

    doc_map = [
        ("01_copy_template.md", "01_copy_xhs_douyin_wechat.md"),
        ("02_verify_template.md", "02_source_verification.md"),
        ("03_prompts_4styles_template.md", "03_prompts_4styles_chatgpt_image_2.md"),
        ("embed_runner_template.py", "04_embed_real_assets.py"),
    ]
    created_files = []
    for tpl_name, out_name in doc_map:
        body = _read_template(tpl_name)
        for k, v in repl.items():
            body = body.replace(k, v)
        out_path = os.path.join(topic_dir, out_name)
        if not os.path.exists(out_path):
            with open(out_path, "w", encoding="utf-8") as fh:
                fh.write(body)
        created_files.append(out_path)

    manifest_path = os.path.join(shot_dir, "manifest.json")
    if not os.path.exists(manifest_path):
        default_manifest = {
            "01": {"asset": "01_cover_real.png", "box": [0.06, 0.42, 0.68, 0.76], "mode": "cover"},
            "02": {"asset": "02_detail_real.png", "box": [0.06, 0.36, 0.68, 0.82], "mode": "contain"},
            "03": {"asset": "03_compare_real.png", "box": [0.06, 0.40, 0.68, 0.80], "mode": "contain"},
            "04": {"asset": "04_closing_real.png", "box": [0.06, 0.38, 0.68, 0.78], "mode": "contain"},
        }
        with open(manifest_path, "w", encoding="utf-8") as fh:
            json.dump(default_manifest, fh, ensure_ascii=False, indent=2)
        created_files.append(manifest_path)

    return {
        "topic_dir": topic_dir,
        "created_files": created_files,
        "downloaded_media": downloaded,
        "extracted_frames": extracted_frames,
    }
