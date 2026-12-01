#!/usr/bin/env python3
"""
Autonomous Dual-Track Daily Updater for 东东设计万物 (15 works/day, strict 1 anim + 5 work photos).

Restored Real-AI-First Architecture (V3.5 HD):
  - Track A — 13 Cutting-Edge AI Works / day (Claude-leaning ~70% + Other Top Models ~30%,
              Game-heavy ~6 games + 3 web + 2 app + 1 design + 1 product):
      * Source 1: Awesome Fable 5.2 Showcase (Claude Fable 5.2) — fetches full 1080p MP4
                  from skillry.dev (video.*.w1920.mp4 / video.*.mp4) when available,
                  with seamless animated WebP fallback!
      * Source 2: VibeFather Live Templates (vibefather.ai/templates pages 1-4) +
                  awesome-vibe-coding-websites README — real AI-built games, 3D apps,
                  interactive tools & websites by Claude / Gemini / GPT / DeepSeek / Kimi,
                  decoded from 1440x900 HD MP4 (with multi-frame WebP fallback).
      * Strict ban on boring generic brochure templates & low-value text/webcam clips.
  - Track B — 2 High-Quality World Design & 3D Works / day:
      * Rotating 2 distinct disciplines/day across 建筑 / 工业设计 / 美术 / 3D 渲染 / 商品 3D 展板.
      * Sources: BlenderArtists Hall-of-Fame (likes >= 150, >= 1000px HD renders),
                 ArchDaily large_jpg (1600px+), Dezeen Architecture & Design (2364px),
                 Colossal Fine Art (1600px), Designboom Design & Art (1200px+).
      * Strictly single-work features (rejects listicles, crafts, floorplan-only sets).

Strict 6-Image Contract (ENFORCED FOR EVERY WORK):
  - Image 1 (-1.webp): 1 smooth animated WebP (n_frames >= 5, <= 650 KB, loop=0)
  - Images 2..6 (-2.jpg .. -6.jpg): 5 distinct high-res reference JPGs strictly from the SAME work.
  Any candidate failing the 6-image or visual quality check is skipped cleanly.

Usage:
  python scripts/update-data.py
  python scripts/update-data.py --ai-quota 13 --design-quota 2
  python scripts/update-data.py --skip-if-today
  python scripts/update-data.py --dry-run
"""
import argparse
import datetime
import html
import io
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from PIL import Image, ImageFilter, ImageOps, ImageStat

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
REFS_DIR = ROOT / "assets" / "refs"
FEED_PATH = DATA_DIR / "daily-feed.json"
SEED_DATA_JS = ROOT / "src" / "linear" / "data.js"

DATA_DIR.mkdir(parents=True, exist_ok=True)
REFS_DIR.mkdir(parents=True, exist_ok=True)

UA_BROWSER = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
UA_BOT = "DongDongDesignVault/2.0 (https://github.com/huanghd1/dong-wanzhao)"
CTX = ssl._create_unverified_context()
TZ_CN = datetime.timezone(datetime.timedelta(hours=8))

# Game-heavy 13-slot daily plan: 6 games + 3 web + 2 app + 1 design + 1 product = 13
AI_CATEGORIES = ("game", "web", "app", "design", "product")
AI_SLOT_CATEGORY_PLAN = (
    "game", "web", "game", "app", "game", "web", "game",
    "design", "game", "app", "web", "product", "game",
)
# Claude-leaning (~70% Claude, ~30% other cutting-edge models): 9 claude + 4 other = 13
AI_SLOT_FAMILY_PLAN = (
    "claude", "claude", "other", "claude", "claude", "other", "claude",
    "claude", "other", "claude", "claude", "other", "claude",
)

DESIGN_CATEGORIES = ("architecture", "render", "product3d", "industrial", "art")

CATEGORY_META = {
    "architecture": "建筑",
    "industrial": "工业设计",
    "art": "美术",
    "render": "3D 渲染",
    "spatial": "空间展陈",
    "product3d": "商品 3D 展板",
    "design": "设计",
    "game": "游戏",
    "web": "网页",
    "product": "产品",
    "app": "App",
}

# Ban generic brochure templates & low-aesthetic text/meme clips from Track A
GENERIC_AI_BAN_RE = re.compile(
    r"(?:^|\b)(?:hospital|clinic|dental|dentist|corporate\s+company|company\s+website|personal\s+blog|"
    r"campground|rv\s+park|plumbing|plumber|accounting|accountant|law\s+firm|attorney|insurance|"
    r"real\s+estate|logistics|manufacturing\s+company|resume|curriculum\s+vitae|coffee\s+shop|"
    r"bakery|barber|salon|cleaning\s+service|moving\s+company|pet\s+shop|veterinary|kindergarten|"
    r"school\s+website|tourism\s+guide|travel\s+agency|gym\s+website|fitness\s+club|church|charity|"
    r"auto\s+repair|roofing|landscaping|catering|wedding|daycare|tutoring|"
    r"says\s+goodbye\s+to\s+opus|birthday\s+film|egg\s+timer|painting\s+a\s+portrait)(?:\b|$)",
    re.I,
)

# Reject multi-project listicles/roundups/contests in Track B
LISTICLE_RE = re.compile(
    r"(?:^|\b)(?:open\s+call|call\s+for|competition|subscribe|podcast|roundup|weekly\s+roundup|"
    r"shortlist|winners|voting|challenge\s*#|contest|quiz|job\s+board|best\s+of|top\s+\d+|"
    r"five|six|seven|eight|nine|ten|eleven|twelve|\d+\s+(?:best|new|projects|buildings|houses|"
    r"designs|products|chairs|lamps|gadgets|novelty|ways|things|tips|trends))(?:\b|$)",
    re.I,
)

BAD_IMG_RE = re.compile(
    r"(?:avatar|logo|icon|gravatar|150x150|100x100|236x|emoji|pixel|doubleclick|"
    r"spinner|placeholder|badge|banner-ad|advert|sponsor|newsletter|author-|profile-)",
    re.I,
)

PLAN_HINT_RE = re.compile(
    r"(?:plan|section|elevation|diagram|axonometric|blueprint|drawing|floorplan|siteplan|chart|map|detail-drawing)",
    re.I,
)

CRAFT_NOISE_RE = re.compile(
    r"(?:crochet|knit|yarn|embroid|quilt|sewing|plush|cake|pastry|cookie|pasta|food\s+art|novelty|meme|dog\s+house)",
    re.I,
)

_FFMPEG_BIN = None


def get_ffmpeg_bin():
    global _FFMPEG_BIN
    if _FFMPEG_BIN:
        return _FFMPEG_BIN
    sys_ff = shutil.which("ffmpeg")
    if sys_ff:
        _FFMPEG_BIN = sys_ff
        return _FFMPEG_BIN
    try:
        import imageio_ffmpeg
        _FFMPEG_BIN = imageio_ffmpeg.get_ffmpeg_exe()
        return _FFMPEG_BIN
    except Exception:
        return ""


def now_iso():
    return datetime.datetime.now(TZ_CN).isoformat(timespec="seconds")


def today_compact():
    return datetime.datetime.now(TZ_CN).strftime("%Y%m%d")


def today_dash():
    return datetime.datetime.now(TZ_CN).strftime("%Y-%m-%d")


def fetch_bytes(url, timeout=22, retries=1, ua=UA_BROWSER, max_bytes=42 * 1024 * 1024):
    last_err = None
    for attempt in range(retries + 1):
        try:
            curl_bin = "curl.exe" if os.name == "nt" else "curl"
            cmd = [
                curl_bin, "-sL", "--connect-timeout", "8", "--max-time", str(timeout),
                "--max-filesize", str(max_bytes),
                "-H", f"User-Agent: {ua}",
            ]
            if os.name == "nt":
                cmd.append("--ssl-no-revoke")
            cmd.append(url)
            r = subprocess.run(cmd, capture_output=True, timeout=timeout + 5)
            if r.returncode == 0 and r.stdout:
                return r.stdout
            last_err = f"curl rc={r.returncode}"
            if r.returncode == 63:
                break
        except Exception as e:
            last_err = e
        if attempt < retries:
            time.sleep(0.35)
    raise RuntimeError(f"Failed to fetch {url[:85]}: {last_err}")


def fetch_text(url, timeout=16, ua=UA_BROWSER):
    try:
        return fetch_bytes(url, timeout=timeout, retries=1, ua=ua).decode("utf-8", "ignore")
    except Exception as e:
        print(f"[WARN] fetch failed: {url[:75]} -> {e}", file=sys.stderr, flush=True)
        return ""


def fetch_json(url, timeout=16, ua=UA_BOT):
    txt = fetch_text(url, timeout=timeout, ua=ua)
    if not txt.strip():
        return {}
    try:
        return json.loads(txt)
    except Exception as e:
        print(f"[WARN] json parse failed: {url[:75]} -> {e}", file=sys.stderr, flush=True)
        return {}


def load_feed():
    if FEED_PATH.exists():
        try:
            data = json.loads(FEED_PATH.read_text(encoding="utf-8"))
            data.setdefault("schemaVersion", 3)
            return data
        except Exception:
            pass
    return {
        "schemaVersion": 3,
        "schedule": "GitHub Actions Daily 07:17 CST (+ 07:53 / 08:13 backup)",
        "dailyQuota": 15,
        "aiQuota": 13,
        "designQuota": 2,
        "imagesPerWork": 6,
        "maxImagesPerWork": 6,
        "lastUpdatedAt": None,
        "lastRunSummary": "每日更新 15 部（顶尖前沿 AI 13 部：偏 Claude 与游戏并兼顾网页/App + 建筑/工业/美术/渲染/3D 精选 2 部，每部 1 动图 + 5 作品图）",
        "categories": list(CATEGORY_META.keys()),
        "items": [],
    }


def save_feed(feed):
    tmp = FEED_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(feed, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(FEED_PATH)


def canonical_url_keys(url):
    u = (url or "").split("?")[0].rstrip("/").lower()
    keys = [u] if u else []
    if "sketchfab.com/" in u:
        m = re.search(r"([0-9a-f]{32})$", u)
        if m:
            keys.append(f"sketchfab:{m.group(1)}")
    if "blenderartists.org/t/" in u:
        m = re.search(r"/t/(?:[^/]+/)?(\d+)", u)
        if m:
            keys.append(f"ba:{m.group(1)}")
    if "vibefather.ai/templates/" in u:
        slug = u.rsplit("/templates/", 1)[-1].strip("/")
        if slug:
            keys.append(f"vf:{slug}")
    if "skillry.dev/ai-videos/fable5-2/" in u:
        slug = u.rsplit("/fable5-2/", 1)[-1].strip("/")
        if slug:
            keys.append(f"f52:{slug}")
    return keys


def existing_urls_and_titles():
    seen_urls, seen_titles = set(), set()
    feed = load_feed()
    for it in feed.get("items", []):
        for k in canonical_url_keys(it.get("sourceUrl")):
            seen_urls.add(k)
        if it.get("canonicalId"):
            seen_urls.add(it["canonicalId"].lower())
        if it.get("title"):
            seen_titles.add(it["title"].strip().lower())
    if SEED_DATA_JS.exists():
        txt = SEED_DATA_JS.read_text(encoding="utf-8", errors="ignore")
        for u in re.findall(r'sourceUrl:\s*"([^"]+)"', txt):
            for k in canonical_url_keys(u):
                seen_urls.add(k)
    return seen_urls, seen_titles


def decode_json_escapes(s):
    return html.unescape(re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), s or ""))


def clean_plain_text(raw, limit=220):
    txt = html.unescape(re.sub(r"<[^>]+>", " ", raw or ""))
    txt = txt.replace("\xa0", " ")
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt[:limit]


def clean_model_display(raw):
    txt = clean_plain_text(raw, 120)
    txt = re.sub(r"\s*[·|]\s*(Live demo|Prompt|DESIGN\.md).*$", "", txt, flags=re.I)
    txt = txt.strip(" ·,|")
    if len(txt) > 42:
        parts = [p.strip() for p in re.split(r"[,·/|]", txt) if p.strip()]
        txt = " / ".join(parts[:2])[:42]
    return txt


def guess_ai_category(text, section_hint=""):
    t = f"{text} {section_hint}".lower()
    if any(k in t for k in (
        "game", "kart", "shooter", "fps", "rpg", "brawler", "minecraft", "voxel",
        "party", "dungeon", "simulator", "arcade", "puzzle", "ski", "flight",
        "racing", "chess", "playable", "platformer", "battle", "horror", "roblox",
        "tetris", "snake", "breakout", "sandbox", "quest", "pet ", "delivery",
        "tower defense", "roguelike", "pinball", "pong", "drift", "racer", "pilot",
        "boss fight", "parkour", "shooter", "maze", "pac-man", "mario", "zelda",
        "pokemon", "gta", "doom", "quake", "flappy", "runner", "survivor", "arena",
        "toy", "physics toy", "wooden fish", "game of life"
    )):
        return "game"
    if any(k in t for k in (
        "ios", "android", "macos", "desktop", "mobile app", "electron", "tauri",
        "cli", "editor", "studio", "workspace", "dashboard", "tracker", "calendar",
        "notes", "player", "synthesizer", "synth", "slider", "calculator", "terminal",
        "ide", "os ", "app ", "chat app", "kanban", "messenger", "mail ", "music theory",
        "command center", "agent system", "daw", "piano", "drum machine", "whiteboard",
        "canvas tool", "tool", "utility", "converter", "browser"
    )):
        return "app"
    if any(k in t for k in (
        "website", "landing", "homepage", "portfolio", "gallery", "museum", "site",
        "aquarium", "cathedral", "colosseum", "floor plan", "configurator", "showcase",
        "store", "boutique", "studio page", "festival", "event page", "magazine",
        "editorial", "architecture", "exhibition", "directory", "community", "forum"
    )):
        return "web"
    if any(k in t for k in (
        "saas", "startup", "launch", "platform", "crm", "analytics", "billing",
        "assistant", "agent", "marketplace", "hardware", "watch", "headphones",
        "device", "commerce", "pricing", "product", "brand film", "commercial", "crowdfunding"
    )):
        return "product"
    if "game" in section_hint.lower():
        return "game"
    if "launch" in section_hint.lower():
        return "product"
    return "design"


def infer_model_info(model_name, model_family, blob):
    explicit_name = clean_model_display(model_name)
    explicit_family = (model_family or "").strip().lower()
    if not explicit_name:
        patterns = [
            (r"claude\s*fable\s*5\.2|fable\s*5\.2", "Claude Fable 5.2"),
            (r"claude\s*opus\s*[0-9.]+", None),
            (r"claude\s*sonnet\s*[0-9.]+", None),
            (r"claude\s*code", "Claude Code"),
            (r"gemini\s*[0-9.]+\s*[a-z]*", None),
            (r"gpt-[0-9.]+\s*[a-z]*", None),
            (r"kimi\s*k[0-9.]+\s*[a-z]*", None),
            (r"deepseek\s*v[0-9.]+\s*[a-z]*", None),
            (r"glm-[0-9.]+", None),
            (r"lovable", "Lovable"),
        ]
        for pat, fixed in patterns:
            m = re.search(pat, blob, flags=re.I)
            if m:
                explicit_name = fixed or m.group(0).strip()
                break
        if not explicit_name:
            explicit_name = "Claude Fable 5.2" if explicit_family == "claude" else "Multi-Model AI"
    if explicit_family not in ("claude", "other"):
        explicit_family = "claude" if re.search(r"claude|fable|opus|sonnet", explicit_name + " " + blob, flags=re.I) else "other"
    return explicit_family, explicit_name


def compute_ai_routed_views(cat, model_family):
    views = ["daily"]
    if cat in ("web", "design"):
        views.append("aiweb")
    elif cat == "game":
        views.append("games")
    elif cat in ("product", "app"):
        views.append("products")
    views.append("fable" if model_family == "claude" else "othermodel")
    return views


# ==================== IMAGE QUALITY, VIDEO DECODING & 6-IMAGE BUILDERS ====================
def dhash_64(im):
    gray = im.convert("L").resize((9, 8), Image.Resampling.BILINEAR)
    px = list(gray.tobytes())
    bits = 0
    for row in range(8):
        off = row * 9
        for col in range(8):
            bits = (bits << 1) | (1 if px[off + col] > px[off + col + 1] else 0)
    return bits


def hamming(a, b):
    return (a ^ b).bit_count()


def visual_richness_score(im):
    thumb = im.convert("RGB").resize((240, 150), Image.Resampling.BILINEAR)
    gray = thumb.convert("L")
    contrast = ImageStat.Stat(gray).stddev[0]
    edges = gray.filter(ImageFilter.FIND_EDGES)
    sharpness = ImageStat.Stat(edges).mean[0]
    hsv = thumb.convert("HSV")
    sat = ImageStat.Stat(hsv).mean[1]
    return contrast * 0.8 + sharpness * 1.4 + min(sat, 120) * 0.25


def resize_ref_jpg(im, max_w=1200, min_w=720):
    fr = im.convert("RGB")
    w, ht = fr.size
    if w > max_w:
        fr = fr.resize((max_w, max(1, int(round(ht * max_w / w)))), Image.Resampling.LANCZOS)
    elif w < 560:
        sc = min(2.0, min_w / max(w, 1))
        fr = fr.resize((int(w * sc), max(1, int(ht * sc))), Image.Resampling.LANCZOS)
    return fr


def encode_animated_webp(frames, durations, out_path, max_kb=620):
    """Save crisp animated WebP (up to 800px wide, 16-22 smooth frames, <= 620 KB)."""
    attempts = [
        (800, 22, 74),
        (720, 18, 68),
        (640, 16, 62),
        (560, 14, 56),
    ]
    for target_w, max_frames, qual in attempts:
        n = len(frames)
        if n > max_frames:
            idxs = [int(round(i * (n - 1) / (max_frames - 1))) for i in range(max_frames)]
            stride = n / max_frames
            sel_frames = [frames[i] for i in idxs]
            sel_durs = [max(75, min(240, int(durations[i] * stride))) for i in idxs]
        else:
            sel_frames = list(frames)
            sel_durs = [max(75, min(240, int(d))) for d in durations]

        scaled = []
        for fr in sel_frames:
            rgb = fr.convert("RGB")
            w, h = rgb.size
            if w > target_w:
                rgb = rgb.resize((target_w, max(1, int(round(h * target_w / w)))), Image.Resampling.LANCZOS)
            scaled.append(rgb)

        buf = io.BytesIO()
        scaled[0].save(
            buf,
            format="WEBP",
            save_all=True,
            append_images=scaled[1:],
            duration=sel_durs,
            loop=0,
            quality=qual,
            method=2,
        )
        data = buf.getvalue()
        if len(data) <= max_kb * 1024 or target_w == attempts[-1][0]:
            out_path.write_bytes(data)
            return len(scaled), len(data)
    return 0, 0


def pick_5_best_diverse_frames(frames):
    n = len(frames)
    if n < 5:
        raise ValueError(f"Only {n} frames available")

    scores = [visual_richness_score(f) for f in frames]
    hashes = [dhash_64(f) for f in frames]

    picked = []
    for seg in range(5):
        lo = int(n * (seg / 5.0))
        hi = max(lo + 1, int(n * ((seg + 1) / 5.0)))
        best_i = max(range(lo, min(hi, n)), key=lambda idx: scores[idx])
        picked.append(best_i)

    avg_richness = sum(scores[i] for i in picked) / 5.0
    if avg_richness < 20.0:
        raise ValueError(f"Frames failed visual richness gate (score={avg_richness:.1f} < 20.0)")

    pair_dists = [hamming(hashes[picked[a]], hashes[picked[b]]) for a in range(5) for b in range(a + 1, 5)]
    mean_dist = sum(pair_dists) / max(len(pair_dists), 1)
    if mean_dist < 3.0:
        raise ValueError(f"Frames too static/repetitive (mean dhash distance={mean_dist:.1f} < 3.0)")

    return [frames[i] for i in picked], avg_richness


def decode_mp4_frames(mp4_bytes, num_frames=22, max_w=1200):
    ffmpeg = get_ffmpeg_bin()
    if not ffmpeg:
        raise RuntimeError("ffmpeg binary unavailable")
    with tempfile.TemporaryDirectory(prefix="dd_mp4_") as td:
        in_mp4 = Path(td) / "in.mp4"
        in_mp4.write_bytes(mp4_bytes)

        probe = subprocess.run([ffmpeg, "-i", str(in_mp4)], capture_output=True, text=True, timeout=15)
        err_txt = probe.stderr or ""
        m_dur = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", err_txt)
        m_res = re.search(r"Stream.*Video:.*?,\s*(\d{3,4})x(\d{3,4})", err_txt)
        if not m_res:
            raise ValueError("Could not probe MP4 resolution")
        nat_w, nat_h = int(m_res.group(1)), int(m_res.group(2))
        if nat_w < 540 or nat_h < 300:
            raise ValueError(f"MP4 resolution too low: {nat_w}x{nat_h}")

        dur_s = 8.0
        if m_dur:
            dur_s = int(m_dur.group(1)) * 3600 + int(m_dur.group(2)) * 60 + float(m_dur.group(3))
        if dur_s < 1.2:
            raise ValueError(f"MP4 too short ({dur_s:.2f}s)")

        fps = num_frames / max(dur_s, 1.5)
        out_pat = str(Path(td) / "f_%03d.png")
        vf = f"fps={fps:.4f},scale='min({max_w},iw)':-2:flags=lanczos"
        res = subprocess.run(
            [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(in_mp4), "-vf", vf, "-frames:v", str(num_frames + 2), out_pat],
            capture_output=True, text=True, timeout=45,
        )
        if res.returncode != 0:
            raise RuntimeError(f"ffmpeg decode failed: {res.stderr[:140]}")

        frame_files = sorted(Path(td).glob("f_*.png"))
        if len(frame_files) < 6:
            raise ValueError(f"ffmpeg extracted too few frames ({len(frame_files)})")

        frames = []
        for fp in frame_files[:num_frames]:
            with Image.open(fp) as im:
                frames.append(im.convert("RGB").copy())
        per_dur_ms = max(90, min(210, int((min(dur_s, 12.0) * 1000) / max(len(frames), 1))))
        return frames, [per_dur_ms] * len(frames), (nat_w, nat_h)


def resolve_skillry_hd_mp4(page_url):
    """Fetch full 1080p MP4 (w1920.mp4 / video.*.mp4) from skillry.dev Fable 5.2 showcase page."""
    if "skillry.dev/ai-videos/fable5-2/" not in (page_url or ""):
        return ""
    page = fetch_text(page_url, timeout=14)
    if not page:
        return ""
    mp4s = sorted(set(re.findall(r'https://media\.skillry\.dev/fable-5-2/[^\s"\'<>\\]+?\.mp4', page)))
    if not mp4s:
        return ""
    # Prefer standard HD video.<hash>.mp4 (~3-10MB, 720p-1080p) or w1920.mp4
    non_1920 = [u for u in mp4s if ".w1920." not in u]
    return non_1920[0] if non_1920 else mp4s[0]


def save_ai_6_refs(prefix, cand, max_webp_kb=620):
    """Strict 6-image builder for Track A (Real AI Works): 1 smooth animated .webp + 5 crisp same-work .jpgs."""
    title = cand.get("title", "精选 AI 作品")
    source = cand.get("source", "AI Showcase")
    mp4_url = (cand.get("mp4Url") or "").strip()
    webp_url = (cand.get("animatedWebp") or "").strip()

    # For Claude Fable 5.2 (skillry.dev), upgrade from tiny 416x234 README webp to real 1080p HD MP4!
    if not mp4_url and cand.get("source") == "Fable5.2-Showcase" and get_ffmpeg_bin():
        mp4_url = resolve_skillry_hd_mp4(cand.get("url"))

    frames, durations, nat_size = None, None, (0, 0)
    raw_webp = None

    if mp4_url and get_ffmpeg_bin():
        try:
            mp4_bytes = fetch_bytes(mp4_url, timeout=36, retries=1, max_bytes=42 * 1024 * 1024)
            frames, durations, nat_size = decode_mp4_frames(mp4_bytes, num_frames=22, max_w=1200)
        except Exception as e:
            print(f"    [INFO] MP4 upgrade fallback for {title[:32]}: {e}", file=sys.stderr, flush=True)

    if frames is None and webp_url:
        raw_webp = fetch_bytes(webp_url, timeout=22, retries=1)
        with Image.open(io.BytesIO(raw_webp)) as im:
            n_fr = getattr(im, "n_frames", 1)
            if n_fr < 5:
                raise ValueError(f"Animated WebP has too few frames ({n_fr})")
            frames, durations = [], []
            for fi in range(n_fr):
                im.seek(fi)
                frames.append(im.convert("RGB").copy())
                durations.append(int(im.info.get("duration", 95) or 95))
            nat_size = frames[0].size

    if frames is None:
        raise ValueError("No valid HD MP4 or animated WebP available")

    ref_frames, richness = pick_5_best_diverse_frames(frames)

    # Slot 1: Animated WebP
    webp_dest = REFS_DIR / f"{prefix}-1.webp"
    if raw_webp is not None and len(raw_webp) <= max_webp_kb * 1024 and len(frames) >= 5:
        webp_dest.write_bytes(raw_webp)
    else:
        encode_animated_webp(frames, durations, webp_dest, max_kb=max_webp_kb)

    with Image.open(webp_dest) as chk:
        if getattr(chk, "n_frames", 1) < 5:
            raise ValueError("Encoded animated WebP lost frames")

    built = [
        {
            "title": f"{title} · 动态实机录屏",
            "tag": "动态录屏",
            "src": f"./assets/refs/{webp_dest.name}",
            "caption": f"同作品实机动态演示（原生 {nat_size[0]}×{nat_size[1]} · {source}），直观呈现真实交互玩法与视觉动效。",
        }
    ]
    ref_meta = [
        ("首屏与主视觉", "作品图 1", "首屏完整构图、视觉焦点、色彩氛围与核心信息层级。"),
        ("核心场景与版式", "作品图 2", "主场景/内容区布局节奏、空间层次与 UI 信息架构。"),
        ("实机交互与玩法", "作品图 3", "核心交互状态切换、控件细节与实时反馈画面。"),
        ("光影动效与高潮", "作品图 4", "动态过渡帧、3D/光影质感或高潮实机表现。"),
        ("完整闭环与细节", "作品图 5", "完整功能/关卡闭环与细节打磨完成度参考。"),
    ]
    for slot_offset, (fr, (sub_t, tag, cap)) in enumerate(zip(ref_frames, ref_meta), start=2):
        jpg_dest = REFS_DIR / f"{prefix}-{slot_offset}.jpg"
        resize_ref_jpg(fr, max_w=1200).save(jpg_dest, quality=86, subsampling=0, optimize=True)
        built.append({
            "title": f"{title} · {sub_t}",
            "tag": tag,
            "src": f"./assets/refs/{jpg_dest.name}",
            "caption": cap,
        })

    return built, nat_size, richness


def make_hd_showcase_webp(pil_images, out_path, w=800, h=500, max_kb=650):
    base_slides = [
        ImageOps.fit(im.convert("RGB"), (w, h), method=Image.Resampling.LANCZOS, centering=(0.5, 0.5))
        for im in pil_images[:5]
    ]

    def zoom_frame(img, scale):
        if scale <= 1.001:
            return img
        nw, nh = int(round(w * scale)), int(round(h * scale))
        big = img.resize((nw, nh), Image.Resampling.LANCZOS)
        left = (nw - w) // 2
        top = (nh - h) // 2
        return big.crop((left, top, left + w, top + h))

    frames, durations = [], []
    n = len(base_slides)
    for i in range(n):
        cur = base_slides[i]
        nxt = base_slides[(i + 1) % n]
        frames.append(zoom_frame(cur, 1.00)); durations.append(230)
        frames.append(zoom_frame(cur, 1.03)); durations.append(230)
        frames.append(zoom_frame(cur, 1.06)); durations.append(200)
        end_cur = zoom_frame(cur, 1.06)
        frames.append(Image.blend(end_cur, nxt, 0.35)); durations.append(110)
        frames.append(Image.blend(end_cur, nxt, 0.72)); durations.append(110)

    for qual, tw in ((76, w), (68, 720), (60, 640)):
        scaled = frames if tw == w else [
            fr.resize((tw, int(round(h * tw / w))), Image.Resampling.LANCZOS) for fr in frames
        ]
        buf = io.BytesIO()
        scaled[0].save(
            buf,
            format="WEBP",
            save_all=True,
            append_images=scaled[1:],
            duration=durations,
            loop=0,
            quality=qual,
            method=2,
        )
        data = buf.getvalue()
        if len(data) <= max_kb * 1024 or tw == 640:
            out_path.write_bytes(data)
            return len(scaled), len(data)
    return 0, 0


def save_design_6_refs(prefix, cand, max_webp_kb=650):
    """Strict 6-image builder for Track B (High-Quality Design/3D): 1 HD animated .webp + 5 HD same-work .jpgs."""
    title = cand.get("title", "精选设计作品")
    source = cand.get("source", "Design Editorial")
    gallery = cand.get("galleryImgs") or []
    if len(gallery) < 5:
        raise ValueError(f"Only {len(gallery)} gallery images available (need >= 5)")

    picked_imgs = []
    seen_hashes = []
    native_anim_raw = None

    anim_candidates = [u for u in gallery if u.split("?")[0].lower().endswith((".gif", ".webp"))] if cand.get("preferNativeAnim") else []
    for aurl in anim_candidates[:2]:
        try:
            araw = fetch_bytes(aurl, timeout=16, retries=0)
            with Image.open(io.BytesIO(araw)) as aim:
                if getattr(aim, "n_frames", 1) >= 6 and aim.size[0] >= 640:
                    native_anim_raw = araw
                    break
        except Exception:
            continue

    fallback_imgs = []
    for img_url in gallery:
        if len(picked_imgs) >= 5:
            break
        try:
            raw = fetch_bytes(img_url, timeout=18, retries=0, max_bytes=12 * 1024 * 1024)
            with Image.open(io.BytesIO(raw)) as im:
                rgb = im.convert("RGB").copy()
        except Exception:
            continue

        w, h = rgb.size
        ratio = w / max(h, 1)
        if w < 800 or h < 450:
            continue
        if visual_richness_score(rgb) < 24.0:
            continue
        dh = dhash_64(rgb)
        if any(hamming(dh, prev) < 7 for prev in seen_hashes):
            continue

        if 1.00 <= ratio <= 2.35:
            seen_hashes.append(dh)
            picked_imgs.append(rgb)
        elif 0.75 <= ratio < 1.00 and len(fallback_imgs) < 3:
            fallback_imgs.append((dh, rgb))

    for dh, rgb in fallback_imgs:
        if len(picked_imgs) >= 5:
            break
        if any(hamming(dh, prev) < 7 for prev in seen_hashes):
            continue
        seen_hashes.append(dh)
        picked_imgs.append(rgb)

    if len(picked_imgs) < 5:
        raise ValueError(f"Only {len(picked_imgs)} distinct HD images downloaded (need 5)")

    webp_dest = REFS_DIR / f"{prefix}-1.webp"
    if native_anim_raw is not None:
        with Image.open(io.BytesIO(native_anim_raw)) as anim_im:
            a_frames, a_durs = [], []
            for fi in range(getattr(anim_im, "n_frames", 1)):
                anim_im.seek(fi)
                a_frames.append(anim_im.convert("RGB").copy())
                a_durs.append(int(anim_im.info.get("duration", 95) or 95))
        encode_animated_webp(a_frames, a_durs, webp_dest, max_kb=max_webp_kb)
        anim_tag = "动态转盘"
        anim_cap = f"{source} 同作品原生多帧动态展示，立体呈现三维造型与光影质感。"
    else:
        make_hd_showcase_webp(picked_imgs, webp_dest, w=800, h=500, max_kb=max_webp_kb)
        anim_tag = "动态展映"
        anim_cap = f"由同一作品 5 张 {source} 高清作品图合成的 800×500 平滑推镜动态展映。"

    with Image.open(webp_dest) as chk:
        if getattr(chk, "n_frames", 1) < 6:
            raise ValueError("Design animated WebP verification failed")

    built = [
        {
            "title": f"{title} · 动态全览展映",
            "tag": anim_tag,
            "src": f"./assets/refs/{webp_dest.name}",
            "caption": anim_cap,
        }
    ]
    ref_labels = [
        ("主视觉英雄视角", "作品图 1", f"{source} 精选主视觉，呈现作品整体体量、比例与光影氛围。"),
        ("核心形态与立面视角", "作品图 2", "同一作品不同角度切换，展现关键造型曲线与空间构成。"),
        ("材质纹理与工艺细部", "作品图 3", "高清近景聚焦材质肌理、表面光影反射与结构接缝细节。"),
        ("空间纵深与环境关系", "作品图 4", "呈现主体与环境光影、空间尺度或内部结构的完整对话。"),
        ("多维视角与创作拆解", "作品图 5", "补充高光视角或制作拆解，构成完整 6 图研究闭环。"),
    ]
    for slot_offset, (pil_im, (sub_t, tag, cap)) in enumerate(zip(picked_imgs, ref_labels), start=2):
        jpg_dest = REFS_DIR / f"{prefix}-{slot_offset}.jpg"
        resize_ref_jpg(pil_im, max_w=1200).save(jpg_dest, quality=88, subsampling=0, optimize=True)
        built.append({
            "title": f"{title} · {sub_t}",
            "tag": tag,
            "src": f"./assets/refs/{jpg_dest.name}",
            "caption": cap,
        })

    return built


# ==================== TRACK A: 13 CUTTING-EDGE AI WORKS (CLAUDE-LEANING, GAME-HEAVY + WEB/APP) ====================
def parse_vibefather_live_pages(max_pages=4):
    """Parse vibefather.ai/templates pages 1..4 for real AI-built games, apps, 3D & standout websites (1440x900 MP4)."""
    results = []
    seen_slugs = set()
    for page_num in range(1, max_pages + 1):
        url = "https://vibefather.ai/templates" if page_num == 1 else f"https://vibefather.ai/templates?page={page_num}"
        raw = fetch_text(url, timeout=16)
        if not raw:
            continue
        unesc = raw.replace('\\"', '"').replace('\\\\', '\\')
        for m in re.finditer(r'"slug":"([a-z0-9-]{4,80})","name":"([^"]+)","title":"([^"]+)","tagline":"([^"]*)"', unesc):
            slug = m.group(1)
            if slug in seen_slugs:
                continue
            chunk = unesc[max(0, m.start() - 600):min(len(unesc), m.end() + 1400)]
            m_mp4 = re.search(r'"mp4":"(https://media\.vibefather\.ai/t/' + re.escape(slug) + r'/[^"]+?\.mp4)"', chunk)
            m_webp = re.search(r'"(https://media\.vibefather\.ai/t/' + re.escape(slug) + r'/[^"]+?shot_desktop[^"]+?\.webp)"', chunk)
            if not (m_mp4 or m_webp):
                continue
            title = decode_json_escapes(m.group(3).strip())
            tagline = decode_json_escapes(m.group(4).strip())
            m_stack = re.search(r'"stack":"([^"]+)"', chunk)
            stack = m_stack.group(1) if m_stack else ""
            blob = f"{title} {slug} {tagline} {stack}"
            if GENERIC_AI_BAN_RE.search(blob):
                continue
            seen_slugs.add(slug)
            m_mod = re.search(r'"model[^"]*":"([^"]+)"', chunk, re.I)
            model_raw = m_mod.group(1) if m_mod else ""
            fam, mname = infer_model_info(model_raw, "", blob)
            if mname == "Multi-Model AI":
                mname = "Gemini / GPT / Claude"
            cat = guess_ai_category(blob)
            results.append({
                "track": "ai",
                "source": "VibeFather",
                "canonicalId": f"vf:{slug}",
                "title": title,
                "url": f"https://vibefather.ai/templates/{slug}",
                "mp4Url": m_mp4.group(1) if m_mp4 else "",
                "animatedWebp": m_webp.group(1) if m_webp else "",
                "modelFamily": fam,
                "modelName": mname,
                "category": cat,
                "priorityRank": 0 if cat == "game" else (1 if m_mp4 else 2),
                "description": tagline or f"VibeFather 精选 AI 实机作品：{title}（{stack}）。",
            })
    return results


def discover_ai_candidates(seen_urls, seen_titles):
    candidates = []
    added = set()

    def push(c):
        ukeys = canonical_url_keys(c.get("url"))
        if c.get("canonicalId"):
            ukeys.append(c["canonicalId"].lower())
        t = (c.get("title") or "").strip().lower()
        if not ukeys or not (c.get("mp4Url") or c.get("animatedWebp")):
            return
        if any(k in seen_urls or k in added for k in ukeys) or t in seen_titles:
            return
        if GENERIC_AI_BAN_RE.search(f"{c.get('title','')} {c.get('description','')}"):
            return
        for k in ukeys:
            added.add(k)
        candidates.append(c)

    # 1. Awesome Fable 5.2 Showcase (Claude Fable 5.2 — games, 3D scenes, interactive apps, motion; upgrades to 1080p MP4!)
    f52_md = fetch_text("https://raw.githubusercontent.com/yihui-dev/awesome-fable5-2-videos/main/README.md")
    f52_count = 0
    if f52_md:
        cur_sec = "design"
        for line in f52_md.splitlines():
            if line.startswith("## "):
                cur_sec = line[3:].strip()
            if "<td" not in line:
                continue
            for card in re.findall(r"<td[^>]*>.*?</td>", line):
                m_u = re.search(r'href="(https://skillry\.dev/ai-videos/fable5-2/([^"?]+))', card)
                m_img = re.search(r'src="(https://media\.skillry\.dev/fable-5-2/[^"]+\.webp)"', card)
                m_b = re.search(r"<b>([^<]+)</b>", card)
                m_author = re.search(r"(@[A-Za-z0-9_]+)", card)
                if not (m_u and m_img and m_b):
                    continue
                title = html.unescape(m_b.group(1).strip())
                slug = m_u.group(2).rstrip("/")
                author = m_author.group(1) if m_author else ""
                cat = guess_ai_category(title, cur_sec)
                is_highlight = "highlight" in cur_sec.lower() or "game" in cur_sec.lower() or "3d" in cur_sec.lower()
                push({
                    "track": "ai",
                    "source": "Fable5.2-Showcase",
                    "canonicalId": f"f52:{slug}",
                    "title": title,
                    "url": m_u.group(1).rstrip("/"),
                    "animatedWebp": m_img.group(1),
                    "modelFamily": "claude",
                    "modelName": "Claude Fable 5.2",
                    "category": cat if cat in AI_CATEGORIES else "design",
                    "priorityRank": 0 if is_highlight else 1,
                    "description": f"Claude Fable 5.2 前沿高赞实机作品（{author} · {cur_sec}）。".strip(),
                })
                f52_count += 1
    print(f"    [scan] Fable5.2-Showcase (Claude) -> {f52_count} cards", flush=True)

    # 2. VibeFather Live Catalog (pages 1-4, 1440x900 MP4 — AI games, apps, 3D & standout websites across models)
    vf_live = parse_vibefather_live_pages(max_pages=4)
    for c in vf_live:
        push(c)
    print(f"    [scan] vibefather.ai/templates -> {len(vf_live)} cards", flush=True)

    # 3. VibeFather GitHub README (extra curated entries with explicit multi-model tags like Gemini / DeepSeek / GPT / Claude)
    vf_md = fetch_text("https://raw.githubusercontent.com/liyupi/awesome-vibe-coding-websites/main/README.md")
    vf_gh_count = 0
    if vf_md:
        for card in re.findall(r"<td[^>]*>.*?</td>", vf_md, flags=re.S):
            m_t = re.search(r"<b>(?:<a[^>]*>)?([^<]+)", card)
            m_u = re.search(r'href="(https://vibefather\.ai/templates/([^"?]+))', card)
            m_img = re.search(r'src="(https://media\.vibefather\.ai/[^"]+\.webp)"', card)
            subs = [clean_plain_text(s, 180) for s in re.findall(r"<sub>(.*?)</sub>", card)]
            if not (m_t and m_u and m_img):
                continue
            url = m_u.group(1).rstrip("/")
            slug = m_u.group(2).rstrip("/")
            title = html.unescape(m_t.group(1).strip())
            desc = subs[0] if subs else ""
            models = clean_model_display(subs[1]) if len(subs) > 1 else ""
            fam, mname = infer_model_info(models, "", f"{title} {desc} {models}")
            cat = guess_ai_category(f"{title} {desc}")
            push({
                "track": "ai",
                "source": "VibeFather",
                "canonicalId": f"vf:{slug}",
                "title": title,
                "url": url,
                "animatedWebp": m_img.group(1),
                "modelFamily": fam,
                "modelName": models or mname,
                "category": cat,
                "priorityRank": 1 if cat == "game" else 2,
                "description": desc,
            })
            vf_gh_count += 1
    print(f"    [scan] VibeFather README -> {vf_gh_count} cards", flush=True)

    return candidates


def select_balanced_ai(candidates, quota):
    """Game-heavy (~6/13 games, +web/app/design/product) & Claude-leaning (~70% Claude + ~30% other models)."""
    buckets = {
        (cat, fam): []
        for cat in AI_CATEGORIES
        for fam in ("claude", "other")
    }
    for c in sorted(candidates, key=lambda x: (x.get("priorityRank", 2), 0 if x.get("mp4Url") else 1)):
        cat = c.get("category", "design")
        if cat not in AI_CATEGORIES:
            cat = "design"
        fam = "claude" if c.get("modelFamily") == "claude" else "other"
        buckets[(cat, fam)].append(c)

    def pop_best(want_cat, want_fam):
        # 1. Exact category + exact model family
        if buckets[(want_cat, want_fam)]:
            return buckets[(want_cat, want_fam)].pop(0)
        # 2. Exact category + alternate model family
        alt_fam = "other" if want_fam == "claude" else "claude"
        if buckets[(want_cat, alt_fam)]:
            return buckets[(want_cat, alt_fam)].pop(0)
        # 3. Fallback category priority (game -> web -> app -> design -> product) with exact model family
        for fc in AI_CATEGORIES:
            if buckets[(fc, want_fam)]:
                return buckets[(fc, want_fam)].pop(0)
        # 4. Any remaining candidate
        for fc in AI_CATEGORIES:
            if buckets[(fc, alt_fam)]:
                return buckets[(fc, alt_fam)].pop(0)
        return None

    selected = []
    target_buf = max(quota * 2 + 6, 28)
    for i in range(target_buf):
        want_cat = AI_SLOT_CATEGORY_PLAN[i % len(AI_SLOT_CATEGORY_PLAN)]
        want_fam = AI_SLOT_FAMILY_PLAN[i % len(AI_SLOT_FAMILY_PLAN)]
        item = pop_best(want_cat, want_fam)
        if item is None:
            break
        selected.append(item)
    return selected


# ==================== TRACK B: 2 HIGH-QUALITY WORLD DESIGN & 3D WORKS / DAY ====================
def extract_rss_hd_images(xml_item):
    blob = html.unescape(" ".join(el.text or "" for el in xml_item.iter()))
    raw_urls = re.findall(r'https?://[^\s"\'<>]+?\.(?:jpg|jpeg|png|webp)(?:\?[^\s"\'<>]*)?', blob, re.I)
    dedup = []
    seen_stems = set()
    for u in raw_urls:
        u = u.rstrip(").,;")
        if BAD_IMG_RE.search(u):
            continue
        clean = u.split("?")[0]
        if PLAN_HINT_RE.search(clean):
            continue
        m_dim = re.search(r"-(\d+)x(\d+)\.[a-z]+$", clean, re.I)
        if m_dim and (int(m_dim.group(1)) < 800 or int(m_dim.group(2)) < 450):
            continue
        stem = re.sub(r"-\d+x\d+(?=\.[a-z]+$)", "", clean, flags=re.I).lower()
        if stem in seen_stems:
            continue
        seen_stems.add(stem)
        dedup.append(u)
    return dedup


def is_single_work_title(title):
    if not title or len(title.strip()) < 4:
        return False
    return not bool(LISTICLE_RE.search(title.strip()))


def classify_blender_topic(title, tags):
    tag_strs = [t.get("name", "") if isinstance(t, dict) else str(t) for t in (tags or [])]
    blob = f"{title} {' '.join(tag_strs)}".lower()
    if re.search(r"\b(?:archviz|architecture|house|villa|apartment|building|interior|museum|pavilion|cathedral)\b", blob):
        return "architecture", ""
    if re.search(
        r"\b(?:product|speaker|phone|iphone|watch|car|porsche|ferrari|vehicle|automotive|camera|leica|cnc|lathe|"
        r"machine|robot|headphone|chair|furniture|bottle|perfume|sneaker|industrial|packaging|gadget|keyboard|"
        r"amiga|computer|walkman|console|nintendo|synth|motorcycle|bike|aircraft)\b",
        blob,
    ):
        sub = (
            "phone" if re.search(r"\b(?:phone|iphone|headphone|speaker|gadget|amiga|computer|walkman|console)\b", blob) else
            "car" if re.search(r"\b(?:car|porsche|ferrari|vehicle|automotive|motorcycle|bike)\b", blob) else
            "cnc" if re.search(r"\b(?:cnc|lathe|machine)\b", blob) else
            "robot" if re.search(r"\b(?:robot|mech)\b", blob) else
            "watch"
        )
        return "product3d", sub
    return "render", ""


def discover_design_3d_candidates(seen_urls, seen_titles):
    buckets = {k: [] for k in DESIGN_CATEGORIES}
    added = set()

    def push(cat, c):
        ukeys = canonical_url_keys(c.get("url"))
        t = (c.get("title") or "").strip().lower()
        if not ukeys or len(c.get("galleryImgs") or []) < 5:
            return
        if any(k in seen_urls or k in added for k in ukeys) or t in seen_titles:
            return
        for k in ukeys:
            added.add(k)
        buckets[cat].append(c)

    # 1. BlenderArtists Hall of Fame (likes >= 150, >=1000px HD renders)
    ba_topics_all = {}
    for ep in (
        "https://blenderartists.org/tag/featured.json?order=likes&period=yearly",
        "https://blenderartists.org/tag/featured.json?order=likes&period=all",
    ):
        d = fetch_json(ep)
        for topic in d.get("topic_list", {}).get("topics", []):
            tid = topic.get("id")
            if tid and (topic.get("like_count") or 0) >= 150:
                ba_topics_all[tid] = topic

    ba_sorted = sorted(ba_topics_all.values(), key=lambda x: -(x.get("like_count") or 0))
    ba_fetched = 0
    for topic in ba_sorted:
        if ba_fetched >= 8:
            break
        title = (topic.get("title") or "").strip()
        tid = topic.get("id")
        if not is_single_work_title(title):
            continue
        url = f"https://blenderartists.org/t/{topic.get('slug', 'work')}/{tid}"
        if any(k in seen_urls for k in canonical_url_keys(url)) or title.lower() in seen_titles:
            continue
        ba_fetched += 1
        td = fetch_json(f"https://blenderartists.org/t/{tid}.json")
        posts = (td.get("post_stream") or {}).get("posts") or []
        if not posts:
            continue
        p0 = posts[0]
        cooked = p0.get("cooked") or ""
        found = re.findall(
            r'https://blenderartists\.org/uploads/default/(?:original|optimized)/[^"\'\s<>]+?\.(?:jpg|jpeg|png|webp|gif)',
            cooked,
            re.I,
        )
        by_hash = {}
        ordered_hashes = []
        for u in found:
            if BAD_IMG_RE.search(u):
                continue
            m_h = re.search(r"/([0-9a-f]{20,40})", u, re.I)
            hkey = m_h.group(1).lower() if m_h else u.rsplit("/", 1)[-1].lower()
            m_w = re.search(r"_(\d{3,4})x(\d{3,4})\.", u)
            opt_w = int(m_w.group(1)) if m_w else 0
            is_hd_opt = "/optimized/" in u and opt_w >= 1000
            is_orig = "/original/" in u
            if hkey not in by_hash:
                by_hash[hkey] = (u, is_hd_opt, is_orig, opt_w)
                ordered_hashes.append(hkey)
            else:
                _, cur_hd_opt, cur_orig, cur_w = by_hash[hkey]
                if is_hd_opt and (not cur_hd_opt or opt_w > cur_w):
                    by_hash[hkey] = (u, is_hd_opt, is_orig, opt_w)
                elif is_orig and not cur_hd_opt and not cur_orig:
                    by_hash[hkey] = (u, is_hd_opt, is_orig, opt_w)
        gallery = [by_hash[h][0] for h in ordered_hashes]
        if len(gallery) < 5:
            continue
        cat, sub_kind = classify_blender_topic(title, topic.get("tags") or [])
        author = p0.get("name") or p0.get("username") or "Blender Master"
        likes = topic.get("like_count") or 0
        views = topic.get("views") or 0
        desc = clean_plain_text(cooked, 190)
        push(cat, {
            "track": "design",
            "category": cat,
            "subKind": sub_kind,
            "source": "BlenderArtists Hall of Fame",
            "title": title,
            "url": url,
            "galleryImgs": gallery[:14],
            "preferNativeAnim": True,
            "author": author,
            "likes": likes,
            "views": views,
            "score": 220 + min(likes, 1200),
            "description": desc or f"BlenderArtists 殿堂级高赞 3D 作品（{author} · {likes} 赞 · {views} 浏览）。",
            "tags": [CATEGORY_META[cat], "Blender 殿堂", f"{likes} Likes"],
        })
        time.sleep(0.2)

    # 2. ArchDaily RSS -> large_jpg (1600px+ HD architectural photography)
    ad_xml = fetch_text("https://www.archdaily.com/rss")
    if ad_xml:
        try:
            root = ET.fromstring(ad_xml)
            ad_checked = 0
            for item in root.findall(".//item")[:10]:
                if ad_checked >= 3:
                    break
                title = clean_plain_text(item.findtext("title"), 110)
                link = (item.findtext("link") or "").strip()
                if not link or not is_single_work_title(title) or CRAFT_NOISE_RE.search(title):
                    continue
                if any(k in seen_urls for k in canonical_url_keys(link)) or title.lower() in seen_titles:
                    continue
                ad_checked += 1
                page = fetch_text(link, timeout=15)
                if not page:
                    continue
                raw_imgs = re.findall(
                    r"https://images\.adsttc\.com/media/images/([0-9a-f/]+)/(?:large_jpg|medium_jpg)/([^\"'\s?]+?\.(?:jpg|jpeg|webp))",
                    page,
                    re.I,
                )
                photos = []
                seen_id = set()
                for img_id, fname in raw_imgs:
                    if img_id in seen_id or PLAN_HINT_RE.search(fname):
                        continue
                    seen_id.add(img_id)
                    photos.append(f"https://images.adsttc.com/media/images/{img_id}/large_jpg/{fname}")
                if len(photos) < 5:
                    continue
                desc = clean_plain_text(item.findtext("description") or "", 190)
                push("architecture", {
                    "track": "design",
                    "category": "architecture",
                    "source": "ArchDaily HD",
                    "title": title,
                    "url": link,
                    "galleryImgs": photos[:14],
                    "author": "ArchDaily Featured",
                    "score": 195 + min(len(photos), 25),
                    "description": desc or f"ArchDaily 全球建筑超清实景画廊：{title}。",
                    "tags": ["建筑", "ArchDaily", "国际建筑"],
                })
        except Exception as e:
            print(f"[WARN] ArchDaily parse failed: {e}", file=sys.stderr, flush=True)

    # 3. Dezeen Architecture & Design / Colossal Fine Art / Designboom (HD editorial multi-photo galleries)
    editorial_feeds = [
        ("architecture", "Dezeen Architecture", "https://www.dezeen.com/architecture/feed/", 205),
        ("industrial", "Dezeen Design", "https://www.dezeen.com/design/feed/", 210),
        ("industrial", "Designboom Design", "https://www.designboom.com/design/feed/", 195),
        ("art", "Colossal Fine Art", "https://www.thisiscolossal.com/feed/", 205),
        ("art", "Designboom Art", "https://www.designboom.com/art/feed/", 195),
    ]
    for cat, source_name, feed_url, base_score in editorial_feeds:
        raw_xml = fetch_text(feed_url, timeout=15)
        if not raw_xml:
            continue
        try:
            root = ET.fromstring(raw_xml)
            for item in root.findall(".//item")[:12]:
                title = clean_plain_text(item.findtext("title"), 115)
                link = (item.findtext("link") or "").strip()
                desc = clean_plain_text(item.findtext("description") or "", 200)
                if not link or not is_single_work_title(title) or CRAFT_NOISE_RE.search(f"{title} {desc}"):
                    continue
                imgs = extract_rss_hd_images(item)
                if len(imgs) < 5:
                    continue
                push(cat, {
                    "track": "design",
                    "category": cat,
                    "source": source_name,
                    "title": title,
                    "url": link,
                    "galleryImgs": imgs[:14],
                    "author": source_name,
                    "score": base_score + min(len(imgs), 20),
                    "description": desc or f"{source_name} 精选单品超清画廊：{title}。",
                    "tags": [CATEGORY_META[cat], source_name.split()[0], "单品精品"],
                })
        except Exception as e:
            print(f"[WARN] {source_name} parse failed: {e}", file=sys.stderr, flush=True)

    return buckets


def select_balanced_design(buckets, quota):
    day_idx = datetime.datetime.now(TZ_CN).timetuple().tm_yday
    rotated_cats = [DESIGN_CATEGORIES[(day_idx + i) % len(DESIGN_CATEGORIES)] for i in range(len(DESIGN_CATEGORIES))]
    pools = {
        k: sorted(buckets.get(k, []), key=lambda c: -(c.get("score") or 0))
        for k in DESIGN_CATEGORIES
    }
    picked = []
    while len(picked) < max(quota * 4, 10):
        progressed = False
        for cat in rotated_cats:
            if len(picked) >= max(quota * 4, 10):
                break
            if pools[cat]:
                picked.append(pools[cat].pop(0))
                progressed = True
        if not progressed:
            break
    return picked


def cleanup_prefix(prefix):
    for fp in REFS_DIR.glob(f"{prefix}-*"):
        try:
            fp.unlink()
        except OSError:
            pass


def build_item(cand, key, item_id, date_str, now_ms, idx, refs):
    cat = cand["category"]
    cat_cn = CATEGORY_META.get(cat, "设计")
    source = cand.get("source", "Upstream")

    if cand.get("track") == "design":
        routed_views = ["daily", "product3d"] if cat == "product3d" else ["daily", "awards"]
        author = cand.get("author") or source
        likes = cand.get("likes")
        metrics = f"{likes} Likes / {cand.get('views', 0)} Views" if likes is not None else f"{source} Featured"
        item = {
            "id": item_id,
            "key": key,
            "type": "daily",
            "category": cat,
            "routedViews": routed_views,
            "discoveredDate": date_str,
            "title": cand["title"],
            "domain": f"每日精选 / {cat_cn} · {source}",
            "status": "backlog",
            "priority": 1,
            "starred": False,
            "labels": list(dict.fromkeys([cat_cn, *(cand.get("tags") or [])]))[:4],
            "essence": cand.get("description") or f"来自 {source} 的每日高质单品{cat_cn}作品（1 动图 + 5 作品图）。",
            "dna": [
                ["来源渠道", source],
                ["作者 / 机构", author],
                ["自动归属", f"{cat_cn}（自动同步至 {' / '.join(routed_views)}）"],
                ["精选指标", f"{metrics} · 同作品 1 动图 + 5 作品图"],
            ],
            "notes": [
                f"GitHub Actions 每日自动精选入库（来源：{source}），严格保证同一作品 1 张动态图 + 5 张高清作品图。",
                "点击底部「打开来源 ↗」可查看高清原站完整报道或 3D 创作拆解。",
            ],
            "notesLabel": "自动采集说明",
            "sourceUrl": cand["url"],
            "updatedAt": now_ms - idx * 1000,
            "refs": refs,
        }
        if cand.get("subKind"):
            item["subKind"] = cand["subKind"]
        return item

    # Track A: Real AI Work (Claude-leaning + Other Top Models, Game-heavy + Web/App)
    mf = cand.get("modelFamily", "other")
    mn = cand.get("modelName", "Multi-Model AI")
    routed_views = compute_ai_routed_views(cat, mf)
    item = {
        "id": item_id,
        "key": key,
        "type": "daily",
        "category": cat,
        "modelFamily": mf,
        "modelName": mn,
        "routedViews": routed_views,
        "discoveredDate": date_str,
        "title": cand["title"],
        "domain": f"每日精选 / {cat_cn} · {source}",
        "status": "backlog",
        "priority": 1 if cat == "game" else 2,
        "starred": False,
        "labels": list(dict.fromkeys([cat_cn, mn, source]))[:4],
        "essence": cand.get("description") or f"来自 {source} 的前沿 AI {cat_cn}作品，由 {mn} 驱动构建（1 动图 + 5 作品图）。",
        "dna": [
            ["来源渠道", source],
            ["模型家族", f"{mn}（{'Claude 系列' if mf == 'claude' else '其他顶尖模型'}）"],
            ["自动归属", f"{cat_cn} · {' / '.join(routed_views)}"],
            ["图集规范", "同作品 1 张动态录屏 + 5 张高清作品图"],
        ],
        "notes": [
            f"GitHub Actions 每日自动采集入库（来源：{source}），点击底部「打开来源 ↗」可体验原站实机。",
            "复刻时请重点拆解其核心玩法/交互机制、光影层次与响应反馈。",
        ],
        "notesLabel": "自动化采集备注",
        "sourceUrl": cand["url"],
        "updatedAt": now_ms - idx * 1000,
        "refs": refs,
    }
    if cand.get("canonicalId"):
        item["canonicalId"] = cand["canonicalId"]
    return item


def prune_old_daily_items(feed, max_items):
    items = feed.get("items", [])
    if max_items <= 0 or len(items) <= max_items:
        return
    kept = items[:max_items]
    dropped = items[max_items:]
    feed["items"] = kept
    still_used = {r["src"].lstrip("./") for it in kept for r in it.get("refs", []) if r.get("src")}
    removed = 0
    for it in dropped:
        for r in it.get("refs", []):
            src = (r.get("src") or "").lstrip("./")
            if src.startswith("assets/refs/daily-") and src not in still_used:
                fp = ROOT / src
                if fp.exists():
                    fp.unlink()
                    removed += 1
    if removed:
        print(f"[PRUNE] Trimmed {len(dropped)} old items and removed {removed} orphaned daily refs.")


def verify_six_pack(refs):
    """Hard invariant check: exactly 6 files on disk = 1 multi-frame animated .webp + 5 .jpgs."""
    if len(refs) != 6:
        return False
    first = refs[0].get("src", "")
    if not first.endswith(".webp"):
        return False
    p0 = ROOT / first.lstrip("./")
    if not p0.exists():
        return False
    try:
        with Image.open(p0) as im:
            if getattr(im, "n_frames", 1) < 5:
                return False
    except Exception:
        return False
    for r in refs[1:]:
        s = r.get("src", "")
        if not s.endswith(".jpg") or not (ROOT / s.lstrip("./")).exists():
            return False
    return True


def main():
    parser = argparse.ArgumentParser(description="Daily 15-item updater for 东东设计万物 (13 AI Claude/Game-leaning + 2 Design/3D, 1 anim + 5 work photos)")
    parser.add_argument("--ai-quota", type=int, default=int(os.environ.get("AI_QUOTA", "13")), help="Cutting-edge AI works per run (default: 13)")
    parser.add_argument("--design-quota", type=int, default=int(os.environ.get("DESIGN_QUOTA", "2")), help="High-quality World Design / 3D works per run (default: 2)")
    parser.add_argument("--max-items", type=int, default=int(os.environ.get("MAX_FEED_ITEMS", "180")), help="Rolling daily archive cap (default: 180)")
    parser.add_argument("--skip-if-today", action="store_true", help="Exit cleanly if items for today (Asia/Shanghai) were already ingested")
    parser.add_argument("--dry-run", action="store_true", help="Discover and print selected 15 works without modifying files")
    args = parser.parse_args()

    if args.skip_if_today and not args.dry_run:
        existing_feed = load_feed()
        today_str = today_dash()
        today_count = sum(1 for it in existing_feed.get("items", []) if it.get("discoveredDate") == today_str)
        if today_count > 0:
            print(f"[SKIP] Today ({today_str}) already has {today_count} ingested works; skipping duplicate scheduled run.", flush=True)
            return

    ai_quota = max(0, min(args.ai_quota, 25))
    design_quota = max(0, min(args.design_quota, 10))
    total_target = ai_quota + design_quota

    seen_urls, seen_titles = existing_urls_and_titles()

    print(f"[1/3] Discovering Track A (Real AI Claude/Game-leaning target={ai_quota}) & Track B (Design/3D target={design_quota})...", flush=True)
    ai_raw = discover_ai_candidates(seen_urls, seen_titles) if ai_quota > 0 else []
    design_buckets = discover_design_3d_candidates(seen_urls, seen_titles) if design_quota > 0 else {}
    print(f"  Track A AI pool: {len(ai_raw)} candidates", flush=True)
    print(f"  Track B Design/3D pool: { {k: len(v) for k, v in design_buckets.items()} }", flush=True)

    ai_ranked = select_balanced_ai(ai_raw, ai_quota) if ai_quota > 0 else []
    design_ranked = select_balanced_design(design_buckets, design_quota) if design_quota > 0 else []

    if args.dry_run:
        print(f"[2/3] Dry-run preview (target={total_target}: {ai_quota} AI + {design_quota} Design/3D, 6 imgs each):")
        for i, c in enumerate(design_ranked[:design_quota * 2], 1):
            print(f"  D{i:02d}. [{c['category']}] ({c['source']}, score={c.get('score')}) {c['title']} -> {c['url']}")
        for i, c in enumerate(ai_ranked[:ai_quota], 1):
            print(f"  A{i:02d}. [{c['category']}/{c['modelFamily']}] ({c['source']}) {c['title']} -> {c['url']}")
        return

    feed = load_feed()
    existing_nums = [
        int(m.group(1))
        for it in feed.get("items", [])
        for m in [re.match(r"DY-(\d+)", it.get("key", ""))]
        if m
    ]
    next_num = max(existing_nums, default=0) + 1
    date_tag = today_compact()
    date_str = today_dash()
    now_ms = int(time.time() * 1000)

    def ingest_track(pool, quota, label, enforce_distinct_cats=False):
        added = []
        used_cats = set()
        for pass_num in (1, 2):
            for cand in pool:
                if len(added) >= quota:
                    break
                if enforce_distinct_cats and pass_num == 1 and cand["category"] in used_cats:
                    continue
                ukeys = canonical_url_keys(cand.get("url"))
                if cand.get("canonicalId"):
                    ukeys.append(cand["canonicalId"].lower())
                t = (cand.get("title") or "").strip().lower()
                if not ukeys or any(k in seen_urls for k in ukeys) or t in seen_titles:
                    continue
                cur_num = next_num + len(added)
                key = f"DY-{cur_num}"
                item_id = f"dy-{date_tag}-{cur_num}"
                prefix = f"daily-{date_tag}-{cur_num}"
                try:
                    if cand.get("track") == "design":
                        refs = save_design_6_refs(prefix, cand)
                        detail = "HD gallery"
                    else:
                        refs, nat_sz, rich = save_ai_6_refs(prefix, cand)
                        detail = f"{nat_sz[0]}x{nat_sz[1]} rich={rich:.0f}"
                except Exception as e:
                    print(f"  [SKIP/{label}] {cand.get('title')}: {e}", file=sys.stderr, flush=True)
                    cleanup_prefix(prefix)
                    continue
                if not verify_six_pack(refs):
                    print(f"  [SKIP/{label}] {cand.get('title')}: failed strict 6-image gate", file=sys.stderr, flush=True)
                    cleanup_prefix(prefix)
                    continue
                item = build_item(cand, key, item_id, date_str, now_ms, len(added) + 1, refs)
                added.append(item)
                for k in ukeys:
                    seen_urls.add(k)
                seen_titles.add(t)
                used_cats.add(cand["category"])
                print(f"  [OK/{label}] {key} [{item['category']}/{item.get('modelFamily', 'design')}] {item['title']} ({detail}, 1 anim + 5 refs)", flush=True)
            if len(added) >= quota or not enforce_distinct_cats:
                break
        return added

    print(f"[2/3] Ingesting Track B ({design_quota} high-quality Design/3D works, 1 anim + 5 work photos each)...", flush=True)
    design_ingested = ingest_track(design_ranked, design_quota, "DESIGN", enforce_distinct_cats=True)
    next_num += len(design_ingested)

    print(f"[3/3] Ingesting Track A ({ai_quota} cutting-edge AI works, Claude/Game-leaning, 1 anim + 5 work photos each)...", flush=True)
    ai_ingested = ingest_track(ai_ranked, ai_quota, "AI", enforce_distinct_cats=False)

    ingested = design_ingested + ai_ingested
    if not ingested:
        print("[WARN] Zero new items could be ingested this run; daily-feed.json left unchanged.")
        return

    feed["schemaVersion"] = 3
    feed["schedule"] = "GitHub Actions Daily 07:17 CST (+ 07:53 / 08:13 backup)"
    feed["dailyQuota"] = total_target
    feed["aiQuota"] = ai_quota
    feed["designQuota"] = design_quota
    feed["imagesPerWork"] = 6
    feed["maxImagesPerWork"] = 6
    feed["items"] = ingested + feed.get("items", [])
    prune_old_daily_items(feed, args.max_items)
    feed["lastUpdatedAt"] = now_iso()
    total_imgs = sum(len(i["refs"]) for i in ingested)
    game_cnt = sum(1 for i in ai_ingested if i.get("category") == "game")
    claude_cnt = sum(1 for i in ai_ingested if i.get("modelFamily") == "claude")
    feed["lastRunSummary"] = (
        f"{date_str} 自动新增 {len(ingested)} 部（顶尖 AI {len(ai_ingested)} 部：含游戏 {game_cnt} 部 / Claude {claude_cnt} 部，"
        f"设计/3D 精品 {len(design_ingested)} 部），每部 1 动图 + 5 作品图（共 {total_imgs} 张）"
    )
    save_feed(feed)
    print(f"DONE: Added {len(ingested)} works ({len(ai_ingested)} AI [games={game_cnt}, claude={claude_cnt}] + {len(design_ingested)} Design/3D, {total_imgs} imgs). Total daily items: {len(feed['items'])}.")


if __name__ == "__main__":
    main()
