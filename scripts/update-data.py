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
import colorsys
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


def save_thumb_webp(pil_im, stem, max_w=360, quality=74):
    """Save a ~6-12 KB 360px static WebP thumbnail into assets/refs/thumbs/<stem>.webp."""
    thumbs_dir = REFS_DIR / "thumbs"
    thumbs_dir.mkdir(parents=True, exist_ok=True)
    rgb = pil_im.convert("RGB")
    w, h = rgb.size
    if w > max_w:
        rgb = rgb.resize((max_w, max(1, int(round(h * max_w / w)))), Image.Resampling.LANCZOS)
    rgb.save(thumbs_dir / f"{stem}.webp", format="WEBP", quality=quality, method=4)


def encode_animated_webp(frames, durations, out_path, max_kb=240):
    """Save fast-loading smooth animated WebP (up to 600px wide, 12-16 smooth frames, <= 240 KB)."""
    attempts = [
        (600, 16, 72),
        (560, 15, 68),
        (520, 14, 62),
        (480, 12, 58),
    ]
    for target_w, max_frames, qual in attempts:
        n = len(frames)
        if n > max_frames:
            idxs = [int(round(i * (n - 1) / (max_frames - 1))) for i in range(max_frames)]
            stride = n / max_frames
            sel_frames = [frames[i] for i in idxs]
            sel_durs = [max(75, min(280, int(durations[i] * stride))) for i in idxs]
        else:
            sel_frames = list(frames)
            sel_durs = [max(75, min(280, int(d))) for d in durations]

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
            method=4,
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


_FABLE52_CATALOG = None
_VF_SPEC_CACHE = {}
LIVE_PAGES_BASE = "https://huanghd1.github.io/dong-wanzhao/"


def _read_js_string_at(text, start_idx):
    """Read a JS double-quoted string or template backtick literal starting at start_idx."""
    n = len(text)
    if start_idx >= n or text[start_idx] not in ('"', "`"):
        return "", start_idx
    quote = text[start_idx]
    out = []
    i = start_idx + 1
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            nxt = text[i + 1]
            if nxt == "n":
                out.append("\n")
            elif nxt == "r":
                pass
            elif nxt == "t":
                out.append("\t")
            elif nxt == "u" and i + 5 < n and re.match(r"[0-9a-fA-F]{4}", text[i + 2 : i + 6]):
                out.append(chr(int(text[i + 2 : i + 6], 16)))
                i += 6
                continue
            else:
                out.append(nxt)
            i += 2
            continue
        if ch == quote:
            return "".join(out), i + 1
        out.append(ch)
        i += 1
    return "".join(out), i


def _extract_js_str_field(chunk, key):
    m = re.search(rf'(?<![A-Za-z0-9_]){re.escape(key)}:(["`])', chunk)
    if not m:
        return ""
    val, _ = _read_js_string_at(chunk, m.start(1))
    return val.strip()


def fetch_skillry_fable52_catalog():
    """Fetch & parse skillry.dev's fable52-videos-data bundle once per run (verbatim prompts, postText, titleZh, demoUrl, 1080p MP4)."""
    global _FABLE52_CATALOG
    if _FABLE52_CATALOG is not None:
        return _FABLE52_CATALOG
    catalog = {}
    try:
        index_html = fetch_text("https://skillry.dev/ai-videos/fable5-2", timeout=16)
        m_js = re.search(r"/assets/fable52-videos-data-[A-Za-z0-9_-]+\.js", index_html or "")
        js_url = f"https://skillry.dev{m_js.group(0)}" if m_js else ""
        js_txt = fetch_text(js_url, timeout=22) if js_url else ""
        if js_txt:
            parts = js_txt.split('{slug:"')
            for part in parts[1:]:
                slug, _ = _read_js_string_at('"' + part, 0)
                if not slug:
                    continue
                rec = {
                    "slug": slug,
                    "title": _extract_js_str_field(part, "title"),
                    "titleZh": _extract_js_str_field(part, "titleZh"),
                    "authorHandle": _extract_js_str_field(part, "authorHandle"),
                    "postUrl": _extract_js_str_field(part, "postUrl"),
                    "postText": _extract_js_str_field(part, "postText"),
                    "category": _extract_js_str_field(part, "category"),
                    "videoKey": _extract_js_str_field(part, "videoKey"),
                    "demoUrl": _extract_js_str_field(part, "demoUrl"),
                    "promptText": "",
                }
                m_w = re.search(r"(?<![A-Za-z0-9_])width:(\d+)", part)
                m_h = re.search(r"(?<![A-Za-z0-9_])height:(\d+)", part)
                m_d = re.search(r"(?<![A-Za-z0-9_])durationSeconds:(\d+(?:\.\d+)?)", part)
                if m_w:
                    rec["width"] = int(m_w.group(1))
                if m_h:
                    rec["height"] = int(m_h.group(1))
                if m_d:
                    rec["durationSeconds"] = float(m_d.group(1))
                m_pr = re.search(r'prompt:\{text:(["`])', part)
                if m_pr:
                    ptxt, _ = _read_js_string_at(part, m_pr.start(1))
                    rec["promptText"] = ptxt.strip().strip('"').strip()
                catalog[slug.lower()] = rec
            print(f"    [dna] Loaded skillry.dev Fable 5.2 catalog: {len(catalog)} entries", flush=True)
    except Exception as e:
        print(f"    [WARN] skillry catalog load failed: {e}", file=sys.stderr, flush=True)
    _FABLE52_CATALOG = catalog
    return _FABLE52_CATALOG


def fetch_vibefather_specs(slug):
    """Fetch real DESIGN.md & prompt.md from awesome-vibe-coding-websites for a VibeFather template slug."""
    key = (slug or "").strip().lower()
    if not key:
        return {}
    if key in _VF_SPEC_CACHE:
        return _VF_SPEC_CACHE[key]

    base = f"https://raw.githubusercontent.com/liyupi/awesome-vibe-coding-websites/main/templates/{key}"
    design_md = fetch_text(f"{base}/DESIGN.md", timeout=12)
    if design_md.startswith("404"):
        design_md = ""
    prompt_md = fetch_text(f"{base}/prompt.md", timeout=12)
    if prompt_md.startswith("404"):
        prompt_md = ""
    if not prompt_md:
        prompt_md = fetch_text(f"{base}/PROMPT.md", timeout=10)
        if prompt_md.startswith("404"):
            prompt_md = ""

    spec = {
        "colors": [],
        "fonts": [],
        "brief": "",
        "layout": "",
        "motion": "",
        "redlines": [],
        "originalPrompt": "",
    }

    if design_md:
        # 1. Named YAML color tokens
        named_colors = []
        in_colors = False
        for line in design_md.splitlines():
            s = line.strip()
            if re.match(r"^colors:\s*$", s):
                in_colors = True
                continue
            if in_colors:
                if line and not line[0].isspace():
                    in_colors = False
                else:
                    mc = re.match(r'^([a-zA-Z0-9_-]+):\s*"?(#[0-9A-Fa-f]{6})"?', s)
                    if mc:
                        tok, hx = mc.group(1), mc.group(2).upper()
                        if all(x[1] != hx for x in named_colors):
                            named_colors.append((tok, hx))
        if not named_colors:
            for hx in list(dict.fromkeys(re.findall(r"#[0-9A-Fa-f]{6}\b", design_md)))[:6]:
                named_colors.append(("", hx.upper()))
        spec["colors"] = named_colors[:6]

        # 2. Typography families & weights
        fonts = []
        for mf in re.finditer(r'family:\s*"([^"]{2,48})"(?:,\s*weights:\s*\[([^\]]+)\])?', design_md):
            fam = mf.group(1).strip()
            wts = re.sub(r"\s+", "", mf.group(2) or "").replace(",", "/")
            entry = f"{fam}（{wts}）" if wts else fam
            if not any(fam.lower() in existing.lower() for existing in fonts):
                fonts.append(entry)
        if not fonts:
            for mf in re.finditer(r"(?:font-family|display|heading|body|mono)[^\n:]*[:：]\s*`?([A-Za-z][A-Za-z0-9\s,'\"-]+)`?", design_md, re.I):
                val = mf.group(1).strip().strip("`'\" ")
                if 2 <= len(val) <= 44 and val not in fonts:
                    fonts.append(val)
        spec["fonts"] = fonts[:4]

        # 3. Extract markdown body sections for layout / motion / guardrails
        body = re.sub(r"^---[\s\S]*?---\s*", "", design_md).strip()
        cur_sec = ""
        layout_pts, motion_pts, redline_pts = [], [], []
        for raw_line in body.splitlines():
            s = raw_line.strip()
            if s.startswith("## "):
                cur_sec = s[3:].strip().lower()
                continue
            if not s or s.startswith("#") or s.startswith("```"):
                continue
            cleaned = re.sub(r"^[-*•]\s*", "", s)
            cleaned = re.sub(r"\*\*([^*]+)\*\*", r"\1", cleaned)
            cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned).strip()
            if len(cleaned) < 12:
                continue
            if any(k in cur_sec for k in ("avoid", "don't", "dont", "anti", "never", "guardrail", "constraint")) or re.match(r"^(?:never|avoid|don't|do not)\b", cleaned, re.I):
                if len(redline_pts) < 3:
                    redline_pts.append(cleaned[:140])
            elif any(k in cur_sec for k in ("motion", "animation", "interaction", "micro", "hover", "3d", "canvas", "shader")):
                if len(motion_pts) < 2:
                    motion_pts.append(cleaned[:130])
            elif any(k in cur_sec for k in ("layout", "section", "structure", "grid", "spacing", "hero", "composition", "overview")):
                if len(layout_pts) < 2:
                    layout_pts.append(cleaned[:130])
        spec["layout"] = "；".join(layout_pts)[:180]
        spec["motion"] = "；".join(motion_pts)[:180]
        spec["redlines"] = redline_pts

    if prompt_md:
        # Extract ## Brief and build clean compact executable prompt (<= 1350 chars)
        m_brief = re.search(r"##\s*Brief\s*\n+([\s\S]+?)(?=\n##\s|\Z)", prompt_md, re.I)
        if m_brief:
            brief_clean = re.sub(r"\s+", " ", m_brief.group(1)).strip()
            spec["brief"] = brief_clean[:240]
        # Clean markdown keeping structure up to 1350 chars at paragraph boundary
        cleaned_prompt = prompt_md.strip()
        if len(cleaned_prompt) > 1350:
            cut = cleaned_prompt[:1350]
            nl = cut.rfind("\n\n")
            if nl > 850:
                cut = cut[:nl]
            cleaned_prompt = cut.rstrip() + "\n\n（完整原版 Prompt 与 DESIGN.md 见来源页面）"
        spec["originalPrompt"] = cleaned_prompt

    _VF_SPEC_CACHE[key] = spec
    return spec


def extract_visual_palette(refs, allow_remote_fallback=False):
    """Measure real dominant #HEX swatches & lighting mood directly from the work's own HD static frames."""
    imgs = []
    static_refs = [r for r in (refs or []) if (r.get("src") or "").lower().endswith((".jpg", ".jpeg", ".png"))]
    candidates = static_refs[:3] if static_refs else (refs or [])[:1]
    for r in candidates:
        rel = (r.get("src") or "").lstrip("./")
        if not rel:
            continue
        fp = ROOT / rel
        if fp.exists():
            try:
                with Image.open(fp) as im:
                    imgs.append(im.convert("RGB").resize((160, 100), Image.Resampling.BILINEAR))
            except Exception:
                continue
        elif allow_remote_fallback and not imgs:
            try:
                raw = fetch_bytes(LIVE_PAGES_BASE + rel, timeout=14, retries=0, max_bytes=4 * 1024 * 1024)
                with Image.open(io.BytesIO(raw)) as im:
                    imgs.append(im.convert("RGB").resize((160, 100), Image.Resampling.BILINEAR))
            except Exception:
                continue

    if not imgs:
        return None

    # Combine sampled images into one strip so palette reflects the whole work consistently
    strip = Image.new("RGB", (160 * len(imgs), 100))
    for i, im in enumerate(imgs):
        strip.paste(im, (i * 160, 0))

    # Measure mean luminance & saturation
    small = strip.resize((96, 32), Image.Resampling.BILINEAR)
    px = list(small.get_flattened_data() if hasattr(small, "get_flattened_data") else small.getdata())
    lums, sats = [], []
    for r, g, b in px:
        _, l_val, s_val = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)
        lums.append(l_val)
        sats.append(s_val)
    avg_l = sum(lums) / max(len(lums), 1)
    avg_s = sum(sats) / max(len(sats), 1)
    lum_spread = (max(lums) - min(lums)) if lums else 0.5

    if avg_l < 0.28:
        mood = "暗场高对比" if lum_spread > 0.55 else "深色沉浸影棚"
    elif avg_l > 0.68:
        mood = "高明度明快" if avg_s > 0.25 else "浅色编辑极简"
    else:
        mood = "高饱和撞色" if avg_s > 0.36 else "中性光影层次"

    q = strip.quantize(colors=16, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette() or []
    counts = sorted(q.getcolors() or [], reverse=True)

    swatches = []
    for cnt, idx in counts:
        if idx * 3 + 2 >= len(pal):
            continue
        rgb = (pal[idx * 3], pal[idx * 3 + 1], pal[idx * 3 + 2])
        if any(sum(abs(a - b) for a, b in zip(rgb, prev[1])) < 48 for prev in swatches):
            continue
        h_v, l_v, s_v = colorsys.rgb_to_hls(rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0)
        chroma = s_v * (1.0 - abs(2.0 * l_v - 1.0))
        swatches.append((cnt, rgb, l_v, chroma, f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}"))
        if len(swatches) >= 8:
            break

    if not swatches:
        return None

    base = swatches[0]
    others = swatches[1:]
    accent = max(others, key=lambda x: x[3]) if others else None
    if accent and accent[3] < 0.14:
        accent = None
    light = max(swatches, key=lambda x: x[2])
    dark = min(swatches, key=lambda x: x[2])

    ordered = []
    seen_hx = set()

    def add_sw(label, sw):
        if sw and sw[4] not in seen_hx:
            seen_hx.add(sw[4])
            ordered.append(f"{label} {sw[4]}")

    add_sw("主底", base)
    if avg_l < 0.45:
        add_sw("高光/文字", light)
    else:
        add_sw("深墨", dark)
    if accent:
        add_sw("核心强调", accent)
    for sw in others:
        if len(ordered) >= 5:
            break
        add_sw("辅色", sw)

    return {
        "mood": mood,
        "summary": f"{mood} · " + " / ".join(ordered[:5]),
        "hexes": [s[4] for s in swatches[:5]],
        "is_dark": avg_l < 0.42,
    }


def resolve_skillry_hd_mp4(page_url):
    """Fetch full 1080p MP4 (w1920.mp4 / video.*.mp4) from skillry.dev Fable 5.2 showcase catalog or page."""
    if "skillry.dev/ai-videos/fable5-2/" not in (page_url or ""):
        return ""
    slug = page_url.split("?")[0].rstrip("/").rsplit("/fable5-2/", 1)[-1].lower()
    cat = fetch_skillry_fable52_catalog()
    rec = cat.get(slug)
    if rec and rec.get("videoKey"):
        return f"https://media.skillry.dev/{rec['videoKey'].lstrip('/')}"
    page = fetch_text(page_url, timeout=14)
    if not page:
        return ""
    mp4s = sorted(set(re.findall(r'https://media\.skillry\.dev/fable-5-2/[^\s"\'<>\\]+?\.mp4', page)))
    if not mp4s:
        return ""
    non_1920 = [u for u in mp4s if ".w1920." not in u]
    return non_1920[0] if non_1920 else mp4s[0]


def save_ai_6_refs(prefix, cand, max_webp_kb=240):
    """Strict 6-image builder for Track A (Real AI Works): 1 smooth animated .webp (<=240KB) + 5 progressive HD .jpgs + 6 fast thumbs."""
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

    # Slot 1: Animated WebP + crisp static poster thumb
    webp_dest = REFS_DIR / f"{prefix}-1.webp"
    if raw_webp is not None and len(raw_webp) <= max_webp_kb * 1024 and len(frames) >= 5:
        webp_dest.write_bytes(raw_webp)
    else:
        encode_animated_webp(frames, durations, webp_dest, max_kb=max_webp_kb)

    with Image.open(webp_dest) as chk:
        if getattr(chk, "n_frames", 1) < 5:
            raise ValueError("Encoded animated WebP lost frames")
    save_thumb_webp(ref_frames[0], webp_dest.stem)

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
        resized = resize_ref_jpg(fr, max_w=1200)
        resized.save(jpg_dest, quality=82, progressive=True, optimize=True)
        save_thumb_webp(resized, jpg_dest.stem)
        built.append({
            "title": f"{title} · {sub_t}",
            "tag": tag,
            "src": f"./assets/refs/{jpg_dest.name}",
            "caption": cap,
        })

    return built, nat_size, richness


def make_hd_showcase_webp(pil_images, out_path, w=600, h=375, max_kb=240):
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
        frames.append(zoom_frame(cur, 1.00)); durations.append(280)
        frames.append(zoom_frame(cur, 1.04)); durations.append(260)
        frames.append(Image.blend(zoom_frame(cur, 1.05), nxt, 0.50)); durations.append(140)

    for qual, tw in ((72, w), (64, 520), (56, 460)):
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
            method=4,
        )
        data = buf.getvalue()
        if len(data) <= max_kb * 1024 or tw == 460:
            out_path.write_bytes(data)
            return len(scaled), len(data)
    return 0, 0


def save_design_6_refs(prefix, cand, max_webp_kb=240):
    """Strict 6-image builder for Track B (High-Quality Design/3D): 1 compact animated .webp + 5 progressive HD .jpgs + 6 fast thumbs."""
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
        make_hd_showcase_webp(picked_imgs, webp_dest, w=600, h=375, max_kb=max_webp_kb)
        anim_tag = "动态展映"
        anim_cap = f"由同一作品 5 张 {source} 高清作品图合成的平滑推镜动态展映。"

    with Image.open(webp_dest) as chk:
        if getattr(chk, "n_frames", 1) < 6:
            raise ValueError("Design animated WebP verification failed")
    save_thumb_webp(picked_imgs[0], webp_dest.stem)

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
        resized = resize_ref_jpg(pil_im, max_w=1200)
        resized.save(jpg_dest, quality=82, progressive=True, optimize=True)
        save_thumb_webp(resized, jpg_dest.stem)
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


META_DNA_KEYS = {"来源渠道", "模型家族", "自动归属", "图集规范", "精选指标", "作者 / 机构"}


def _detect_tech_signals(blob):
    """Detect concrete technical / visual / rendering architecture traits from work text."""
    b = (blob or "").lower()
    traits = []
    checks = [
        (r"ray\s*trac|path\s*trac|bryce|caustic|refraction", "纯代码光线追踪 / 折射反射着色器（零外部 3D 资产）"),
        (r"three\.?js|webgl|glsl|shader|r3f", "Three.js / WebGL 实时 3D 场景与自定义 Shader 管线"),
        (r"geometry\s*nodes|(?<!no\s)\bblender\b(?!\s*(?:なし|無し))|\bcycles\b|\beevee\b", "Blender 程序化节点（Geometry Nodes）/ Cycles PBR 物理渲染"),
        (r"voxel|isometric|low[- ]?poly|minecraft", "等轴测 / 体素（Voxel）模块化场景构建与软阴影布光"),
        (r"configurator|car|porsche|headphone|watch|product\s+launch|gadget", "3D 单品实时选配器：拖拽旋转、材质切换与价格零延迟联动"),
        (r"synth|sound\s*design|audio|piano|music|keyboard|chord|rhythm", "WebAudio 实时声音合成 + 触感按键光影与声画帧级同步"),
        (r"ascii|terminal|cli|tui|retro|crt|pixel", "字符/像素栅格着色渲染，高对比等宽视觉秩序"),
        (r"fps|first[- ]?person|shooter|battle|dungeon|delivery|racing|ski|game|platformer|arcade", "60fps 实时游戏循环、紧凑碰撞物理与即时视听反馈"),
        (r"landing\s+page|editorial|portfolio|dashboard|saas|workspace|kanban|calendar", "清晰网格分栏与渐进式信息披露（L0→L1→L2）"),
        (r"timber|wood|concrete|courtyard|house|villa|pavilion|facade|brick|architect|building", "建筑材质诚实表达、自然采光路径与体量比例秩序"),
        (r"walkman|cnc|lathe|robot|camera|industrial|chair|lamp|bike|hardware|mechanical", "硬表面工业倒角公差、金属拉丝/阳极氧化 PBR 与精密结构分缝"),
        (r"embroid|sculpt|ceramic|painting|installation|kinetic|textile|paper|glass|art", "手作/装置微观肌理、主体负空间留白与博物馆级定向布光"),
    ]
    for pat, desc in checks:
        if re.search(pat, b, re.I):
            traits.append(desc)
    return traits


def _category_redlines(cat, blob=""):
    """Return concrete, actionable engineering/design redlines (DON'T) tailored to the work's discipline."""
    b = (blob or "").lower()
    if cat == "game":
        return [
            "游戏 HUD 面积严格控制在视口 10% 以内，首屏直接进可玩/实机画面，禁止重型弹窗菜单遮挡主场景",
            "操作反馈必须联动镜头微抖/FOV/粒子或音效，确保 60fps 稳定主循环并兼容键盘与移动端触控",
            "禁止堆砌廉价全屏发光模糊掩盖弱玩法，优先打磨核心循环手感、碰撞边界与清晰的视觉引导",
        ]
    if cat == "app":
        return [
            "高频交互（切换/输入/音画触发）响应延迟控制在 16–100ms 内，禁止无意义 loading 遮罩打断操作流",
            "信息面板靠 1px 细线与明度阶梯分层，高纯度强调色全屏最多 1–2 个，严禁花哨渐变抢夺数据焦点",
            "核心功能必须全键盘可达并给出清晰焦点态，数字指标与状态读数统一使用 tabular-nums 等宽对齐",
        ]
    if cat in ("web", "product"):
        if "configurator" in b or "3d" in b:
            return [
                "3D 选配切换材质/配色/细节必须零延迟实时反映在主舞台与价格上，绝不整页刷新或卡顿掉帧",
                "文案与操控面板必须与 3D 主视觉错位排布，禁止文字直接叠压在模型高光焦点区域",
                "对移动端自动降档像素比/粒子数，并提供 prefers-reduced-motion 静态高清退化方案",
            ]
        return [
            "首屏视觉锚点与核心 CTA 在 1 秒内建立清晰层次，严禁堆砌多余装饰徽章、重阴影卡片与廉价紫粉渐变",
            "严格执行 2 套以内字体与模块化字阶（Type Scale），正文行宽控制在舒适阅读区间并保障高对比度",
            "桌面端与移动端分别校验网格断点与触控热区，所有微交互动效必须克制且服务于状态反馈",
        ]
    if cat == "design":
        return [
            "画面必须确立唯一视觉主锚点（Hero Focal Point），用留白、景深与明暗对比建立层次而非元素堆砌",
            "着色器/动画需做好性能兜底（合理分辨率上限与帧率节流），并确保暗场高光不过曝、暗部不死黑",
            "禁止在未确定色板与镜头节奏前盲目堆叠粒子或滤镜，所有动态过渡保持统一缓动曲线",
        ]
    if cat == "architecture":
        return [
            "建筑表现严禁过度广角导致立面竖线严重倾斜，需保持建筑摄影级透视校正与真实尺度参考",
            "自然光影与室内外材质过渡（木/混凝土/石材/玻璃）必须遵循真实物理反射与漫射逻辑，避免塑料感",
            "空间叙事需按「环境关系 → 立面体量 → 细部节点 → 室内光影」层层推进，避免孤立贴图堆砌",
        ]
    if cat in ("product3d", "industrial"):
        return [
            "工业/商品 3D 展板必须使用 70–100mm 等效长焦零畸变机位，严禁广角拍出变形廉价感",
            "硬表面金属/车漆/塑胶禁止平铺环境光导致发灰，需用窄条高对比影棚反光板拉出锋利高光渐变与倒角高光",
            "主体底部必须保留细腻接触阴影（Contact Shadow），接缝、铭牌、按键与内部光学结构需建出真实几何细节",
        ]
    if cat == "render":
        return [
            "3D 渲染必须建立清晰主光/轮廓光/环境补光三层布光，避免全局均匀亮光破坏立体纵深与空气透视",
            "程序化资产（如 Geometry Nodes/散射群组）需加入微尺度随机扰动与表面磨损 Roughness 贴图，消除机械重复感",
            "构图严格遵循三分法或等轴测呼吸留白，确保前景/中景/背景层次分明且聚焦核心主体",
        ]
    # art / spatial
    return [
        "艺术与空间呈现必须保留充分的负空间（Negative Space）让材质肌理与造型剪影成为绝对主角",
        "定向光与微距景深需突出表面工艺质感（纤维/雕塑/陶瓷/光影折射），避免过度锐化与过饱和失真",
        "整组画面保持统一的色温基调与展陈秩序，不为追求热闹叠加破坏氛围的多余界面装饰",
    ]


def synthesize_rich_dna_and_prompt(
    *,
    title,
    cat,
    source,
    source_url,
    model_name="",
    model_family="",
    description="",
    refs=None,
    labels=None,
    author="",
    likes=None,
    views=None,
    allow_remote_palette=False,
):
    """
    Build authentic, Agent-ready Design DNA (4 concrete rows), actionable redline notes,
    optional upgraded essence, demoUrl, and executable originalPrompt for ANY work.
    NEVER emits scraper metadata ('来源渠道', '模型家族', '自动归属', '图集规范') inside dna!
    """
    cat_cn = CATEGORY_META.get(cat, "设计")
    url_l = (source_url or "").lower()
    palette = extract_visual_palette(refs or [], allow_remote_fallback=allow_remote_palette)
    palette_str = palette["summary"] if palette else (
        "暗场高对比 · 建议采用低明度近黑基底搭配 1–2 个高纯度功能强调色"
        if cat in ("game", "render", "design", "product3d")
        else "中性高对比 · 建议以克制中性底色托起主体材质与核心视觉锚点"
    )

    # ---------- Case 1: VibeFather (real DESIGN.md + prompt.md from awesome-vibe-coding-websites) ----------
    if "vibefather.ai/templates/" in url_l or source == "VibeFather":
        slug = ""
        if "/templates/" in url_l:
            slug = url_l.split("?")[0].rstrip("/").rsplit("/templates/", 1)[-1]
        spec = fetch_vibefather_specs(slug)
        colors_list = spec.get("colors") or []
        if colors_list:
            color_dna = " / ".join(f"{k} {hx}" if k else hx for k, hx in colors_list[:6])
        else:
            color_dna = palette_str

        fonts_list = spec.get("fonts") or []
        if fonts_list:
            font_dna = " · ".join(fonts_list[:3])
        else:
            font_dna = (
                "几何展示无衬线（700/800）+ 正文 Inter + 数值/代码 JetBrains Mono（tabular-nums）"
                if cat in ("game", "app", "product")
                else "高对比展示字体（Display 600–800）+ 易读无衬线正文 + 等宽技术标签"
            )

        traits = _detect_tech_signals(f"{title} {description} {spec.get('brief', '')} {' '.join(labels or [])}")
        layout_dna = (
            spec.get("brief")
            or spec.get("layout")
            or (traits[0] if traits else f"围绕「{title}」构建单页式高完成度 {cat_cn} 体验，首屏即呈现核心视觉与可操作主体")
        )[:175]
        motion_dna = (
            spec.get("motion")
            or (traits[1] if len(traits) > 1 else traits[0] if traits else "微交互响应 ≤ 160ms，状态切换平滑联动并做好移动端自适应与降动效兜底")
        )[:175]

        dna = [
            ["核心色板", color_dna],
            ["字体体系", font_dna],
            ["核心结构与交互", layout_dna],
            ["动效与质感护栏", motion_dna],
        ]
        notes = list(spec.get("redlines") or [])
        for fallback_n in _category_redlines(cat, f"{title} {description}"):
            if len(notes) >= 3:
                break
            if fallback_n not in notes:
                notes.append(fallback_n)

        orig_prompt = spec.get("originalPrompt") or (
            f"请参考「{title}」构建一个高完成度的 {cat_cn} 作品。\n\n"
            f"【核心目标】{description or title}\n"
            f"【视觉色板】{color_dna}\n"
            f"【字体体系】{font_dna}\n"
            f"【结构与交互】{layout_dna}\n"
            f"【动效与细节】{motion_dna}"
        )
        upgraded_essence = (
            spec.get("brief")[:180]
            if spec.get("brief") and (not description or "VibeFather 精选" in description or len(description) < 40)
            else description
        )
        return {
            "dna": dna,
            "notes": notes[:3],
            "notesLabel": "复刻红线 DON'T",
            "originalPrompt": orig_prompt,
            "essence": upgraded_essence,
            "demoUrl": "",
        }

    # ---------- Case 2: Claude Fable 5.2 (skillry.dev structured catalog with verbatim prompt & postText) ----------
    if "skillry.dev/ai-videos/fable5-2/" in url_l or source == "Fable5.2-Showcase":
        slug = url_l.split("?")[0].rstrip("/").rsplit("/fable5-2/", 1)[-1] if "/fable5-2/" in url_l else ""
        rec = fetch_skillry_fable52_catalog().get(slug, {})
        title_zh = rec.get("titleZh") or ""
        post_text = re.sub(r"\s+", " ", rec.get("postText") or "").strip()
        verbatim_prompt = (rec.get("promptText") or "").strip()
        handle = f"@{rec['authorHandle']}" if rec.get("authorHandle") else (author or "")
        demo_url = rec.get("demoUrl") or ""
        w, h = rec.get("width", 0), rec.get("height", 0)
        dur = rec.get("durationSeconds", 0)

        blob = f"{title} {title_zh} {post_text} {verbatim_prompt} {description}"
        traits = _detect_tech_signals(blob)
        tech_dna = "；".join(traits[:2]) if traits else (
            "纯代码驱动生成（WebGL / Canvas / SVG / 实时物理与着色器），拒绝静态拼图与低质占位"
        )

        if verbatim_prompt:
            prompt_core = re.sub(r"\s+", " ", verbatim_prompt)[:175]
            dna_prompt_row = ["原版 Prompt 精要", prompt_core]
        elif post_text:
            dna_prompt_row = ["原创作思路（作者实录）", f"{handle + '：' if handle else ''}{post_text[:160]}"]
        else:
            dna_prompt_row = ["核心构想与目标", f"{title_zh or title}（由 {model_name or 'Claude Fable 5.2'} 端到端代码生成）"]

        if w and h:
            ratio_tag = "横屏影院 16:9" if w > h * 1.3 else ("竖屏全画幅 9:16" if h > w * 1.3 else "方画幅/紧凑视口")
            dur_tag = f" · 演示节奏 {dur:.0f}s" if dur else ""
            frame_dna = f"原生 {w}×{h}（{ratio_tag}{dur_tag}），以单视觉焦点统领镜头构图、光影景深与状态反馈"
        else:
            frame_dna = "16:9 满画幅主体构图，首帧即呈现高辨识度核心场景，HUD/辅助控件面积克制在 10% 以内"

        dna = [
            ["实测视觉色板", palette_str],
            dna_prompt_row,
            ["渲染与交互架构", tech_dna],
            ["画面与节奏规范", frame_dna],
        ]
        notes = _category_redlines(cat, blob)

        # Build executable Agent Prompt (preserving verbatim prompt when upstream provides it!)
        prompt_blocks = []
        if verbatim_prompt:
            prompt_blocks.append(f"【原版实测 Prompt（{handle or 'Claude Fable 5.2'}）】\n{verbatim_prompt}")
        prompt_blocks.append(
            f"【复刻实现蓝图 · {title_zh or title}】\n"
            f"请使用代码端到端复刻「{title}」"
            + (f"（{title_zh}）" if title_zh else "")
            + f"的核心视觉与交互体验。\n"
            + (f"- 原作者技术说明（{handle}）：{post_text[:260]}\n" if post_text else "")
            + f"- 实测色板规范：{palette_str}\n"
            + f"- 推荐技术架构：{tech_dna}\n"
            + f"- 构图与性能要求：{frame_dna}\n"
            + (f"- 可对照原版实机 Demo：{demo_url}\n" if demo_url else "")
            + "- 请在首屏直接呈现可交互实机画面，并逐项校验帧率、光影层次与交互响应。"
        )

        # Enrich generic essence with real Chinese title + author postText
        upgraded_essence = description
        if title_zh or post_text:
            parts = []
            if title_zh:
                parts.append(f"{title_zh}。")
            if post_text:
                parts.append(f"作者 {handle} 实录：{post_text[:150]}")
            elif not description or "前沿高赞实机作品" in description:
                parts.append(f"Claude Fable 5.2 端到端代码生成的高完成度{cat_cn}实机作品。")
            upgraded_essence = " ".join(parts).strip()

        return {
            "dna": dna,
            "notes": notes[:3],
            "notesLabel": "可迁移要点 & 避坑",
            "originalPrompt": "\n\n".join(prompt_blocks),
            "essence": upgraded_essence,
            "demoUrl": demo_url,
        }

    # ---------- Case 3: Track B World Design / 3D / Blender / ArchDaily / Dezeen / Sketchfab / GitHub ----------
    blob = f"{title} {description} {' '.join(labels or [])}"
    traits = _detect_tech_signals(blob)
    is_3d_or_design = cat in ("architecture", "industrial", "art", "render", "spatial", "product3d")

    if cat == "architecture":
        struct_row = ["建筑体量与空间秩序", (traits[0] if traits else "通过清晰立面比例、室内外灰空间过渡与自然采光动线建立建筑雕塑感") + f"（参考：{title[:48]}）"]
        mat_row = ["材质与自然采光", "诚实呈现建筑原材肌理（木材/混凝土/砖石/低反射玻璃），以斜射日光勾勒体量阴影层次"]
        cam_row = ["摄影构图与机位", "建筑人视平拍与竖线透视校正，按「远景环境 → 立面主视觉 → 细部节点 → 室内光影」叙事"]
        notes_label = "设计精髓 & 避坑"
    elif cat in ("product3d", "industrial"):
        struct_row = ["工业造型与硬表面结构", traits[0] if traits else "遵循真实工业 CAD 比例、精密分缝线与 1–2mm 锐利结构倒角，杜绝圆润低模感"]
        mat_row = ["PBR 材质与影棚布光", "区分金属拉丝/阳极氧化/Clearcoat 车漆/哑光塑胶独立 Roughness 通道，配窄条硬光勾勒轮廓高光"]
        cam_row = ["展板四机位规范", "70–100mm 等效长焦零畸变：前 3/4 英雄角 → 微距细节特写 → 侧视/正视剪影 → 接触阴影收底"]
        notes_label = "3D 展板规范" if cat == "product3d" else "设计精髓 & 避坑"
    elif cat == "render":
        metric_note = f"（{likes} Likes 殿堂高赞）" if likes else ""
        struct_row = ["3D 场景与建模结构", (traits[0] if traits else "高密度硬表面/程序化建模资产组合，前景中景远景建立明确尺度纵深") + metric_note]
        mat_row = ["渲染材质与布光层次", "主光 + 边缘轮廓光 + 柔和环境补光三层布光，表面叠加微尺度纹理与物理高光衰减"]
        cam_row = ["镜头焦点与氛围", "浅景深与空气透视聚焦视觉核心，确保暗部保留细节、高光不过曝"]
        notes_label = "设计精髓 & 避坑"
    elif cat in ("art", "spatial"):
        struct_row = ["艺术构成与空间张力", traits[0] if traits else "极简负空间容器承托核心雕塑/装置/手作形态，强调轮廓剪影与韵律秩序"]
        mat_row = ["表面肌理与光影氛围", "博物馆级定向柔光突出微观质感、半透明折射或材质温度，保持克制色温统一"]
        cam_row = ["展陈视角编排", "主视觉全景 → 材质微距特写 → 多角度尺度关系，完整传达情绪与工艺精度"]
        notes_label = "设计精髓 & 避坑"
    else:
        # GitHub Trending / other AI web/app/game/product tools
        struct_row = ["核心架构与交互", traits[0] if traits else f"面向「{title}」构建高效、清晰、键盘友好的工程化交互界面"]
        mat_row = ["字体与信息密度", "等宽数据字体（tabular-nums）+ 1px 细线分层 + 明度阶梯替代重阴影卡片"]
        cam_row = ["体验闭环与性能", "零多余装饰、操作即时反馈 ≤ 100ms，兼顾桌面高密度与移动端可读性"]
        notes_label = "复刻红线 DON'T"

    dna = [
        ["实测视觉色板", palette_str],
        struct_row,
        mat_row,
        cam_row,
    ]
    notes = _category_redlines(cat, blob)

    if is_3d_or_design:
        orig_prompt = (
            f"请以「{title}」为视觉与工艺标杆，生成/实现同级别质感与空间秩序的{cat_cn}作品（或对应 3D/网页展板）。\n\n"
            f"【核心参考】{description or title}\n"
            f"【实测色板】{palette_str}\n"
            f"【{struct_row[0]}】{struct_row[1]}\n"
            f"【{mat_row[0]}】{mat_row[1]}\n"
            f"【{cam_row[0]}】{cam_row[1]}\n"
            f"【参考原站】{source_url}"
        )
    else:
        orig_prompt = (
            f"请参考「{title}」的设计语言与交互工程标准，完成一个高完成度的{cat_cn}实现。\n\n"
            f"【核心定位】{description or title}\n"
            f"【实测色板】{palette_str}\n"
            f"【{struct_row[0]}】{struct_row[1]}\n"
            f"【{mat_row[0]}】{mat_row[1]}\n"
            f"【{cam_row[0]}】{cam_row[1]}"
        )

    return {
        "dna": dna,
        "notes": notes[:3],
        "notesLabel": notes_label,
        "originalPrompt": orig_prompt,
        "essence": description,
        "demoUrl": "",
    }


def build_item(cand, key, item_id, date_str, now_ms, idx, refs):
    cat = cand["category"]
    cat_cn = CATEGORY_META.get(cat, "设计")
    source = cand.get("source", "Upstream")

    if cand.get("track") == "design":
        routed_views = ["daily", "product3d"] if cat == "product3d" else ["daily", "awards"]
        author = cand.get("author") or source
        likes = cand.get("likes")
        enriched = synthesize_rich_dna_and_prompt(
            title=cand["title"],
            cat=cat,
            source=source,
            source_url=cand["url"],
            description=cand.get("description") or f"来自 {source} 的每日高质单品{cat_cn}作品。",
            refs=refs,
            labels=cand.get("tags") or [],
            author=author,
            likes=likes,
            views=cand.get("views"),
        )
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
            "essence": enriched["essence"] or cand.get("description") or f"来自 {source} 的每日高质单品{cat_cn}作品。",
            "dna": enriched["dna"],
            "notes": enriched["notes"],
            "notesLabel": enriched["notesLabel"],
            "originalPrompt": enriched["originalPrompt"],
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
    enriched = synthesize_rich_dna_and_prompt(
        title=cand["title"],
        cat=cat,
        source=source,
        source_url=cand["url"],
        model_name=mn,
        model_family=mf,
        description=cand.get("description") or f"来自 {source} 的前沿 AI {cat_cn}作品，由 {mn} 驱动构建。",
        refs=refs,
        labels=[cat_cn, mn, source],
    )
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
        "essence": enriched["essence"] or cand.get("description") or f"来自 {source} 的前沿 AI {cat_cn}作品，由 {mn} 驱动构建。",
        "dna": enriched["dna"],
        "notes": enriched["notes"],
        "notesLabel": enriched["notesLabel"],
        "originalPrompt": enriched["originalPrompt"],
        "sourceUrl": cand["url"],
        "updatedAt": now_ms - idx * 1000,
        "refs": refs,
    }
    if enriched.get("demoUrl"):
        item["demoUrl"] = enriched["demoUrl"]
    if cand.get("canonicalId"):
        item["canonicalId"] = cand["canonicalId"]
    return item


def enrich_existing_feed(allow_remote_palette=True):
    """Backfill real Design DNA, redlines, and executable Agent Prompts for any meta-only or promptless items in daily-feed.json."""
    feed = load_feed()
    items = feed.get("items", [])
    upgraded = 0
    prompt_only = 0

    for it in items:
        dna = it.get("dna") or []
        is_meta_dna = (not dna) or any(row and row[0] in META_DNA_KEYS for row in dna)
        has_prompt = bool((it.get("originalPrompt") or "").strip())
        if not is_meta_dna and has_prompt:
            continue

        url = it.get("sourceUrl") or ""
        domain = it.get("domain") or ""
        source = ""
        if "skillry.dev/ai-videos/fable5-2/" in url.lower():
            source = "Fable5.2-Showcase"
        elif "vibefather.ai/templates/" in url.lower():
            source = "VibeFather"
        elif "·" in domain:
            source = domain.split("·")[-1].strip()
        elif dna and dna[0][0] == "来源渠道":
            source = dna[0][1]

        likes = None
        for lb in (it.get("labels") or []):
            m_lk = re.search(r"(\d+)\s*Likes", str(lb), re.I)
            if m_lk:
                likes = int(m_lk.group(1))
                break

        enriched = synthesize_rich_dna_and_prompt(
            title=it.get("title", ""),
            cat=it.get("category", "design"),
            source=source,
            source_url=url,
            model_name=it.get("modelName", ""),
            model_family=it.get("modelFamily", ""),
            description=it.get("essence", ""),
            refs=it.get("refs") or [],
            labels=it.get("labels") or [],
            likes=likes,
            allow_remote_palette=allow_remote_palette,
        )

        if is_meta_dna:
            it["dna"] = enriched["dna"]
            it["notes"] = enriched["notes"]
            it["notesLabel"] = enriched["notesLabel"]
            if enriched.get("essence"):
                it["essence"] = enriched["essence"]
            it["originalPrompt"] = enriched["originalPrompt"]
            if enriched.get("demoUrl"):
                it["demoUrl"] = enriched["demoUrl"]
            upgraded += 1
            print(f"  [ENRICH] {it.get('key'):6s} | {source:20s} | dna0={it['dna'][0][0]} | prompt_len={len(it['originalPrompt'])}", flush=True)
        elif not has_prompt:
            # Preserve handcrafted DY-1..DY-5 dna/notes untouched, only attach real originalPrompt!
            it["originalPrompt"] = enriched["originalPrompt"]
            prompt_only += 1
            print(f"  [PROMPT] {it.get('key'):6s} | kept handcrafted DNA | attached prompt_len={len(it['originalPrompt'])}", flush=True)

    if upgraded or prompt_only:
        save_feed(feed)
    print(f"[ENRICH DONE] upgraded_dna={upgraded}, added_prompt_only={prompt_only}, total_items={len(items)}", flush=True)
    return upgraded, prompt_only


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
    parser.add_argument("--enrich-all", action="store_true", help="Backfill real Design DNA & executable Agent Prompts for existing daily-feed.json items")
    parser.add_argument("--dry-run", action="store_true", help="Discover and print selected 15 works without modifying files")
    args = parser.parse_args()

    if args.enrich_all:
        enrich_existing_feed(allow_remote_palette=True)
        return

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
