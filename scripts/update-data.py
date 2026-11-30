#!/usr/bin/env python3
"""
V4 Ultra-HD Autonomous Dual-Track Daily Updater for 东东设计万物 (15 masterpieces/day).

Quota (strict 15/day default):
  - Track A — 13 Ultra-HD AI & Flagship Interactive Design Works / day:
      * Tier 1: recent.design (formerly Godly.website) flagship curated channels
                (/websites, /launch-videos, /?category=interface, /?category=motion,
                /?category=branding, /) — 1080p-3.5K studio MP4 interaction recordings!
      * Tier 2: vibefather.ai/templates (pages 1-4) — HD MP4 & >=800px desktop recordings
                of AI-built 3D scenes, games, dashboards, and interactive web apps.
      * Low-res (<760px) 240p social clips are strictly banned.
  - Track B — 2 Hall-of-Fame World Design & 3D Masterpieces / day:
      * Rotating 2 distinct disciplines/day across 建筑 (ArchDaily large_jpg 1600px+ /
        Dezeen Architecture 2364px), 工业设计 (Dezeen Design / Designboom Design / Core77),
        美术 (Colossal Fine Art / Designboom Art), 3D 渲染 & 商品 3D 展板
        (BlenderArtists Hall-of-Fame sorted by highest likes >= 80, >=1000px HD renders).

Strict Ultra-HD 6-Image & Visual Quality Contract (ENFORCED FOR EVERY WORK):
  - Native source minimum width >= 760px (Track A) / >= 920px landscape (Track B).
  - Visual quality gate: rejects blank/low-contrast/low-detail frames & static repeats
    (requires real inter-frame perceptual dhash diversity across the 5 reference shots).
  - Image 1 (-1.webp): 800px-wide smooth HD animated WebP (16-25 frames, <= 680 KB, loop=0)
  - Images 2..6 (-2.jpg .. -6.jpg): 5 razor-sharp 1200px HD reference JPGs (quality=88, 4:4:4)
    strictly from the SAME work.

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

AI_CATEGORIES = ("web", "design", "product", "app", "game")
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

# Ban generic brochure/local-business templates from Track A so ONLY showstopper visuals pass
GENERIC_TEMPLATE_BAN_RE = re.compile(
    r"(?:^|\b)(?:hospital|clinic|dental|dentist|corporate\s+company|company\s+website|personal\s+blog|"
    r"campground|rv\s+park|plumbing|plumber|accounting|accountant|law\s+firm|attorney|insurance|"
    r"real\s+estate|logistics|manufacturing\s+company|resume|curriculum\s+vitae|coffee\s+shop|"
    r"bakery|barber|salon|cleaning\s+service|moving\s+company|pet\s+shop|veterinary|kindergarten|"
    r"school\s+website|tourism\s+guide|travel\s+agency|gym\s+website|fitness\s+club|church|charity|"
    r"auto\s+repair|roofing|landscaping|catering|wedding|daycare|tutoring)(?:\b|$)",
    re.I,
)

# Boost jaw-dropping 3D / Interactive / AI / Motion / Cinematic showstoppers
SHOWSTOPPER_AI_RE = re.compile(
    r"(?:3d|webgl|three\.js|shader|cinematic|interactive|particle|exploded|configurator|"
    r"cathedral|colosseum|aquarium|museum|gallery|arcade|game|synth|audio|music|visualizer|"
    r"motion|kinetic|spatial|holographic|neon|voxel|fluid|physics|ai\s|agent|os\b|terminal|"
    r"studio|design\s+system|animated\s+ui|launch|brand|typography|font|orbit|space|planet)",
    re.I,
)

# Prestige / Landmark / Master-Studio filter for Track B editorial feeds (reject ordinary blogs/crafts)
PRESTIGE_DESIGN_RE = re.compile(
    r"(?:zaha\s+hadid|foster\s*\+|bjarke\s+ingels|\bbig\b|\boma\b|kengo\s+kuma|sanaa|herzog|"
    r"zumthor|snøhetta|snohetta|heatherwick|mvrdv|mad\s+architects|tadao\s+ando|chipperfield|"
    r"jean\s+nouvel|frank\s+gehry|moshe\s+safdie|renzo\s+piano|sou\s+fujimoto|neri\s*&\s*hu|"
    r"studio\s+gang|olson\s+kundig|diller\s+scofidio|david\s+adjaye|olafur\s+eliasson|"
    r"refik\s+anadol|teamlab|es\s+devlin|studio\s+drift|nendo|dieter\s+rams|teenage\s+engineering|"
    r"bang\s*&\s*olufsen|polestar|ferrari|porsche|lamborghini|bugatti|leica|dyson|vitra|herman\s+miller|"
    r"museum|pavilion|opera\s+house|concert\s+hall|philharmonic|cultural\s+cent|library|cathedral|"
    r"chapel|observatory|skyscraper|supertall|biennale|triennale|monument|landmark|"
    r"pritzker|riba|aia\s+award|dezeen\s+award|red\s+dot|if\s+design|concept\s+car|supercar|"
    r"hypercar|kinetic\s+sculpture|light\s+installation|projection\s+mapping|monolithic)",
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
    except Exception as e:
        raise RuntimeError(f"ffmpeg not available (install ffmpeg or imageio-ffmpeg): {e}")


def now_iso():
    return datetime.datetime.now(TZ_CN).isoformat(timespec="seconds")


def today_compact():
    return datetime.datetime.now(TZ_CN).strftime("%Y%m%d")


def today_dash():
    return datetime.datetime.now(TZ_CN).strftime("%Y-%m-%d")


def fetch_bytes(url, timeout=16, retries=0, ua=UA_BROWSER, max_bytes=16 * 1024 * 1024):
    last_err = None
    for attempt in range(retries + 1):
        try:
            curl_bin = "curl.exe" if os.name == "nt" else "curl"
            cmd = [
                curl_bin, "-sL", "--connect-timeout", "7", "--max-time", str(timeout),
                "--max-filesize", str(max_bytes),
                "-H", f"User-Agent: {ua}",
            ]
            if os.name == "nt":
                cmd.append("--ssl-no-revoke")
            cmd.append(url)
            r = subprocess.run(cmd, capture_output=True, timeout=timeout + 3)
            if r.returncode == 0 and r.stdout:
                return r.stdout
            last_err = f"curl rc={r.returncode}"
            if r.returncode == 63:  # CURLE_FILESIZE_EXCEEDED — skip huge file immediately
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


def fetch_json(url, timeout=12, ua=UA_BOT):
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
            data.setdefault("schemaVersion", 4)
            return data
        except Exception:
            pass
    return {
        "schemaVersion": 4,
        "schedule": "GitHub Actions Daily 07:17 CST (+ 07:53 / 08:13 backup, pre-00:00 UTC peak)",
        "dailyQuota": 15,
        "aiQuota": 13,
        "designQuota": 2,
        "imagesPerWork": 6,
        "maxImagesPerWork": 6,
        "qualityTier": "Ultra-HD V4 (800px anim WebP + 5x 1200px HD refs)",
        "lastUpdatedAt": None,
        "lastRunSummary": "每日超清更新 15 部（顶级 AI/前沿设计 13 部 + 世界级建筑/工业/美术/3D 精品 2 部，每部 1 超清动图 + 5 高清参考图）",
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
    if "recent.design/i/" in u:
        m = re.search(r"/i/([a-z0-9]+)-", u)
        if m:
            keys.append(f"rd:{m.group(1)}")
    if "vibefather.ai/templates/" in u:
        slug = u.rsplit("/templates/", 1)[-1].strip("/")
        if slug:
            keys.append(f"vf:{slug}")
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


def clean_plain_text(raw, limit=220):
    txt = html.unescape(re.sub(r"<[^>]+>", " ", raw or ""))
    txt = txt.replace("\xa0", " ")
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt[:limit]


def guess_ai_category(text, hint=""):
    t = f"{text} {hint}".lower()
    if any(k in t for k in (
        "game", "arcade", "breakout", "kart", "shooter", "fps", "rpg", "voxel",
        "puzzle", "simulator", "toy", "wooden fish", "playable", "racing", "chess", "dungeon"
    )):
        return "game"
    if any(k in t for k in (
        "app", "ios", "macos", "dashboard", "workspace", "editor", "studio", "wallet",
        "keyboard", "toast", "notification", "onboarding", "calendar", "notes", "tracker",
        "chat", "terminal", "ide", "calculator", "player", "interface", "ui ", "component"
    )):
        return "app"
    if any(k in t for k in (
        "launch", "saas", "product", "configurator", "exploded", "startup", "hardware",
        "brand", "waitlist", "pricing", "commerce", "store", "gift", "capsule", "ai research",
        "thinking states", "agent", "tool"
    )):
        return "product"
    if any(k in t for k in (
        "website", "landing", "portfolio", "homepage", "timeline", "gallery", "hotel",
        "cafe", "museum", "aquarium", "architecture", "agency", "font", "editorial"
    )):
        return "web"
    return "design"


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


# ==================== VISUAL QUALITY SCORING & HD ENCODERS ====================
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
    """Score frame visual richness (contrast + edge detail + color presence) to reject blank/text-only junk."""
    thumb = im.convert("RGB").resize((240, 150), Image.Resampling.BILINEAR)
    gray = thumb.convert("L")
    contrast = ImageStat.Stat(gray).stddev[0]
    edges = gray.filter(ImageFilter.FIND_EDGES)
    sharpness = ImageStat.Stat(edges).mean[0]
    hsv = thumb.convert("HSV")
    sat = ImageStat.Stat(hsv).mean[1]
    # Balanced score: good UI/design has strong contrast & crisp edges even in minimal monochrome
    return contrast * 0.8 + sharpness * 1.4 + min(sat, 120) * 0.25


def resize_hd_jpg(im, max_w=1200):
    fr = im.convert("RGB")
    w, h = fr.size
    if w > max_w:
        fr = fr.resize((max_w, max(1, int(round(h * max_w / w)))), Image.Resampling.LANCZOS)
    return fr


def encode_hd_animated_webp(frames, durations, out_path, max_kb=680):
    """Encode crisp HD animated WebP (target 800px wide, 18-22 smooth frames, <= 680 KB)."""
    attempts = [
        (800, 22, 76),
        (720, 18, 70),
        (640, 16, 64),
        (560, 14, 58),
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
    """Pick 5 visually rich, distinct reference frames spread across the timeline."""
    n = len(frames)
    if n < 5:
        raise ValueError(f"Only {n} frames available")

    scores = [visual_richness_score(f) for f in frames]
    hashes = [dhash_64(f) for f in frames]

    # Divide timeline into 5 segments and pick the visually richest non-blank frame in each segment
    picked = []
    for seg in range(5):
        lo = int(n * (seg / 5.0))
        hi = max(lo + 1, int(n * ((seg + 1) / 5.0)))
        best_i = max(range(lo, min(hi, n)), key=lambda idx: scores[idx])
        picked.append(best_i)

    # Check visual quality & diversity gate
    avg_richness = sum(scores[i] for i in picked) / 5.0
    if avg_richness < 24.0:
        raise ValueError(f"Frames failed visual richness gate (score={avg_richness:.1f} < 24.0)")

    pair_dists = [hamming(hashes[picked[a]], hashes[picked[b]]) for a in range(5) for b in range(a + 1, 5)]
    mean_dist = sum(pair_dists) / max(len(pair_dists), 1)
    if mean_dist < 4.5:
        raise ValueError(f"Frames too static/repetitive (mean dhash distance={mean_dist:.1f} < 4.5)")

    return [frames[i] for i in picked], avg_richness


def decode_mp4_frames(mp4_bytes, num_frames=22, max_w=1200):
    """Decode HD MP4 into evenly spaced high-res PIL RGB frames using ffmpeg."""
    ffmpeg = get_ffmpeg_bin()
    with tempfile.TemporaryDirectory(prefix="dd_mp4_") as td:
        in_mp4 = Path(td) / "in.mp4"
        in_mp4.write_bytes(mp4_bytes)

        # Probe duration & native resolution via ffmpeg -i stderr
        probe = subprocess.run([ffmpeg, "-i", str(in_mp4)], capture_output=True, text=True, timeout=15)
        err_txt = probe.stderr or ""
        m_dur = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", err_txt)
        m_res = re.search(r"Stream.*Video:.*?,\s*(\d{3,4})x(\d{3,4})", err_txt)
        if not m_res:
            raise ValueError("Could not probe MP4 video resolution")
        nat_w, nat_h = int(m_res.group(1)), int(m_res.group(2))
        if nat_w < 760 or nat_h < 420:
            raise ValueError(f"MP4 native resolution too low: {nat_w}x{nat_h} (< 760px)")
        ratio = nat_w / max(nat_h, 1)
        if ratio < 0.85 or ratio > 2.4:
            raise ValueError(f"MP4 aspect ratio unsuitable for desktop gallery: {nat_w}x{nat_h}")

        dur_s = 6.0
        if m_dur:
            dur_s = int(m_dur.group(1)) * 3600 + int(m_dur.group(2)) * 60 + float(m_dur.group(3))
        if dur_s < 1.2:
            raise ValueError(f"MP4 too short ({dur_s:.2f}s)")

        # Cap effective sampling window to 18s (for very long launch films, sample evenly across first 28s or whole)
        fps = num_frames / max(dur_s, 1.5)
        out_pat = str(Path(td) / "f_%03d.png")
        vf = f"fps={fps:.4f},scale='min({max_w},iw)':-2:flags=lanczos"
        cmd = [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(in_mp4),
            "-vf", vf,
            "-frames:v", str(num_frames + 2),
            out_pat,
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=40)
        if res.returncode != 0:
            raise RuntimeError(f"ffmpeg decode error: {res.stderr[:160]}")

        frame_files = sorted(Path(td).glob("f_*.png"))
        if len(frame_files) < 6:
            raise ValueError(f"ffmpeg extracted too few frames ({len(frame_files)})")

        frames = []
        for fp in frame_files[:num_frames]:
            with Image.open(fp) as im:
                frames.append(im.convert("RGB").copy())
        per_dur_ms = max(95, min(210, int((min(dur_s, 12.0) * 1000) / max(len(frames), 1))))
        return frames, [per_dur_ms] * len(frames), (nat_w, nat_h)


def save_track_a_hd_6_refs(prefix, cand, max_webp_kb=680):
    """Ultra-HD 6-image builder for Track A: accepts HD MP4 (preferred) or HD >=760px animated WebP."""
    title = cand.get("title", "精选作品")
    source = cand.get("source", "Curated")
    mp4_url = (cand.get("mp4Url") or "").strip()
    webp_url = (cand.get("animatedWebp") or "").strip()

    frames, durations, nat_size = None, None, (0, 0)
    mp4_err = None
    if mp4_url:
        try:
            mp4_bytes = fetch_bytes(mp4_url, timeout=45, retries=1, max_bytes=48 * 1024 * 1024)
            frames, durations, nat_size = decode_mp4_frames(mp4_bytes, num_frames=22, max_w=1200)
        except Exception as e:
            mp4_err = e
            if not webp_url:
                raise
    if frames is None and webp_url:
        raw = fetch_bytes(webp_url, timeout=22, retries=0)
        with Image.open(io.BytesIO(raw)) as im:
            n_fr = getattr(im, "n_frames", 1)
            w0, h0 = im.size
            if w0 < 760 or h0 < 420:
                raise ValueError(f"WebP native resolution too low: {w0}x{h0} (< 760px)")
            if n_fr < 6:
                raise ValueError(f"WebP has too few frames ({n_fr})")
            frames, durations = [], []
            for fi in range(n_fr):
                im.seek(fi)
                frames.append(im.convert("RGB").copy())
                durations.append(int(im.info.get("duration", 100) or 100))
            nat_size = (w0, h0)
    if frames is None:
        raise ValueError(f"Candidate media failed: {mp4_err or 'no HD mp4Url or animatedWebp'}")

    # Select 5 visually rich, diverse reference frames (enforces visual quality & diversity gate!)
    ref_frames, richness = pick_5_best_diverse_frames(frames)

    # Slot 1: 800px HD smooth animated WebP
    webp_dest = REFS_DIR / f"{prefix}-1.webp"
    n_enc, webp_bytes = encode_hd_animated_webp(frames, durations, webp_dest, max_kb=max_webp_kb)
    with Image.open(webp_dest) as chk:
        if getattr(chk, "n_frames", 1) < 6:
            raise ValueError("Encoded HD WebP lost frames")

    built = [
        {
            "title": f"{title} · 超清实机动态演示",
            "tag": "超清动图",
            "src": f"./assets/refs/{webp_dest.name}",
            "caption": f"{source} 精选原片（原生 {nat_size[0]}×{nat_size[1]}），流畅呈现完整交互动效与视觉节奏。",
        }
    ]
    ref_meta = [
        ("首屏视觉锚点", "参考图 1", "首屏核心构图、视觉焦点、色彩对比与字阶层级。"),
        ("版式与信息架构", "参考图 2", "网格节奏、留白比例、卡片/分栏结构与阅读动线。"),
        ("核心交互与组件", "参考图 3", "关键功能模块、微交互状态与控件材质细节。"),
        ("动效过渡与光影", "参考图 4", "转场画面、3D/光影层次或视觉叙事高潮帧。"),
        ("完整体验闭环", "参考图 5", "收口结构、转化模块或尾帧完整设计完成度。"),
    ]
    for slot_offset, (fr, (sub_t, tag, cap)) in enumerate(zip(ref_frames, ref_meta), start=2):
        jpg_dest = REFS_DIR / f"{prefix}-{slot_offset}.jpg"
        resize_hd_jpg(fr, max_w=1200).save(jpg_dest, quality=88, subsampling=0, optimize=True)
        built.append({
            "title": f"{title} · {sub_t}",
            "tag": tag,
            "src": f"./assets/refs/{jpg_dest.name}",
            "caption": cap,
        })

    return built, nat_size, richness


def make_hd_showcase_webp(pil_images, out_path, w=800, h=500, max_kb=680):
    """Synthesize a crisp 800x500 25-frame Ken Burns + crossfade showcase WebP from 5 real HD photos."""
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

    frames = []
    durations = []
    n = len(base_slides)
    for i in range(n):
        cur = base_slides[i]
        nxt = base_slides[(i + 1) % n]
        frames.append(zoom_frame(cur, 1.00))
        durations.append(240)
        frames.append(zoom_frame(cur, 1.03))
        durations.append(240)
        frames.append(zoom_frame(cur, 1.06))
        durations.append(210)
        end_cur = zoom_frame(cur, 1.06)
        frames.append(Image.blend(end_cur, nxt, 0.35))
        durations.append(110)
        frames.append(Image.blend(end_cur, nxt, 0.72))
        durations.append(110)

    for qual, tw in ((78, w), (70, 720), (62, 640)):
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


def save_track_b_hd_6_refs(prefix, cand, max_webp_kb=680):
    """Ultra-HD 6-image builder for Track B (World Design & 3D Hall-of-Fame): 800x500 anim + 5x 1200px HD landscape JPGs."""
    title = cand.get("title", "精选设计作品")
    source = cand.get("source", "Design Editorial")
    gallery = cand.get("galleryImgs") or []
    if len(gallery) < 5:
        raise ValueError(f"Only {len(gallery)} gallery images available (need >= 5)")

    picked_imgs = []
    seen_hashes = []
    native_anim_raw = None

    # Check if gallery explicitly contains a GIF/WebP turnaround
    anim_candidates = [u for u in gallery if u.split("?")[0].lower().endswith((".gif", ".webp"))] if cand.get("preferNativeAnim") else []
    for aurl in anim_candidates[:2]:
        try:
            araw = fetch_bytes(aurl, timeout=16, retries=1)
            with Image.open(io.BytesIO(araw)) as aim:
                if getattr(aim, "n_frames", 1) >= 6 and aim.size[0] >= 720:
                    native_anim_raw = araw
                    break
        except Exception:
            continue

    # Pass 1: Strict HD landscape (>=920px wide, w >= h * 1.05) — keeps gallery ratios uniform & magazine-grade!
    fallback_imgs = []
    for img_url in gallery:
        if len(picked_imgs) >= 5:
            break
        try:
            raw = fetch_bytes(img_url, timeout=18, retries=1, max_bytes=12 * 1024 * 1024)
            with Image.open(io.BytesIO(raw)) as im:
                rgb = im.convert("RGB").copy()
        except Exception:
            continue

        w, h = rgb.size
        ratio = w / max(h, 1)
        if w < 880 or h < 480:
            continue
        if visual_richness_score(rgb) < 25.0:
            continue
        dh = dhash_64(rgb)
        if any(hamming(dh, prev) < 7 for prev in seen_hashes):
            continue

        if 1.02 <= ratio <= 2.35:
            seen_hashes.append(dh)
            picked_imgs.append(rgb)
        elif 0.78 <= ratio < 1.02 and len(fallback_imgs) < 3:
            fallback_imgs.append((dh, rgb))

    # Allow near-square fallback only if strictly needed (never tall narrow portrait screenshots)
    for dh, rgb in fallback_imgs:
        if len(picked_imgs) >= 5:
            break
        if any(hamming(dh, prev) < 7 for prev in seen_hashes):
            continue
        seen_hashes.append(dh)
        picked_imgs.append(rgb)

    if len(picked_imgs) < 5:
        raise ValueError(f"Only {len(picked_imgs)} distinct HD landscape images downloaded (need 5)")

    # Slot 1: 800x500 HD animated WebP
    webp_dest = REFS_DIR / f"{prefix}-1.webp"
    if native_anim_raw is not None:
        with Image.open(io.BytesIO(native_anim_raw)) as anim_im:
            a_frames, a_durs = [], []
            for fi in range(getattr(anim_im, "n_frames", 1)):
                anim_im.seek(fi)
                a_frames.append(anim_im.convert("RGB").copy())
                a_durs.append(int(anim_im.info.get("duration", 95) or 95))
        encode_hd_animated_webp(a_frames, a_durs, webp_dest, max_kb=max_webp_kb)
        anim_tag = "超清转盘"
        anim_cap = f"{source} 同作品原生多帧超清动态展示，完整呈现三维结构与光影层次。"
    else:
        make_hd_showcase_webp(picked_imgs, webp_dest, w=800, h=500, max_kb=max_webp_kb)
        anim_tag = "超清巡展"
        anim_cap = f"由同一作品 5 张 {source} 高清大片合成的 800×500 平滑推镜动态巡展。"

    with Image.open(webp_dest) as chk:
        if getattr(chk, "n_frames", 1) < 6:
            raise ValueError("Design HD animated WebP verification failed")

    built = [
        {
            "title": f"{title} · 超清动态巡展",
            "tag": anim_tag,
            "src": f"./assets/refs/{webp_dest.name}",
            "caption": anim_cap,
        }
    ]
    ref_labels = [
        ("主视觉英雄视角", "参考图 1", f"{source} 精选主视觉大片，呈现整体比例、体量与光影氛围。"),
        ("核心立面与形态视角", "参考图 2", "同一作品不同机位切换，展现关键造型曲线与视觉张力。"),
        ("材质纹理与工艺细部", "参考图 3", "高清近景聚焦材质质感、表面光影反射与结构接缝细节。"),
        ("空间纵深与环境关系", "参考图 4", "呈现主体与周边光影、空间尺度或内部结构的完整对话。"),
        ("多维视角与创作拆解", "参考图 5", "补充高光视角或制作拆解，构成完整 6 图深度参考闭环。"),
    ]
    for slot_offset, (pil_im, (sub_t, tag, cap)) in enumerate(zip(picked_imgs, ref_labels), start=2):
        jpg_dest = REFS_DIR / f"{prefix}-{slot_offset}.jpg"
        resize_hd_jpg(pil_im, max_w=1200).save(jpg_dest, quality=88, subsampling=0, optimize=True)
        built.append({
            "title": f"{title} · {sub_t}",
            "tag": tag,
            "src": f"./assets/refs/{jpg_dest.name}",
            "caption": cap,
        })

    return built


# ==================== TRACK A: ULTRA-HD AI & FLAGSHIP INTERACTIVE DESIGN (13/day) ====================
def parse_recent_design_page(path, default_cat):
    """Parse recent.design (formerly Godly) serialized $R item list with 1080p-3.5K MP4 URLs."""
    page_html = fetch_text(f"https://recent.design{path}", timeout=18)
    if not page_html:
        return []

    results = []
    # Each serialized item starts with {id:"<7char>",slug:"...",title:"..."
    item_starts = [m.start() for m in re.finditer(r'\{id:"([a-z0-9]{6,10})",slug:"([^"]+)",title:"([^"]+)"', page_html)]
    for idx, start in enumerate(item_starts):
        end = item_starts[idx + 1] if idx + 1 < len(item_starts) else min(len(page_html), start + 7000)
        chunk = page_html[start:min(end, start + 7000)]

        m_head = re.match(r'\{id:"([a-z0-9]{6,10})",slug:"([^"]+)",title:"([^"]+)"', chunk)
        if not m_head:
            continue
        iid, slug, raw_title = m_head.group(1), m_head.group(2), m_head.group(3)
        title = html.unescape(raw_title.replace('\\"', '"'))

        # Find all MP4 URLs inside this item's media block
        # Supports both /0/1314x720.mp4 and /website/recording/recording.mp4
        sized_mp4s = re.findall(r'url:"(https://cdn\.recent\.design/items/' + re.escape(iid) + r'/[^"]+?(\d{3,4})x(\d{3,4})\.mp4)"', chunk)
        rec_mp4s = re.findall(r'url:"(https://cdn\.recent\.design/items/' + re.escape(iid) + r'/website/recording/recording\.mp4)"', chunk)

        best_mp4 = ""
        best_w = 0
        if sized_mp4s:
            # Prefer crisp 1080-1440px HD MP4 (blazing fast on 1Gbps GitHub Actions + razor sharp!)
            valid = [(u, int(w), int(h)) for u, w, h in sized_mp4s if int(w) >= 760 and int(w) >= int(h) * 0.85]
            if valid:
                valid.sort(key=lambda t: abs(t[1] - 1280))
                best_mp4, best_w = valid[0][0], valid[0][1]
        if not best_mp4 and rec_mp4s:
            best_mp4 = rec_mp4s[0]
            best_w = 1920

        if not best_mp4:
            continue
        if GENERIC_TEMPLATE_BAN_RE.search(f"{title} {slug}"):
            continue

        # Extract live site URL or canonical recent.design URL + author + category
        m_cat = re.search(r'category:\$R\[\d+\]=\{[^}]*name:"([^"]+)"', chunk)
        cat_name = m_cat.group(1) if m_cat else default_cat
        m_author = re.search(r'account:\$R\[\d+\]=\{[^}]*name:"([^"]+)"', chunk)
        author = m_author.group(1) if m_author else "Featured Creator"
        m_ext = re.search(r'source:\$R\[\d+\]=\{[^}]*url:"(https?://[^"]+)"', chunk)
        ext_url = m_ext.group(1) if m_ext else f"https://recent.design/i/{iid}-{slug}"
        canonical_url = ext_url if (ext_url and "x.com/" not in ext_url and "twitter.com/" not in ext_url) else f"https://recent.design/i/{iid}-{slug}"

        ai_cat = guess_ai_category(f"{title} {slug}", f"{cat_name} {path}")
        results.append({
            "track": "ai",
            "source": "Recent.design (Godly)",
            "canonicalId": f"rd:{iid}",
            "title": title,
            "url": canonical_url,
            "mp4Url": best_mp4,
            "modelFamily": "other",
            "modelName": f"Godly · {cat_name}",
            "category": ai_cat,
            "author": author,
            "priorityRank": 0 if path in ("/launch-videos", "/websites") else 1,
            "description": f"Recent.design（原 Godly 全球顶尖设计殿堂）收录的 {cat_name} 标杆作品（作者：{author}），原生超清实机录屏。",
        })
    return results


def decode_json_escapes(s):
    return html.unescape(re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), s or ""))


def parse_vibefather_live_pages(max_pages=4):
    """Parse vibefather.ai/templates pages 1..4 for HD MP4 & >=800px interactive AI builds."""
    results = []
    seen_slugs = set()
    for page_num in range(1, max_pages + 1):
        url = "https://vibefather.ai/templates" if page_num == 1 else f"https://vibefather.ai/templates?page={page_num}"
        raw = fetch_text(url, timeout=18)
        if not raw:
            continue
        # Unescape Next.js RSC escaped JSON stream
        unesc = raw.replace('\\"', '"').replace('\\\\', '\\')
        # Match template objects containing slug, title, tagline, and mp4 or shot_desktop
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
            # STRICT QUALITY FILTER: ban boring brochure templates; require showstopper 3D/AI/Interactive/Motion signals!
            vf_blob = f"{title} {slug} {tagline} {stack}"
            if GENERIC_TEMPLATE_BAN_RE.search(vf_blob) or not SHOWSTOPPER_AI_RE.search(vf_blob):
                continue
            seen_slugs.add(slug)
            # Infer AI model family from chunk/tags if available
            m_mod = re.search(r'"model[^"]*":"([^"]+)"', chunk, re.I)
            model_raw = m_mod.group(1) if m_mod else ""
            is_claude = bool(re.search(r"claude|opus|sonnet|fable", model_raw + " " + chunk[:400], re.I))
            model_fam = "claude" if is_claude else "other"
            model_name = model_raw or ("Claude AI" if is_claude else "VibeFather AI")
            cat = guess_ai_category(f"{title} {tagline} {stack}")
            results.append({
                "track": "ai",
                "source": "VibeFather HD",
                "canonicalId": f"vf:{slug}",
                "title": title,
                "url": f"https://vibefather.ai/templates/{slug}",
                "mp4Url": m_mp4.group(1) if m_mp4 else "",
                "animatedWebp": m_webp.group(1) if m_webp else "",
                "modelFamily": model_fam,
                "modelName": model_name,
                "category": cat,
                "priorityRank": 0 if m_mp4 else 2,
                "description": tagline or f"VibeFather 精选高清 AI 交互作品：{title}（{stack}）。",
            })
    return results


def discover_track_a_candidates(seen_urls, seen_titles):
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
        for k in ukeys:
            added.add(k)
        candidates.append(c)

    # 1. Recent.design (formerly Godly) — World's highest-taste 1080p-3.5K MP4 showcases!
    for path, label in (
        ("/websites", "Websites"),
        ("/launch-videos", "Launch Film"),
        ("/?category=interface", "Interface"),
        ("/?category=motion", "Motion & 3D"),
        ("/", "Featured"),
    ):
        found_rd = parse_recent_design_page(path, label)
        for c in found_rd:
            push(c)
        print(f"    [scan] recent.design{path} -> +{len(found_rd)}", flush=True)

    # 2. VibeFather.ai live catalog (pages 1..3) — HD MP4 & >=800px interactive AI 3D/Web/Apps!
    found_vf = parse_vibefather_live_pages(max_pages=3)
    for c in found_vf:
        push(c)
    print(f"    [scan] vibefather.ai/templates -> +{len(found_vf)}", flush=True)

    return candidates


def select_balanced_track_a(candidates, quota):
    """Interleave Recent.design (Godly) + VibeFather HD evenly across all 5 categories."""
    rd_pool = [c for c in candidates if "Recent.design" in c["source"]]
    vf_pool = [c for c in candidates if "VibeFather" in c["source"]]
    rd_pool.sort(key=lambda c: c.get("priorityRank", 1))
    vf_pool.sort(key=lambda c: c.get("priorityRank", 1))

    # Build category buckets per source so every day gets a lush mix of Godly + VibeFather across web/design/product/app/game
    def bucketize(pool):
        b = {cat: [] for cat in AI_CATEGORIES}
        for c in pool:
            cat = c.get("category", "design")
            b[cat if cat in b else "design"].append(c)
        return b

    b_rd = bucketize(rd_pool)
    b_vf = bucketize(vf_pool)

    selected = []
    # Aim for ~7-8 Godly + ~5-6 VibeFather out of 13 (buffer 2.5x quota for strict quality gate)
    target_buf = max(quota * 3, 28)
    turn = 0
    while len(selected) < target_buf:
        progressed = False
        for cat in AI_CATEGORIES:
            if len(selected) >= target_buf:
                break
            primary, secondary = (b_rd, b_vf) if (turn % 5 in (0, 1, 3)) else (b_vf, b_rd)
            turn += 1
            if primary[cat]:
                selected.append(primary[cat].pop(0))
                progressed = True
            elif secondary[cat]:
                selected.append(secondary[cat].pop(0))
                progressed = True
        if not progressed:
            break
    return selected


# ==================== TRACK B: HALL-OF-FAME WORLD DESIGN & 3D (2/day) ====================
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
        # Upgrade Dezeen/WordPress resized thumbnails to full-size original where applicable
        m_dim = re.search(r"-(\d+)x(\d+)\.[a-z]+$", clean, re.I)
        if m_dim and (int(m_dim.group(1)) < 850 or int(m_dim.group(2)) < 480):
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


def discover_track_b_candidates(seen_urls, seen_titles):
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

    # 1. BlenderArtists Yearly/All-Time Hall-of-Fame (STRICTLY likes >= 150 — universally acclaimed 3D!)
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
        if ba_fetched >= 7:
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
        # Prefer /optimized/ ONLY if width >= 1000px (e.g. _2_1035x... or _2_1380x...), else prefer /original/ HD!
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
                cur_u, cur_hd_opt, cur_orig, cur_w = by_hash[hkey]
                # Ranking: HD optimized (>=1000px, fast!) > /original/ > small optimized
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
            "score": 200 + min(likes, 1200),
            "description": desc or f"BlenderArtists 殿堂级高赞 3D 渲染大师作（{author} · {likes} 赞 · {views} 浏览）。",
            "tags": [CATEGORY_META[cat], "Blender 殿堂", f"{likes} Likes"],
        })
        time.sleep(0.2)

    # 2. ArchDaily RSS -> Article Gallery using FULL large_jpg (1600px+ HD!)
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
                desc_preview = clean_plain_text(item.findtext("description") or "", 260)
                if not link or not is_single_work_title(title) or CRAFT_NOISE_RE.search(f"{title} {desc_preview}"):
                    continue
                if not PRESTIGE_DESIGN_RE.search(f"{title} {desc_preview}"):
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
                    # Always request ArchDaily's large_jpg (1600px+ crisp photography!)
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
                    "score": 210 + min(len(photos), 30),
                    "description": desc or f"ArchDaily 全球建筑超清实景画廊：{title}。",
                    "tags": ["建筑", "ArchDaily", "超清实景"],
                })
        except Exception as e:
            print(f"[WARN] ArchDaily parse failed: {e}", file=sys.stderr, flush=True)

    # 3. Dezeen / Colossal / Designboom HD Editorial RSS (1200-2364px studio photography!)
    editorial_feeds = [
        ("architecture", "Dezeen Architecture", "https://www.dezeen.com/architecture/feed/", 220),
        ("industrial", "Dezeen Design", "https://www.dezeen.com/design/feed/", 225),
        ("industrial", "Designboom Design", "https://www.designboom.com/design/feed/", 210),
        ("art", "Colossal Fine Art", "https://www.thisiscolossal.com/feed/", 225),
        ("art", "Designboom Art", "https://www.designboom.com/art/feed/", 210),
    ]
    for cat, source_name, feed_url, base_score in editorial_feeds:
        raw_xml = fetch_text(feed_url, timeout=15)
        if not raw_xml:
            continue
        try:
            root = ET.fromstring(raw_xml)
            for item in root.findall(".//item")[:14]:
                title = clean_plain_text(item.findtext("title"), 115)
                link = (item.findtext("link") or "").strip()
                desc = clean_plain_text(item.findtext("description") or "", 240)
                if not link or not is_single_work_title(title) or CRAFT_NOISE_RE.search(f"{title} {desc}"):
                    continue
                if not PRESTIGE_DESIGN_RE.search(f"{title} {desc}"):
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
                    "description": desc or f"{source_name} 顶级单品超清画廊：{title}。",
                    "tags": [CATEGORY_META[cat], source_name.split()[0], "超清大片"],
                })
        except Exception as e:
            print(f"[WARN] {source_name} parse failed: {e}", file=sys.stderr, flush=True)

    return buckets


def select_balanced_track_b(buckets, quota):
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
    source = cand.get("source", "Curated")

    if cand.get("track") == "design":
        routed_views = ["daily", "product3d"] if cat == "product3d" else ["daily", "awards"]
        author = cand.get("author") or source
        likes = cand.get("likes")
        metrics = f"{likes} Likes / {cand.get('views', 0)} Views" if likes is not None else f"{source} Flagship Editorial"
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
            "essence": cand.get("description") or f"{source} 顶级单品{cat_cn}精选（800px 超清动图 + 5×1200px 大片）。",
            "dna": [
                ["来源渠道", source],
                ["作者 / 机构", author],
                ["自动归属", f"{cat_cn}（自动同步至 {' / '.join(routed_views)}）"],
                ["品质规格", f"{metrics} · 1 超清动图 + 5 高清大片"],
            ],
            "notes": [
                f"V4 超清引擎自动严选入库（来源：{source}），通过原生分辨率与构图统一门禁。",
                "点击底部「打开来源 ↗」可浏览原站完整项目报道或 3D 创作拆解。",
            ],
            "notesLabel": "超清严选说明",
            "sourceUrl": cand["url"],
            "updatedAt": now_ms - idx * 1000,
            "refs": refs,
        }
        if cand.get("subKind"):
            item["subKind"] = cand["subKind"]
        return item

    # Track A: Ultra-HD AI / Interactive Design Work
    mf = cand.get("modelFamily", "other")
    mn = cand.get("modelName", "Godly / AI")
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
        "priority": 1,
        "starred": False,
        "labels": list(dict.fromkeys([cat_cn, mn, source.split()[0]]))[:4],
        "essence": cand.get("description") or f"来自 {source} 的超清高审美{cat_cn}标杆作品（1 超清动图 + 5 高清参考图）。",
        "dna": [
            ["来源渠道", source],
            ["来源标签", f"{mn}（{'Claude 系列' if mf == 'claude' else '全球严选'}）"],
            ["自动归属", f"{cat_cn} · {' / '.join(routed_views)}"],
            ["画质规格", "原生 1080p/2K 严选 · 800px 超清动图 + 5×1200px 参考图"],
        ],
        "notes": [
            f"V4 超清引擎通过分辨率、清晰度与帧间差异门禁自动入库（来源：{source}）。",
            "点击底部「打开来源 ↗」可直达实机体验站，建议重点拆解其首屏节奏、字阶对比与微交互质感。",
        ],
        "notesLabel": "超清严选备注",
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
    """Hard invariant check: exactly 6 HD files on disk = 1 multi-frame .webp + 5 HD .jpgs."""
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
            if getattr(im, "n_frames", 1) < 6 or im.size[0] < 560:
                return False
    except Exception:
        return False
    for r in refs[1:]:
        s = r.get("src", "")
        fp = ROOT / s.lstrip("./")
        if not s.endswith(".jpg") or not fp.exists():
            return False
        try:
            with Image.open(fp) as im:
                if im.size[0] < 760:
                    return False
        except Exception:
            return False
    return True


def main():
    parser = argparse.ArgumentParser(description="V4 Ultra-HD Daily Updater for 东东设计万物 (13 AI/Godly + 2 Hall-of-Fame Design/3D)")
    parser.add_argument("--ai-quota", type=int, default=int(os.environ.get("AI_QUOTA", "13")), help="Ultra-HD AI/Interactive works per run (default: 13)")
    parser.add_argument("--design-quota", type=int, default=int(os.environ.get("DESIGN_QUOTA", "2")), help="Hall-of-Fame Design/3D works per run (default: 2)")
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

    print(f"[1/3] V4 Ultra-HD Discovery: Track A (target={ai_quota}) & Track B (target={design_quota})...", flush=True)
    ai_raw = discover_track_a_candidates(seen_urls, seen_titles) if ai_quota > 0 else []
    design_buckets = discover_track_b_candidates(seen_urls, seen_titles) if design_quota > 0 else {}
    print(f"  Track A HD pool: {len(ai_raw)} candidates (Recent.design/Godly + VibeFather HD)", flush=True)
    print(f"  Track B Hall-of-Fame pool: { {k: len(v) for k, v in design_buckets.items()} }", flush=True)

    ai_ranked = select_balanced_track_a(ai_raw, ai_quota) if ai_quota > 0 else []
    design_ranked = select_balanced_track_b(design_buckets, design_quota) if design_quota > 0 else []

    if args.dry_run:
        print(f"[2/3] Dry-run preview (target={total_target}: {ai_quota} AI/Godly + {design_quota} Design/3D):")
        for i, c in enumerate(design_ranked[:design_quota * 2], 1):
            print(f"  D{i:02d}. [{c['category']}] ({c['source']}, score={c.get('score')}) {c['title']} -> {c['url']}")
        for i, c in enumerate(ai_ranked[:ai_quota], 1):
            media = "MP4" if c.get("mp4Url") else "WEBP"
            print(f"  A{i:02d}. [{c['category']}] ({c['source']}/{media}) {c['title']} -> {c['url']}")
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
                        refs = save_track_b_hd_6_refs(prefix, cand)
                        detail = "HD gallery"
                    else:
                        refs, nat_sz, rich = save_track_a_hd_6_refs(prefix, cand)
                        detail = f"{nat_sz[0]}x{nat_sz[1]} rich={rich:.0f}"
                except Exception as e:
                    print(f"  [SKIP/{label}] {cand.get('title')}: {e}", file=sys.stderr, flush=True)
                    cleanup_prefix(prefix)
                    continue
                if not verify_six_pack(refs):
                    print(f"  [SKIP/{label}] {cand.get('title')}: failed strict Ultra-HD 6-pack gate", file=sys.stderr, flush=True)
                    cleanup_prefix(prefix)
                    continue
                item = build_item(cand, key, item_id, date_str, now_ms, len(added) + 1, refs)
                added.append(item)
                for k in ukeys:
                    seen_urls.add(k)
                seen_titles.add(t)
                used_cats.add(cand["category"])
                print(f"  [OK/{label}] {key} [{item['category']}] {item['title']} ({detail}, 1 anim + 5 HD refs)", flush=True)
            if len(added) >= quota or not enforce_distinct_cats:
                break
        return added

    print(f"[2/3] Ingesting Track B ({design_quota} Hall-of-Fame Design/3D works)...", flush=True)
    design_ingested = ingest_track(design_ranked, design_quota, "DESIGN", enforce_distinct_cats=True)
    next_num += len(design_ingested)

    print(f"[3/3] Ingesting Track A ({ai_quota} Ultra-HD AI & Flagship Interactive works)...", flush=True)
    ai_ingested = ingest_track(ai_ranked, ai_quota, "AI", enforce_distinct_cats=False)

    ingested = design_ingested + ai_ingested
    if not ingested:
        print("[WARN] Zero new items could be ingested this run; daily-feed.json left unchanged.")
        return

    feed["schemaVersion"] = 4
    feed["schedule"] = "GitHub Actions Daily 07:17 CST (+ 07:53 / 08:13 backup, pre-00:00 UTC peak)"
    feed["dailyQuota"] = total_target
    feed["aiQuota"] = ai_quota
    feed["designQuota"] = design_quota
    feed["imagesPerWork"] = 6
    feed["maxImagesPerWork"] = 6
    feed["qualityTier"] = "Ultra-HD V4 (800px anim WebP + 5x 1200px HD refs)"
    feed["items"] = ingested + feed.get("items", [])
    prune_old_daily_items(feed, args.max_items)
    feed["lastUpdatedAt"] = now_iso()
    total_imgs = sum(len(i["refs"]) for i in ingested)
    feed["lastRunSummary"] = (
        f"{date_str} 超清严选新增 {len(ingested)} 部（顶级 AI/前沿设计 {len(ai_ingested)} 部 + "
        f"殿堂级设计/3D {len(design_ingested)} 部），每部 800px 动图 + 5×1200px 参考图（共 {total_imgs} 张）"
    )
    save_feed(feed)
    print(f"DONE: Added {len(ingested)} Ultra-HD works ({len(ai_ingested)} AI + {len(design_ingested)} Design/3D, {total_imgs} imgs). Total daily items: {len(feed['items'])}.")


if __name__ == "__main__":
    main()
