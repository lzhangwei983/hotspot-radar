import glob
import json
import os
import re
import shutil
import subprocess
import time

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def find_codex_binary(configured_path=""):
    if configured_path and os.path.isfile(configured_path):
        return configured_path

    cfg_toml = os.path.join(os.path.expanduser("~"), ".codex", "config.toml")
    if os.path.isfile(cfg_toml):
        try:
            text = open(cfg_toml, "r", encoding="utf-8", errors="ignore").read()
            m = re.search(r"CODEX_CLI_PATH\s*=\s*['\"]([^'\"]+)['\"]", text)
            if m:
                cand = m.group(1).replace("\\\\", "\\")
                if os.path.isfile(cand):
                    return cand
        except Exception:
            pass

    patterns = [
        r"C:\Program Files\WindowsApps\OpenAI.Codex_*\app\resources\codex.exe",
    ]
    matches = []
    for pat in patterns:
        matches.extend(glob.glob(pat))
    if matches:
        matches.sort(reverse=True)
        return matches[0]
    found = shutil.which("codex")
    if found:
        return found
    raise FileNotFoundError("Codex CLI binary not found on PATH or WindowsApps.")


def _clean_codex_env():
    env = dict(os.environ)
    for key in ("ALL_PROXY", "all_proxy"):
        env.pop(key, None)
    return env


def _collect_real_assets(topic_dir):
    shot_dir = os.path.join(topic_dir, "assets", "screenshots")
    raw_dir = os.path.join(topic_dir, "assets", "raw")
    assets = []
    for folder in (shot_dir, raw_dir):
        if not os.path.isdir(folder):
            continue
        for fn in sorted(os.listdir(folder)):
            if fn.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
                assets.append(os.path.join(folder, fn))
    return assets[:6]


def build_freestyle_prompt(topic_dir, brief, auto_cfg, mascot_ref_path=""):
    cards_dir = os.path.join(topic_dir, "cards_gpt")
    meta_path = os.path.join(topic_dir, "douyin_meta.json")
    cards_count = int(auto_cfg.get("cards_count", 4))
    max_title_len = int(auto_cfg.get("max_title_len", 20))
    max_tags = int(auto_cfg.get("max_tags", 5))
    brand_name = auto_cfg.get("brand_name", "Creator")
    real_assets = _collect_real_assets(topic_dir)

    brief_json = json.dumps(brief, ensure_ascii=False, indent=2)
    assets_block = "\n".join(f"- {p}" for p in real_assets) if real_assets else "- (No downloaded screenshots; create clean editorial/infographic visuals without fabricating fake chat logs or fake celebrity photos.)"
    mascot_line = (
        f"- Brand mascot reference image (optional subtle companion, adapt pose/mood freely): {mascot_ref_path}"
        if mascot_ref_path and os.path.isfile(mascot_ref_path)
        else "- No external mascot file required."
    )

    lines = [
        "You are the creative director and visual designer for a high-taste Chinese AI/tech Douyin graphic-post channel.",
        f"Brand/IP signature: {brand_name} (keep brand identity consistent; never misspell it).",
        "",
        "## Hotspot Brief (Verified Facts)",
        brief_json,
        "",
        "## Available Local Assets",
        mascot_line,
        "Real media/screenshots in this topic folder:",
        assets_block,
        "",
        "## Creative Freedom & Design Goals",
        f"1. Design and generate {cards_count} cohesive vertical 3:4 Douyin graphic cards (1080x1440 or higher 3:4 PNG/JPG).",
        "2. FULL CREATIVE FREEDOM: Do NOT lock into a rigid fixed template. Choose the most compelling visual style, color palette, typography hierarchy, and art direction tailored specifically to THIS hotspot topic (magazine editorial, clean data poster, retro print, crisp dark gallery, documentary collage, etc.). Avoid cheap neon clutter.",
        "3. Use your native image generation tool (image_gen / image_gen__imagegen) to generate the artwork. Use the configured local/native image generation tool rather than unconfigured third-party relays.",
        "4. Real evidence integrity: If real screenshots/frames exist above and fit the narrative, you may cleanly composite them with Python/Pillow into reserved layout slots so real evidence stays sharp and authentic instead of AI-hallucinated.",
        "5. Narrative flow across the 4 cards (Simplified Chinese crisp readable text, no gibberish):",
        "   - 01_final.png: High-impact cover hook (1-second scroll-stopper title + core visual).",
        "   - 02_final.png: Key facts / timeline / verified numbers.",
        "   - 03_final.png: Deep twist, comparison, or why it matters to ordinary people.",
        "   - 04_final.png: Sharp takeaway & thought-provoking closing question (no preachy lecture).",
        f"6. Save the final {cards_count} images directly into: {cards_dir}",
        "   Exact filenames: 01_final.png, 02_final.png, 03_final.png, 04_final.png",
        f"7. Also write a UTF-8 JSON file at: {meta_path}",
        "   Exact JSON schema:",
        "   {",
        f'     "title": "Punchy Douyin title in Chinese, strictly <= {max_title_len} characters, ZERO emoji",',
        '     "note": "Short, sharp Douyin body copy in Chinese (80-220 chars, no preachy filler, no pinned-comment instructions)",',
        f'     "tags": ["tag1", "tag2", "tag3"]  // 3 to {max_tags} Chinese/tech hashtags WITHOUT leading #',
        '     "style_chosen": "One short phrase describing the visual style you chose for this topic"',
        "   }",
        "8. Verify all 4 image files exist, are non-empty, and douyin_meta.json is valid JSON before finishing.",
    ]
    return "\n".join(lines)


def _find_generated_cards(cards_dir, expected=4):
    if not os.path.isdir(cards_dir):
        return []
    found = []
    for idx in range(1, expected + 1):
        prefix = f"{idx:02d}_"
        matches = [
            f
            for f in sorted(os.listdir(cards_dir))
            if f.startswith(prefix) and f.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))
        ]
        if matches:
            found.append(os.path.join(cards_dir, matches[0]))
    if len(found) < expected:
        all_imgs = [
            os.path.join(cards_dir, f)
            for f in sorted(os.listdir(cards_dir))
            if f.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))
        ]
        if len(all_imgs) >= expected:
            return all_imgs[:expected]
    return found


def generate_cards_with_gpt(
    topic_dir,
    brief,
    auto_cfg,
    mascot_ref_path="",
    dry_run=False,
):
    cards_dir = os.path.join(topic_dir, "cards_gpt")
    os.makedirs(cards_dir, exist_ok=True)
    prompt_path = os.path.join(topic_dir, "codex_freestyle_prompt.txt")
    last_msg_path = os.path.join(topic_dir, "codex_last_message.txt")
    log_path = os.path.join(topic_dir, "codex_exec.log")
    meta_path = os.path.join(topic_dir, "douyin_meta.json")

    prompt_text = build_freestyle_prompt(topic_dir, brief, auto_cfg, mascot_ref_path=mascot_ref_path)
    with open(prompt_path, "w", encoding="utf-8") as fh:
        fh.write(prompt_text)

    codex_bin = find_codex_binary(auto_cfg.get("codex_bin", ""))
    model = auto_cfg.get("codex_model", "gpt-6.3-astra")
    reasoning = auto_cfg.get("codex_reasoning_effort", "low")
    timeout_sec = int(auto_cfg.get("codex_timeout_sec", 420))

    cmd = [
        codex_bin,
        "exec",
        "--skip-git-repo-check",
        "--ephemeral",
        "-s",
        "danger-full-access",
        "-C",
        topic_dir,
        "-c",
        'approval_policy="never"',
        "-c",
        f'model_reasoning_effort="{reasoning}"',
        "-o",
        last_msg_path,
        "-",
    ]
    if model and model.lower() not in ("default", "auto"):
        cmd[2:2] = ["-m", model]

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "codex_bin": codex_bin,
            "model": model,
            "prompt_path": prompt_path,
            "cmd": cmd,
        }

    t0 = time.time()
    # Single-shot circuit breaker: never loop-retry image generation on failure.
    proc = subprocess.run(
        cmd,
        input=prompt_text.encode("utf-8"),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=_clean_codex_env(),
        creationflags=CREATE_NO_WINDOW,
        timeout=timeout_sec,
        check=False,
    )
    elapsed = round(time.time() - t0, 1)
    raw_log = (proc.stdout or b"").decode("utf-8", errors="replace")
    with open(log_path, "w", encoding="utf-8") as fh:
        fh.write(raw_log)

    cards = _find_generated_cards(cards_dir, expected=int(auto_cfg.get("cards_count", 4)))
    meta = None
    if os.path.isfile(meta_path):
        try:
            with open(meta_path, "r", encoding="utf-8") as fh:
                meta = json.load(fh)
        except Exception:
            meta = None

    ok = proc.returncode == 0 and len(cards) >= 1
    return {
        "ok": ok,
        "returncode": proc.returncode,
        "elapsed_sec": elapsed,
        "model": model,
        "cards_dir": cards_dir,
        "cards": cards,
        "meta_path": meta_path if meta else None,
        "meta": meta,
        "log_path": log_path,
        "last_msg_path": last_msg_path if os.path.isfile(last_msg_path) else None,
    }
