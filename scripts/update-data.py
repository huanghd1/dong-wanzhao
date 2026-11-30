#!/usr/bin/env python3
"""
Autonomous Dual-Track Daily Updater for 东东设计万物 (15 high-quality works/day).

Quota (strict 15/day default):
  - Track A — High-Quality AI Works (13/day default):
      Curated real animated WebP screen recordings from VibeFather & Awesome Fable 5.2 Showcase,
      balanced across web / design / game / product / app and Claude / other model families.
  - Track B — High-Quality World Design & 3D (2/day default):
      Rotating 2 distinct disciplines/day across 建筑 (ArchDaily / Dezeen),
      工业设计 (Dezeen Design / Designboom / Core77), 美术 (Colossal / Designboom Art),
      3D 渲染 & 商品 3D 展板 (BlenderArtists Official Featured Row).
      Strictly filters out multi-project listicles/roundups so every work is ONE SINGLE WORK.

Strict 6-Image Contract (ENFORCED FOR EVERY WORK):
  - Image 1 (-1.webp): 1 smooth animated WebP (n_frames >= 6, <= 520 KB, loop=0)
      * Track A: native screen-recording animated WebP (compressed cleanly if > 520 KB)
      * Track B: native turnaround WebP/GIF if present, else smooth 25-frame Ken Burns +
                 crossfade showcase reel synthesized directly from the same work's 5 real photos
  - Images 2..6 (-2.jpg .. -6.jpg): 5 distinct high-res reference JPGs strictly from the SAME work.
  Any candidate failing to yield all 6 valid images is skipped cleanly.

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
import ssl
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from PIL import Image, ImageOps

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
UA_BOT = "DongDongDesignVault/1.0 (https://github.com/huanghd1/dong-wanzhao)"
CTX = ssl._create_unverified_context()
TZ_CN = datetime.timezone(datetime.timedelta(hours=8))

AI_CATEGORIES = ("design", "game", "web", "product", "app")
DESIGN_CATEGORIES = ("architecture", "render", "industrial", "art", "product3d")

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

AI_SOURCE_PRIORITY = {
    "VibeFather": 0,
    "Fable5.2-Showcase": 1,
}

# Reject multi-project listicles/roundups/contests so every Track B item is strictly ONE SINGLE WORK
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
    r"(?:plan|section|elevation|diagram|axonometric|blueprint|drawing|floorplan|siteplan|chart|map)",
    re.I,
)


def now_iso():
    return datetime.datetime.now(TZ_CN).isoformat(timespec="seconds")


def today_compact():
    return datetime.datetime.now(TZ_CN).strftime("%Y%m%d")


def today_dash():
    return datetime.datetime.now(TZ_CN).strftime("%Y-%m-%d")


def fetch_bytes(url, timeout=16, retries=1, ua=UA_BROWSER):
    last_err = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept": "*/*"})
            with urllib.request.urlopen(req, timeout=timeout, context=CTX) as resp:
                data = resp.read()
                if data:
                    return data
        except Exception as e:
            last_err = e
        try:
            curl_bin = "curl.exe" if os.name == "nt" else "curl"
            cmd = [curl_bin, "-sL", "--connect-timeout", "8", "--max-time", str(timeout), "-H", f"User-Agent: {ua}"]
            if os.name == "nt":
                cmd.append("--ssl-no-revoke")
            cmd.append(url)
            r = subprocess.run(cmd, capture_output=True, timeout=timeout + 4)
            if r.returncode == 0 and r.stdout:
                return r.stdout
        except Exception as e:
            last_err = e
        if attempt < retries:
            time.sleep(0.4)
    raise RuntimeError(f"Failed to fetch {url[:80]}: {last_err}")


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
        "schedule": "GitHub Actions Daily 07:17 CST (+ 07:53 / 08:13 backup, pre-00:00 UTC peak)",
        "dailyQuota": 15,
        "aiQuota": 13,
        "designQuota": 2,
        "imagesPerWork": 6,
        "maxImagesPerWork": 6,
        "lastUpdatedAt": None,
        "lastRunSummary": "每日自动更新 15 部（高质量 AI 13 部 + 建筑/工业/美术/渲染/3D 展板精选 2 部，每部 1 动图 + 5 参考图）",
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
    return keys


def existing_urls_and_titles():
    seen_urls, seen_titles = set(), set()
    feed = load_feed()
    for it in feed.get("items", []):
        for k in canonical_url_keys(it.get("sourceUrl")):
            seen_urls.add(k)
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


def clean_model_display(raw):
    txt = clean_plain_text(raw, 120)
    txt = re.sub(r"\s*[·|]\s*(Live demo|Prompt|DESIGN\.md).*$", "", txt, flags=re.I)
    txt = txt.strip(" ·,|")
    if len(txt) > 42:
        parts = [p.strip() for p in re.split(r"[,·/|]", txt) if p.strip()]
        txt = " / ".join(parts[:2])[:42]
    return txt


def guess_ai_category(text):
    t = text.lower()
    if any(k in t for k in (
        "game", "kart", "shooter", "fps", "rpg", "brawler", "minecraft", "voxel",
        "party", "dungeon", "simulator", "arcade", "puzzle", "ski", "flight",
        "racing", "chess", "playable", "platformer", "battle", "horror", "roblox", "tetris", "snake"
    )):
        return "game"
    if any(k in t for k in (
        "ios", "android", "macos", "desktop", "mobile app", "electron", "tauri",
        "cli", "editor", "studio", "workspace", "dashboard", "tracker", "calendar",
        "notes", "player", "synthesizer", "slider", "calculator", "terminal", "ide", "os ", "app "
    )):
        return "app"
    if any(k in t for k in (
        "saas", "startup", "launch", "tool", "platform", "crm", "analytics",
        "billing", "assistant", "agent", "marketplace", "hardware", "watch",
        "headphones", "device", "commerce", "pricing", "product", "brand film", "commercial"
    )):
        return "product"
    if any(k in t for k in (
        "website", "landing", "homepage", "portfolio", "blog", "agency", "shop",
        "store", "cafe", "restaurant", "hotel", "museum", "site"
    )):
        return "web"
    return "design"


def infer_model_info(model_name, model_family, blob):
    explicit_name = clean_model_display(model_name)
    explicit_family = (model_family or "").strip().lower()
    if not explicit_name:
        patterns = [
            (r"claude\s*fable\s*5\.2|fable\s*5\.2", "Claude Fable 5.2"),
            (r"claude\s*opus\s*5\.5|opus\s*5\.5", "Claude Opus 5.5"),
            (r"claude\s*sonnet\s*[0-9.]+", None),
            (r"claude\s*code", "Claude Code"),
            (r"gemini\s*[0-9.]+\s*[a-z]*", None),
            (r"gpt-[0-9.]+\s*[a-z]*", None),
            (r"kimi\s*k[0-9.]+\s*[a-z]*", None),
            (r"deepseek\s*v[0-9.]+\s*[a-z]*", None),
            (r"glm-[0-9.]+", None),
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


# ==================== IMAGE QUALITY & 6-IMAGE BUILDERS ====================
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


def resize_ref_jpg(im, max_w=960, min_w=720):
    fr = im.convert("RGB")
    w, ht = fr.size
    if w > max_w:
        fr = fr.resize((max_w, max(1, int(ht * max_w / w))), Image.Resampling.LANCZOS)
    elif w < 560:
        sc = min(2.0, min_w / max(w, 1))
        fr = fr.resize((int(w * sc), max(1, int(ht * sc))), Image.Resampling.LANCZOS)
    return fr


def encode_animated_webp(frames, durations, out_path, max_kb=520):
    """Save multi-frame animated WebP cleanly under max_kb while preserving smooth motion."""
    attempts = [
        (640, 20, 72),
        (560, 16, 64),
        (480, 12, 56),
    ]
    for target_w, max_frames, qual in attempts:
        n = len(frames)
        if n > max_frames:
            idxs = [int(round(i * (n - 1) / (max_frames - 1))) for i in range(max_frames)]
            # Preserve total animation duration when downsampling frames
            stride = n / max_frames
            sel_frames = [frames[i] for i in idxs]
            sel_durs = [max(65, min(260, int(durations[i] * stride))) for i in idxs]
        else:
            sel_frames = list(frames)
            sel_durs = [max(65, min(260, int(d))) for d in durations]

        scaled = []
        for fr in sel_frames:
            rgb = fr.convert("RGB")
            w, h = rgb.size
            if w > target_w:
                rgb = rgb.resize((target_w, max(1, int(h * target_w / w))), Image.Resampling.LANCZOS)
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


def save_ai_6_refs(prefix, cand, max_webp_kb=520):
    """Strict 6-image builder for Track A (AI): 1 animated .webp + 5 distinct reference .jpgs."""
    title = cand.get("title", "精选 AI 作品")
    animated_url = (cand.get("animatedWebp") or "").strip()
    if not animated_url:
        raise ValueError("AI candidate missing animated WebP source")

    raw = fetch_bytes(animated_url, timeout=25)
    with Image.open(io.BytesIO(raw)) as im:
        n_frames = getattr(im, "n_frames", 1)
        if n_frames < 5:
            raise ValueError(f"Animated source has too few frames ({n_frames})")

        all_frames = []
        all_durs = []
        for fi in range(n_frames):
            im.seek(fi)
            all_frames.append(im.convert("RGB").copy())
            all_durs.append(int(im.info.get("duration", 90) or 90))

    w0, h0 = all_frames[0].size
    if w0 < 240 or h0 < 140:
        raise ValueError(f"Animated source too small: {w0}x{h0}")

    # Slot 1: ALWAYS a smooth animated .webp (compress cleanly if raw > max_webp_kb)
    webp_dest = REFS_DIR / f"{prefix}-1.webp"
    if len(raw) <= max_webp_kb * 1024:
        webp_dest.write_bytes(raw)
    else:
        encode_animated_webp(all_frames, all_durs, webp_dest, max_kb=max_webp_kb)

    with Image.open(webp_dest) as chk:
        if getattr(chk, "n_frames", 1) < 5:
            raise ValueError("Encoded animated WebP lost animation frames")

    # Slots 2..6: 5 evenly spaced distinct keyframes as high-res JPGs
    pcts = [0.04, 0.25, 0.48, 0.70, 0.92]
    chosen_idxs = []
    for p in pcts:
        idx = min(n_frames - 1, max(0, int(round((n_frames - 1) * p))))
        while idx in chosen_idxs and idx < n_frames - 1:
            idx += 1
        while idx in chosen_idxs and idx > 0:
            idx -= 1
        chosen_idxs.append(idx)

    if len(set(chosen_idxs)) < 5:
        raise ValueError("Could not pick 5 distinct frames")

    built = [
        {
            "title": f"{title} · 动态实机录屏",
            "tag": "动态录屏",
            "src": f"./assets/refs/{webp_dest.name}",
            "caption": "同作品完整动态实机演示（循环播放），直观呈现真实交互节奏与视觉动效。",
        }
    ]
    ref_meta = [
        ("首屏主视觉参考", "参考图 1", "首屏完整构图、视觉锚点与核心信息层级。"),
        ("核心界面与版式", "参考图 2", "主内容区网格结构、留白节奏与字体对比。"),
        ("交互与组件细节", "参考图 3", "核心交互状态切换、微动效与色彩层次。"),
        ("光影与动态过渡", "参考图 4", "转场画面、材质表现与视觉重心变化。"),
        ("收口结构与闭环", "参考图 5", "完整功能闭环、结尾构图与细节完成度。"),
    ]
    for slot_offset, (fi, (sub_t, tag, cap)) in enumerate(zip(chosen_idxs, ref_meta), start=2):
        jpg_dest = REFS_DIR / f"{prefix}-{slot_offset}.jpg"
        resize_ref_jpg(all_frames[fi]).save(jpg_dest, quality=82, optimize=True)
        built.append({
            "title": f"{title} · {sub_t}",
            "tag": tag,
            "src": f"./assets/refs/{jpg_dest.name}",
            "caption": cap,
        })

    return built


def make_showcase_animated_webp(pil_images, out_path, w=640, h=400, max_kb=520):
    """Synthesize a smooth 25-frame Ken Burns + crossfade showcase WebP from 5 real same-work photos."""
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
        # 3 gentle Ken Burns zoom steps per photo + 2 smooth crossfade frames into next angle
        frames.append(zoom_frame(cur, 1.00))
        durations.append(220)
        frames.append(zoom_frame(cur, 1.03))
        durations.append(220)
        frames.append(zoom_frame(cur, 1.06))
        durations.append(200)
        end_cur = zoom_frame(cur, 1.06)
        frames.append(Image.blend(end_cur, nxt, 0.35))
        durations.append(110)
        frames.append(Image.blend(end_cur, nxt, 0.72))
        durations.append(110)

    for qual, tw in ((74, w), (64, 560), (54, 480)):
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
        if len(data) <= max_kb * 1024 or tw == 480:
            out_path.write_bytes(data)
            return len(scaled), len(data)
    return 0, 0


def save_design_6_refs(prefix, cand, max_webp_kb=520):
    """Strict 6-image builder for Track B (Design/3D): 1 animated .webp + 5 distinct same-work .jpgs."""
    title = cand.get("title", "精选设计作品")
    source = cand.get("source", "Design Editorial")
    gallery = cand.get("galleryImgs") or []
    if len(gallery) < 5:
        raise ValueError(f"Only {len(gallery)} gallery images available (need >= 5)")

    picked_imgs = []
    seen_hashes = []
    native_anim_raw = None

    # Check if any gallery URL is explicitly a GIF/WebP animation first, without downloading extra huge PNGs
    anim_candidates = [u for u in gallery if u.split("?")[0].lower().endswith((".gif", ".webp"))] if cand.get("preferNativeAnim") else []
    for aurl in anim_candidates[:2]:
        try:
            araw = fetch_bytes(aurl, timeout=14, retries=1)
            with Image.open(io.BytesIO(araw)) as aim:
                if getattr(aim, "n_frames", 1) >= 5:
                    native_anim_raw = araw
                    break
        except Exception:
            continue

    for img_url in gallery:
        if len(picked_imgs) >= 5:
            break
        try:
            raw = fetch_bytes(img_url, timeout=16, retries=1)
            with Image.open(io.BytesIO(raw)) as im:
                n_fr = getattr(im, "n_frames", 1)
                if n_fr >= 5 and native_anim_raw is None:
                    native_anim_raw = raw
                rgb = im.convert("RGB").copy()
        except Exception:
            continue

        w, h = rgb.size
        ratio = w / max(h, 1)
        if w < 460 or h < 260 or ratio < 0.45 or ratio > 2.85:
            continue

        dh = dhash_64(rgb)
        if any(hamming(dh, prev) < 6 for prev in seen_hashes):
            continue
        seen_hashes.append(dh)
        if len(picked_imgs) < 5:
            picked_imgs.append(rgb)

    if len(picked_imgs) < 5:
        raise ValueError(f"Only {len(picked_imgs)} distinct valid high-res images downloaded (need 5)")

    # Slot 1: Animated WebP (native turnaround if available, else 25-frame Ken Burns crossfade reel)
    webp_dest = REFS_DIR / f"{prefix}-1.webp"
    if native_anim_raw is not None:
        with Image.open(io.BytesIO(native_anim_raw)) as anim_im:
            a_frames = []
            a_durs = []
            for fi in range(getattr(anim_im, "n_frames", 1)):
                anim_im.seek(fi)
                a_frames.append(anim_im.convert("RGB").copy())
                a_durs.append(int(anim_im.info.get("duration", 95) or 95))
        if len(native_anim_raw) <= max_webp_kb * 1024 and len(a_frames) >= 5:
            webp_dest.write_bytes(native_anim_raw)
        else:
            encode_animated_webp(a_frames, a_durs, webp_dest, max_kb=max_webp_kb)
        anim_tag = "动态转盘"
        anim_cap = f"来自 {source} 同作品原生多帧动态展示，立体还原真实光影与造型结构。"
    else:
        make_showcase_animated_webp(picked_imgs, webp_dest, max_kb=max_webp_kb)
        anim_tag = "动态展映"
        anim_cap = f"由同一作品 5 张高清实景/渲染图合成的流畅动态巡展（Ken Burns 推镜与柔切过渡）。"

    with Image.open(webp_dest) as chk:
        if getattr(chk, "n_frames", 1) < 5:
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
        ("主视觉英雄视角", "参考图 1", f"{source} 精选主视觉，呈现作品整体体量、比例与光影氛围。"),
        ("核心形态与立面视角", "参考图 2", "同一作品多角度切换，展现关键造型曲线与空间构成。"),
        ("材质与工艺细部视角", "参考图 3", "聚焦表面材质纹理、光影反射与结构接缝工艺细节。"),
        ("空间纵深与环境关系", "参考图 4", "呈现主体与环境光影、尺度比例或内部结构的完整对话。"),
        ("补充多维结构参考", "参考图 5", "补充视角 / 细部特写 / 制作拆解，构成完整 6 图研究闭环。"),
    ]
    for slot_offset, (pil_im, (sub_t, tag, cap)) in enumerate(zip(picked_imgs, ref_labels), start=2):
        jpg_dest = REFS_DIR / f"{prefix}-{slot_offset}.jpg"
        resize_ref_jpg(pil_im).save(jpg_dest, quality=84, optimize=True)
        built.append({
            "title": f"{title} · {sub_t}",
            "tag": tag,
            "src": f"./assets/refs/{jpg_dest.name}",
            "caption": cap,
        })

    return built


# ==================== TRACK A: HIGH-QUALITY AI WORKS (13/day) ====================
def discover_ai_candidates(seen_urls, seen_titles):
    candidates = []
    added = set()

    def push(c):
        ukeys = canonical_url_keys(c.get("url"))
        t = (c.get("title") or "").strip().lower()
        if not ukeys or not c.get("animatedWebp") or any(k in seen_urls or k in added for k in ukeys) or t in seen_titles:
            return
        for k in ukeys:
            added.add(k)
        candidates.append(c)

    # 1. VibeFather featured HTML cards (curated AI web/design/product templates with animated WebP)
    vf_md = fetch_text("https://raw.githubusercontent.com/liyupi/awesome-vibe-coding-websites/main/README.md")
    if vf_md:
        for card in re.findall(r"<td[^>]*>.*?</td>", vf_md, flags=re.S):
            m_t = re.search(r"<b>(?:<a[^>]*>)?([^<]+)", card)
            m_u = re.search(r'href="(https://vibefather\.ai/templates/[^"?]+)', card)
            m_img = re.search(r'src="(https://media\.vibefather\.ai/[^"]+\.webp)"', card)
            subs = [clean_plain_text(s, 180) for s in re.findall(r"<sub>(.*?)</sub>", card)]
            if not (m_t and m_u and m_img):
                continue
            url = m_u.group(1).rstrip("/")
            title = html.unescape(m_t.group(1).strip())
            desc = subs[0] if subs else ""
            models = clean_model_display(subs[1]) if len(subs) > 1 else ""
            fam, mname = infer_model_info(models, "", f"{title} {desc} {models}")
            push({
                "track": "ai",
                "source": "VibeFather",
                "title": title,
                "url": url,
                "animatedWebp": m_img.group(1),
                "modelFamily": fam,
                "modelName": models or mname,
                "category": guess_ai_category(f"{title} {desc}"),
                "description": desc,
            })

    # 2. Awesome Fable 5.2 Showcase (182+ Claude Fable 5.2 interactive games/3D/apps/motion/launch films)
    f52_md = fetch_text("https://raw.githubusercontent.com/yihui-dev/awesome-fable5-2-videos/main/README.md")
    if f52_md:
        cur_sec = "design"
        for line in f52_md.splitlines():
            if line.startswith("## "):
                sec = line[3:].strip().lower()
                cur_sec = (
                    "game" if "game" in sec else
                    "product" if "launch" in sec else
                    "web" if "explainer" in sec else
                    "design"
                )
            if "<td" not in line:
                continue
            for card in re.findall(r"<td[^>]*>.*?</td>", line):
                m_u = re.search(r'href="(https://skillry\.dev/ai-videos/fable5-2/[^"?]+)', card)
                m_img = re.search(r'src="(https://media\.skillry\.dev/fable-5-2/[^"]+\.webp)"', card)
                m_b = re.search(r"<b>([^<]+)</b>", card)
                m_author = re.search(r"(@[A-Za-z0-9_]+)", card)
                if not (m_u and m_img and m_b):
                    continue
                title = html.unescape(m_b.group(1).strip())
                author = m_author.group(1) if m_author else ""
                inferred = guess_ai_category(title)
                cat = inferred if inferred in ("game", "app", "product", "web") else cur_sec
                push({
                    "track": "ai",
                    "source": "Fable5.2-Showcase",
                    "title": title,
                    "url": m_u.group(1).rstrip("/"),
                    "animatedWebp": m_img.group(1),
                    "modelFamily": "claude",
                    "modelName": "Claude Fable 5.2",
                    "category": cat if cat in AI_CATEGORIES else "design",
                    "description": f"Claude Fable 5.2 社区高赞实机动态作品（{author}）。".strip(),
                })

    return candidates


def select_balanced_ai(candidates, quota):
    def rank_key(c):
        return (AI_SOURCE_PRIORITY.get(c.get("source", ""), 9), -(c.get("points") or 0))

    buckets = {cat: [] for cat in AI_CATEGORIES}
    for c in sorted(candidates, key=rank_key):
        cat = c.get("category", "design")
        buckets[cat if cat in buckets else "design"].append(c)

    selected = []
    want_claude = False  # Prefer VibeFather / non-claude variety first when available
    while len(selected) < quota * 2:
        progressed = False
        for cat in AI_CATEGORIES:
            if len(selected) >= quota * 2:
                break
            pool = buckets[cat]
            pick_idx = next((i for i, x in enumerate(pool) if x.get("modelFamily") == ("claude" if want_claude else "other")), None)
            if pick_idx is None and pool:
                pick_idx = 0
            if pick_idx is not None:
                selected.append(pool.pop(pick_idx))
                want_claude = not want_claude
                progressed = True
        if not progressed:
            break
    return selected


# ==================== TRACK B: HIGH-QUALITY WORLD DESIGN & 3D (2/day) ====================
def extract_rss_images(xml_item):
    blob = html.unescape(" ".join(el.text or "" for el in xml_item.iter()))
    raw_urls = re.findall(r'https?://[^\s"\'<>]+?\.(?:jpg|jpeg|png|webp)(?:\?[^\s"\'<>]*)?', blob, re.I)
    dedup = []
    seen_stems = set()
    for u in raw_urls:
        u = u.rstrip(").,;")
        if BAD_IMG_RE.search(u):
            continue
        clean = u.split("?")[0]
        # Skip tiny WordPress resized thumbs like -150x150 or -300x200
        m_dim = re.search(r"-(\d+)x(\d+)\.[a-z]+$", clean, re.I)
        if m_dim and (int(m_dim.group(1)) < 480 or int(m_dim.group(2)) < 260):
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
    if any(k in blob for k in (
        "archviz", "architecture", "house", "villa", "apartment", "building", "interior", "museum", "pavilion"
    )):
        return "architecture", ""
    if any(k in blob for k in (
        "product", "speaker", "phone", "iphone", "watch", "car", "porsche", "ferrari", "vehicle",
        "automotive", "camera", "leica", "cnc", "lathe", "machine", "robot", "headphone", "chair",
        "furniture", "bottle", "perfume", "sneaker", "industrial", "packaging", "gadget", "keyboard"
    )):
        sub = (
            "phone" if any(k in blob for k in ("phone", "iphone", "headphone", "speaker", "gadget")) else
            "car" if any(k in blob for k in ("car", "porsche", "ferrari", "vehicle", "automotive")) else
            "cnc" if any(k in blob for k in ("cnc", "lathe", "machine")) else
            "robot" if any(k in blob for k in ("robot", "mech")) else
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

    # 1. BlenderArtists Official Featured Row (3D Renders / Product 3D / ArchViz — multi-angle same-work renders)
    ba_data = fetch_json("https://blenderartists.org/tag/featured.json")
    ba_topics = sorted(
        ba_data.get("topic_list", {}).get("topics", []),
        key=lambda x: -(x.get("like_count") or 0),
    )
    ba_fetched = 0
    for topic in ba_topics:
        if ba_fetched >= 12:
            break
        title = (topic.get("title") or "").strip()
        tid = topic.get("id")
        if not tid or not is_single_work_title(title):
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
        # Prefer fast /optimized/ (~1000-1380px WebP/JPG) over multi-10MB 4K /original/ PNGs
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
            if hkey not in by_hash:
                by_hash[hkey] = u
                ordered_hashes.append(hkey)
            elif "/optimized/" in u and "/optimized/" not in by_hash[hkey]:
                by_hash[hkey] = u
        gallery = [by_hash[h] for h in ordered_hashes]
        if len(gallery) < 5:
            continue
        tags = topic.get("tags") or []
        cat, sub_kind = classify_blender_topic(title, tags)
        author = p0.get("name") or p0.get("username") or "Blender Artist"
        likes = topic.get("like_count") or 0
        views = topic.get("views") or 0
        desc = clean_plain_text(cooked, 190)
        push(cat, {
            "track": "design",
            "category": cat,
            "subKind": sub_kind,
            "source": "BlenderArtists Featured",
            "title": title,
            "url": url,
            "galleryImgs": gallery[:12],
            "preferNativeAnim": True,
            "author": author,
            "likes": likes,
            "views": views,
            "score": 100 + min(likes, 300),
            "description": desc or f"BlenderArtists 官方 Featured 精选 3D 作品（{author} · {likes} 赞 · {views} 浏览）。",
            "tags": [CATEGORY_META[cat], "BlenderArtists", f"{likes} Likes"],
        })
        time.sleep(0.25)

    # 2. ArchDaily RSS -> Article Gallery (World Architecture, 10-40 photos of ONE building)
    ad_xml = fetch_text("https://www.archdaily.com/rss")
    if ad_xml:
        try:
            root = ET.fromstring(ad_xml)
            ad_checked = 0
            for item in root.findall(".//item")[:14]:
                if ad_checked >= 5:
                    break
                title = clean_plain_text(item.findtext("title"), 110)
                link = (item.findtext("link") or "").strip()
                if not link or not is_single_work_title(title):
                    continue
                if any(k in seen_urls for k in canonical_url_keys(link)) or title.lower() in seen_titles:
                    continue
                ad_checked += 1
                page = fetch_text(link, timeout=15)
                if not page:
                    continue
                # Keep article order, deduplicate by ArchDaily image ID
                raw_imgs = re.findall(
                    r"https://images\.adsttc\.com/media/images/([0-9a-f/]+)/(?:large_jpg|medium_jpg)/([^\"'\s?]+?\.(?:jpg|jpeg|webp))",
                    page,
                    re.I,
                )
                photos, plans = [], []
                seen_id = set()
                for img_id, fname in raw_imgs:
                    if img_id in seen_id:
                        continue
                    seen_id.add(img_id)
                    full_u = f"https://images.adsttc.com/media/images/{img_id}/medium_jpg/{fname}"
                    if PLAN_HINT_RE.search(fname):
                        plans.append(full_u)
                    else:
                        photos.append(full_u)
                gallery = photos[:10] + plans[:2]
                if len(gallery) < 5:
                    continue
                desc = clean_plain_text(item.findtext("description") or "", 190)
                push("architecture", {
                    "track": "design",
                    "category": "architecture",
                    "source": "ArchDaily",
                    "title": title,
                    "url": link,
                    "galleryImgs": gallery,
                    "author": "ArchDaily Featured",
                    "score": 180 + min(len(photos), 20),
                    "description": desc or f"ArchDaily 全球建筑精选单品实景画廊：{title}。",
                    "tags": ["建筑", "ArchDaily", "国际建筑"],
                })
        except Exception as e:
            print(f"[WARN] ArchDaily parse failed: {e}", file=sys.stderr, flush=True)

    # 3. Curated World Editorial RSS with embedded multi-photo galleries (Dezeen / Colossal / Designboom / Core77)
    editorial_feeds = [
        ("architecture", "Dezeen Architecture", "https://www.dezeen.com/architecture/feed/", 170),
        ("industrial", "Dezeen Design", "https://www.dezeen.com/design/feed/", 175),
        ("industrial", "Designboom Design", "https://www.designboom.com/design/feed/", 165),
        ("industrial", "Core77 Industrial", "https://feeds.feedburner.com/core77/blog", 155),
        ("art", "Colossal Art", "https://www.thisiscolossal.com/feed/", 175),
        ("art", "Designboom Art", "https://www.designboom.com/art/feed/", 165),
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
                if not link or not is_single_work_title(title):
                    continue
                imgs = extract_rss_images(item)
                if len(imgs) < 5:
                    continue
                desc = clean_plain_text(item.findtext("description") or "", 190)
                push(cat, {
                    "track": "design",
                    "category": cat,
                    "source": source_name,
                    "title": title,
                    "url": link,
                    "galleryImgs": imgs[:12],
                    "author": source_name,
                    "score": base_score + min(len(imgs), 15),
                    "description": desc or f"{source_name} 精选单品多图深度报道：{title}。",
                    "tags": [CATEGORY_META[cat], source_name.split()[0], "单品图集"],
                })
        except Exception as e:
            print(f"[WARN] {source_name} parse failed: {e}", file=sys.stderr, flush=True)

    return buckets


def select_balanced_design(buckets, quota):
    """Rotate starting discipline by day-of-year so each day's 2 works span 2 distinct high-quality disciplines."""
    day_idx = datetime.datetime.now(TZ_CN).timetuple().tm_yday
    rotated_cats = [DESIGN_CATEGORIES[(day_idx + i) % len(DESIGN_CATEGORIES)] for i in range(len(DESIGN_CATEGORIES))]
    pools = {
        k: sorted(buckets.get(k, []), key=lambda c: -(c.get("score") or 0))
        for k in DESIGN_CATEGORIES
    }
    picked = []
    # Build ranked queue (3x quota buffer in case any candidate fails image quality gate)
    while len(picked) < max(quota * 3, 8):
        progressed = False
        for cat in rotated_cats:
            if len(picked) >= max(quota * 3, 8):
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
        metrics = f"{likes} Likes / {cand.get('views', 0)} Views" if likes is not None else f"{source} Featured Editorial"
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
            "essence": cand.get("description") or f"来自 {source} 的每日高质单品精选{cat_cn}作品（1 动图 + 5 参考图）。",
            "dna": [
                ["来源渠道", source],
                ["作者 / 机构", author],
                ["自动归属", f"{cat_cn}（自动同步至 {' / '.join(routed_views)}）"],
                ["精选指标", f"{metrics} · 同作品 1 动图 + 5 参考图"],
            ],
            "notes": [
                f"GitHub Actions 每日自动精选入库（来源：{source}），严格保证同一作品 1 张动态图 + 5 张参考图。",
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

    # Track A: High-Quality AI Work
    mf = cand.get("modelFamily", "other")
    mn = cand.get("modelName", "Multi-Model AI")
    routed_views = compute_ai_routed_views(cat, mf)
    return {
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
        "priority": 2,
        "starred": False,
        "labels": list(dict.fromkeys([cat_cn, mn, source]))[:4],
        "essence": cand.get("description") or f"来自 {source} 的高质量 AI {cat_cn}作品，由 {mn} 驱动构建（1 动图 + 5 参考图）。",
        "dna": [
            ["来源渠道", source],
            ["模型家族", f"{mn}（{'Claude 系列' if mf == 'claude' else '其他模型'}）"],
            ["自动归属", f"{cat_cn} · {' / '.join(routed_views)}"],
            ["图集规范", "同作品 1 张动态录屏 + 5 张关键帧参考图"],
        ],
        "notes": [
            f"GitHub Actions 每日自动采集入库（来源：{source}），点击底部「打开来源 ↗」可体验原站。",
            "复刻时请重点拆解其布局节奏、信息密度与动效反馈，避免生搬装饰元素。",
        ],
        "notesLabel": "自动化采集备注",
        "sourceUrl": cand["url"],
        "updatedAt": now_ms - idx * 1000,
        "refs": refs,
    }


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
    """Hard invariant check: exactly 6 files on disk = 1 animated .webp + 5 static .jpgs."""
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
    parser = argparse.ArgumentParser(description="Daily 15-item updater for 东东设计万物 (13 AI + 2 Design/3D, strict 1 anim + 5 refs)")
    parser.add_argument("--ai-quota", type=int, default=int(os.environ.get("AI_QUOTA", "13")), help="High-quality AI works per run (default: 13)")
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

    print(f"[1/3] Discovering Track A (High-Quality AI target={ai_quota}) & Track B (High-Quality Design/3D target={design_quota})...", flush=True)
    ai_raw = discover_ai_candidates(seen_urls, seen_titles) if ai_quota > 0 else []
    design_buckets = discover_design_3d_candidates(seen_urls, seen_titles) if design_quota > 0 else {}
    print(f"  Track A animated AI pool: {len(ai_raw)} candidates", flush=True)
    print(f"  Track B multi-photo Design/3D pool: { {k: len(v) for k, v in design_buckets.items()} }", flush=True)

    ai_ranked = select_balanced_ai(ai_raw, ai_quota) if ai_quota > 0 else []
    design_ranked = select_balanced_design(design_buckets, design_quota) if design_quota > 0 else []

    if args.dry_run:
        print(f"[2/3] Dry-run preview (target={total_target}: {ai_quota} AI + {design_quota} Design/3D, 6 imgs each):")
        print("  --- Track B: 建筑/工业/美术/渲染/3D展板 (2 部精品) ---")
        for i, c in enumerate(design_ranked[:design_quota * 2], 1):
            print(f"  D{i:02d}. [{c['category']}] ({c['source']}, {len(c['galleryImgs'])} imgs) {c['title']} -> {c['url']}")
        print("  --- Track A: 高质量 AI 精选 (13 部动态作品) ---")
        for i, c in enumerate(ai_ranked[:ai_quota], 1):
            print(f"  A{i:02d}. [{c['category']}/{c['modelFamily']}] ({c['source']}) {c['title']} -> {c['url']}")
        print("[DRY-RUN] No files modified.")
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
                    else:
                        refs = save_ai_6_refs(prefix, cand)
                except Exception as e:
                    print(f"  [SKIP/{label}] {cand.get('title')}: {e}", file=sys.stderr, flush=True)
                    cleanup_prefix(prefix)
                    continue
                if not verify_six_pack(refs):
                    print(f"  [SKIP/{label}] {cand.get('title')}: failed strict 6-image (1 anim + 5 refs) gate", file=sys.stderr, flush=True)
                    cleanup_prefix(prefix)
                    continue
                item = build_item(cand, key, item_id, date_str, now_ms, len(added) + 1, refs)
                added.append(item)
                for k in ukeys:
                    seen_urls.add(k)
                seen_titles.add(t)
                used_cats.add(cand["category"])
                print(f"  [OK/{label}] {key} [{item['category']}] {item['title']} (1 anim + 5 refs = 6 imgs)", flush=True)
            if len(added) >= quota or not enforce_distinct_cats:
                break
        return added

    print(f"[2/3] Ingesting Track B ({design_quota} high-quality Design/3D works, 1 anim + 5 refs each)...", flush=True)
    design_ingested = ingest_track(design_ranked, design_quota, "DESIGN", enforce_distinct_cats=True)
    next_num += len(design_ingested)

    print(f"[3/3] Ingesting Track A ({ai_quota} high-quality AI works, 1 anim + 5 refs each)...", flush=True)
    ai_ingested = ingest_track(ai_ranked, ai_quota, "AI", enforce_distinct_cats=False)

    ingested = design_ingested + ai_ingested
    if not ingested:
        print("[WARN] Zero new items could be ingested this run; daily-feed.json left unchanged.")
        return

    feed["schemaVersion"] = 3
    feed["schedule"] = "GitHub Actions Daily 07:17 CST (+ 07:53 / 08:13 backup, pre-00:00 UTC peak)"
    feed["dailyQuota"] = total_target
    feed["aiQuota"] = ai_quota
    feed["designQuota"] = design_quota
    feed["imagesPerWork"] = 6
    feed["maxImagesPerWork"] = 6
    feed["items"] = ingested + feed.get("items", [])
    prune_old_daily_items(feed, args.max_items)
    feed["lastUpdatedAt"] = now_iso()
    total_imgs = sum(len(i["refs"]) for i in ingested)
    feed["lastRunSummary"] = (
        f"{date_str} 自动新增 {len(ingested)} 部（高质量 AI {len(ai_ingested)} 部 + "
        f"设计/3D 精品 {len(design_ingested)} 部），每部 1 动图 + 5 参考图（共 {total_imgs} 张）"
    )
    save_feed(feed)
    print(f"DONE: Added {len(ingested)} works ({len(ai_ingested)} AI + {len(design_ingested)} Design/3D, {total_imgs} imgs). Total daily items: {len(feed['items'])}.")


if __name__ == "__main__":
    main()
