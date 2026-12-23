import json
import os
import subprocess
import urllib.parse
import urllib.request
import zipfile
from PIL import Image, ImageOps


CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def _guess_ext(url, content_type=""):
    path = urllib.parse.urlparse(url).path.lower()
    for ext in (".mp4", ".mov", ".webm", ".png", ".jpg", ".jpeg", ".webp", ".gif"):
        if path.endswith(ext):
            return ext
    ct = (content_type or "").lower()
    if "mp4" in ct:
        return ".mp4"
    if "png" in ct:
        return ".png"
    if "webp" in ct:
        return ".webp"
    return ".jpg"


def download_media(url, dest_dir, stem, user_agent="Mozilla/5.0", timeout=25):
    os.makedirs(dest_dir, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": user_agent})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        ct = resp.headers.get("Content-Type", "")
        data = resp.read()
    ext = _guess_ext(url, ct)
    out_path = os.path.join(dest_dir, f"{stem}{ext}")
    with open(out_path, "wb") as fh:
        fh.write(data)
    return out_path, len(data)


def extract_keyframes(video_path, out_dir, prefix="frame", fracs=(0.10, 0.35, 0.65, 0.90)):
    os.makedirs(out_dir, exist_ok=True)
    probe_cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        video_path,
    ]
    raw_dur = subprocess.check_output(probe_cmd, creationflags=CREATE_NO_WINDOW).decode("utf-8", "ignore").strip()
    dur = max(0.5, float(raw_dur))
    frames = []
    for idx, frac in enumerate(fracs, 1):
        ts = round(dur * frac, 2)
        out_png = os.path.join(out_dir, f"{prefix}_{idx}_{ts}s.png")
        cmd = [
            "ffmpeg",
            "-y",
            "-ss",
            str(ts),
            "-i",
            video_path,
            "-frames:v",
            "1",
            out_png,
        ]
        subprocess.run(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=CREATE_NO_WINDOW,
            check=False,
        )
        if os.path.isfile(out_png) and os.path.getsize(out_png) > 0:
            frames.append(out_png)
    return dur, frames


def embed_single_asset(base_path, asset_path, out_path, box_ratio, mode="cover"):
    base = Image.open(base_path).convert("RGBA")
    asset = Image.open(asset_path).convert("RGBA")
    bw, bh = base.size

    x1 = int(bw * box_ratio[0])
    y1 = int(bh * box_ratio[1])
    x2 = int(bw * box_ratio[2])
    y2 = int(bh * box_ratio[3])
    tw = max(1, x2 - x1)
    th = max(1, y2 - y1)

    if mode == "cover":
        fitted = ImageOps.fit(asset, (tw, th), method=Image.Resampling.LANCZOS)
        base.paste(fitted, (x1, y1), fitted)
    else:
        fitted = ImageOps.contain(asset, (tw, th), method=Image.Resampling.LANCZOS)
        ox = x1 + (tw - fitted.width) // 2
        oy = y1 + (th - fitted.height) // 2
        base.paste(fitted, (ox, oy), fitted)

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    base.convert("RGB").save(out_path, quality=95)
    return out_path


def compose_topic_dir(topic_dir, page="all"):
    shot_dir = os.path.join(topic_dir, "assets", "screenshots")
    manifest_path = os.path.join(shot_dir, "manifest.json")
    base_dir = os.path.join(topic_dir, "raw_bases")

    with open(manifest_path, "r", encoding="utf-8") as fh:
        slots = json.load(fh)

    pages = ["01", "02", "03", "04"] if page == "all" else [page]
    results = []
    for pg in pages:
        cfg = slots.get(pg)
        if not cfg:
            continue
        candidates = (
            [
                f
                for f in os.listdir(base_dir)
                if f.startswith(pg) and f.lower().endswith((".png", ".jpg", ".jpeg"))
            ]
            if os.path.isdir(base_dir)
            else []
        )
        if not candidates:
            continue
        asset_path = os.path.join(shot_dir, cfg["asset"])
        if not os.path.isfile(asset_path):
            continue
        base_path = os.path.join(base_dir, sorted(candidates)[0])
        out_path = os.path.join(topic_dir, f"{pg}_final.png")
        embed_single_asset(base_path, asset_path, out_path, cfg["box"], cfg.get("mode", "cover"))
        results.append(out_path)

    grid_path = None
    zip_path = None
    if len(results) == 4:
        imgs = [Image.open(p).convert("RGB") for p in results]
        w, h = imgs[0].size
        tw, th = w // 2, h // 2
        grid = Image.new("RGB", (tw * 2 + 24, th * 2 + 24), (242, 240, 236))
        positions = [(0, 0), (tw + 24, 0), (0, th + 24), (tw + 24, th + 24)]
        for im, pos in zip(imgs, positions):
            grid.paste(im.resize((tw, th), Image.Resampling.LANCZOS), pos)
        grid_path = os.path.join(topic_dir, "overview_2x2.jpg")
        grid.save(grid_path, quality=92)

        zip_path = os.path.join(topic_dir, "cards_final_4x.zip")
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for p in results:
                zf.write(p, os.path.basename(p))

    return {"finals": results, "grid": grid_path, "zip": zip_path}
